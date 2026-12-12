#!/usr/bin/env bash
# run-probes.sh -- H2 (Linux, iteration 3): shell equivalent of
# scripts/run-probes.ps1 for the portable probes, against the Linux
# `pulsar` binary (not pulsar.exe).
#
# Two phases, same discipline as the PowerShell runner:
#   1. Self-spawning probe first, standalone: probe-loopback-linux.py
#      spawns and reaps its OWN pulsar instance (loopback bind, auth,
#      same-id lease refusal, SIGTERM exit 0).
#   2. A single shared pulsar instance is spawned under Xvfb; the
#      connect-only probes run sequentially against it
#      (probe-plugins-linux.py: the four portable plugins load and
#      register, AMF absent, nv_filters unusable), then the instance
#      is stopped with SIGTERM and must exit 0.
#
# Extra connect-only probes can be appended after `--`:
#   scripts/run-probes.sh -- probe-events.py
# They run with PULSAR_WS_PORT / PULSAR_WS_PASSWORD exported. A probe
# that exits 2 (missing dependency, e.g. the `websockets` package the
# Windows-era probes import) is reported SKIP, never PASS. Most
# probe-*.py still hardcode the Windows rundir/config.json paths and
# are NOT portable yet -- see docs/linux-port/INSTALL.md.
#
# Usage: scripts/run-probes.sh [--exe PATH] [--port N] [--work-dir DIR]
#                              [-- probe-name.py ...]
# Exit 0 = every probe passed (SKIP allowed, reported), 1 = a failure.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PARENT_DIR="$(dirname "$REPO_ROOT")"

EXE=""
PORT=4457
WORK_DIR="$PARENT_DIR/run-test/run-probes"
EXTRA_PROBES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --exe) EXE="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --) shift; EXTRA_PROBES=("$@"); break ;;
    *) echo "usage: $0 [--exe PATH] [--port N] [--work-dir DIR] [-- probe.py ...]" >&2; exit 2 ;;
  esac
done

if [ -z "$EXE" ]; then
  for candidate in \
    "$PARENT_DIR/obs-studio-build/build_ubuntu/rundir/Debug/bin/pulsar" \
    "$PARENT_DIR/obs-studio-build/build_ubuntu/rundir/RelWithDebInfo/bin/pulsar" \
    "$REPO_ROOT/upstream/build_ubuntu/rundir/Debug/bin/pulsar" \
    "$REPO_ROOT/upstream/build_ubuntu/rundir/RelWithDebInfo/bin/pulsar"; do
    if [ -x "$candidate" ]; then EXE="$candidate"; break; fi
  done
fi
if [ -z "$EXE" ] || [ ! -x "$EXE" ]; then
  echo "ERREUR: binaire pulsar introuvable/non executable: ${EXE:-<aucun>} -- lancer scripts/build-linux-pulsar.sh" >&2
  exit 2
fi

PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(18))')"
mkdir -p "$WORK_DIR"
PASS_COUNT=0; FAIL_COUNT=0; SKIP_COUNT=0
report() { # name verdict
  echo "PROBE $1: $2"
  case "$2" in
    PASS) PASS_COUNT=$((PASS_COUNT+1)) ;;
    FAIL) FAIL_COUNT=$((FAIL_COUNT+1)) ;;
    SKIP) SKIP_COUNT=$((SKIP_COUNT+1)) ;;
  esac
}

echo "== phase 1: probe-loopback-linux.py (self-spawn) =="
if python3 "$SCRIPT_DIR/probe-loopback-linux.py" --exe "$EXE" \
     --port $((PORT+1)) --work-dir "$WORK_DIR/loopback"; then
  report probe-loopback-linux.py PASS
else
  report probe-loopback-linux.py FAIL
fi

echo "== phase 2: shared pulsar instance (port $PORT) =="
# Xvfb directly, no xvfb-run wrapper (it does not exec: SIGTERM would
# kill the wrapper and orphan pulsar). Free display number, same
# discipline as probe-loopback-linux.py.
DISPLAY_NUM=""
for candidate in $(seq 90 179); do
  if [ ! -e "/tmp/.X11-unix/X$candidate" ]; then DISPLAY_NUM=$candidate; break; fi
done
if [ -z "$DISPLAY_NUM" ]; then
  echo "ERREUR: aucun display X libre" >&2
  report shared-instance FAIL
  echo "SUMMARY: pass=$PASS_COUNT fail=$FAIL_COUNT skip=$SKIP_COUNT"
  exit 1
fi
Xvfb ":$DISPLAY_NUM" -screen 0 1280x1024x24 -nolisten tcp >/dev/null 2>&1 &
XVFB_PID=$!
for _ in $(seq 1 50); do
  [ -e "/tmp/.X11-unix/X$DISPLAY_NUM" ] && break
  sleep 0.1
done

STATE_DIR="$WORK_DIR/state"
mkdir -p "$STATE_DIR"
LOG="$WORK_DIR/shared-pulsar.log"
# Truncate BEFORE spawn: the READY wait below greps this file, and a
# stale PULSAR_READY from a previous run would release the probes
# against a still-booting instance (observed: Hello timeout).
: > "$LOG"
DISPLAY=":$DISPLAY_NUM" \
PULSAR_RUNTIME_ROOT="$STATE_DIR" \
PULSAR_PORT="$PORT" \
PULSAR_PASSWORD="$PASSWORD" \
PULSAR_RUNTIME_INSTANCE_ID="etape3-run-probes" \
  "$EXE" >"$LOG" 2>&1 &
PULSAR_PID=$!

cleanup() {
  if kill -0 "$PULSAR_PID" 2>/dev/null; then
    kill -TERM "$PULSAR_PID" 2>/dev/null
    for _ in $(seq 1 150); do
      kill -0 "$PULSAR_PID" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "$PULSAR_PID" 2>/dev/null
  fi
  kill -TERM "$XVFB_PID" 2>/dev/null
}
trap cleanup EXIT

READY=0
for _ in $(seq 1 120); do
  if grep -q '^PULSAR_READY ' "$LOG" 2>/dev/null; then READY=1; break; fi
  kill -0 "$PULSAR_PID" 2>/dev/null || break
  sleep 0.5
done
if [ "$READY" != 1 ]; then
  echo "ERREUR: pulsar n'a pas publie PULSAR_READY; tail du log:" >&2
  tail -n 50 "$LOG" >&2
  report shared-instance FAIL
  echo "SUMMARY: pass=$PASS_COUNT fail=$FAIL_COUNT skip=$SKIP_COUNT"
  exit 1
fi
echo "PULSAR_READY recu (pid $PULSAR_PID, display :$DISPLAY_NUM)"

echo "== probe-plugins-linux.py (connect-only) =="
if python3 "$SCRIPT_DIR/probe-plugins-linux.py" --port "$PORT" --password "$PASSWORD"; then
  report probe-plugins-linux.py PASS
else
  report probe-plugins-linux.py FAIL
fi

for probe in "${EXTRA_PROBES[@]}"; do
  echo "== $probe (connect-only, extra) =="
  PULSAR_WS_PORT="$PORT" PULSAR_WS_PASSWORD="$PASSWORD" \
    python3 "$SCRIPT_DIR/$probe"
  rc=$?
  if [ "$rc" = 0 ]; then report "$probe" PASS
  elif [ "$rc" = 2 ]; then report "$probe" SKIP
  else report "$probe" FAIL; fi
done

echo "== arret gracieux SIGTERM =="
kill -TERM "$PULSAR_PID"
PULSAR_RC=0
wait "$PULSAR_PID" || PULSAR_RC=$?
if [ "$PULSAR_RC" = 0 ]; then
  report shared-instance-sigterm PASS
else
  echo "pulsar exit=$PULSAR_RC (attendu 0); tail du log:" >&2
  tail -n 50 "$LOG" >&2
  report shared-instance-sigterm FAIL
fi
trap - EXIT
kill -TERM "$XVFB_PID" 2>/dev/null

echo "SUMMARY: pass=$PASS_COUNT fail=$FAIL_COUNT skip=$SKIP_COUNT"
[ "$FAIL_COUNT" = 0 ]
