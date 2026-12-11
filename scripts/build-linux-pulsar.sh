#!/usr/bin/env bash
# build-linux-pulsar.sh — Configure + build Pulsar cote Linux (etape 2).
#
# Construit pulsar-headless (binaire `pulsar`), pulsar-frontend-stub et
# pulsar-websocket contre le fork OBS deja builde par
# scripts/build-linux-fork.sh. Seuls ces trois composants sont construits
# en v1 minimal : multi-stream, scene-source, browser, camera-effects et
# capture-effects sont a l'iteration 3 (leurs CMakeLists codent encore des
# chemins Windows -- voir docs/linux-port/ETAPE2.md §6).
#
# Pre-requis : scripts/build-linux-fork.sh (pin bd73b922, preset ubuntu,
# 23 portables + 4 extraits libobs + fix-up -Werror, cibles libobs-opengl
# obs-x264 obs-ffmpeg obs-nvenc obs-frontend-api).
#
# Usage :
#   scripts/build-linux-pulsar.sh [--fork-dir DIR] [--build-dir DIR]
#     --fork-dir  : checkout du fork (defaut : ../obs-studio-build a cote
#                   du repo, sinon upstream/ du repo)
#     --build-dir : repertoire de build Pulsar (defaut : ../pulsar-build
#                   a cote du repo)
#
# Resultats mesures le 2026-12-11 (VM 4 CPU / 8 Go, ninja -j2) :
#   configure 8 s ; build 46 s (stub) + 233 s (websocket, PCH lourde) ;
#   binaire  : <fork>/build_ubuntu/rundir/Debug/bin/pulsar (9,3 Mo)
#   websocket: <fork>/build_ubuntu/rundir/Debug/lib/x86_64-linux-gnu/obs-plugins/obs-websocket.so
#
# Notes :
# - TMPDIR est force hors de /tmp (tmpfs 512 Mo sur cette VM : la PCH
#   websocket + les .s temporaires du compilateur l'ont rempli une fois,
#   "error writing to /tmp/ccoSO4Sl.s: No space left on device").
# - Le binaire sort dans rundir/Debug/bin (pas bin/64bit) : c'est le
#   layout Linux d'OBS, dont libobs derive ses chemins ../share/obs et
#   ../lib/.../obs-plugins (voir plugins/pulsar-headless/CMakeLists.txt).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PARENT_DIR="$(dirname "$REPO_ROOT")"

FORK_DIR=""
BUILD_DIR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --fork-dir) FORK_DIR="$2"; shift 2 ;;
    --build-dir) BUILD_DIR="$2"; shift 2 ;;
    *) echo "usage: $0 [--fork-dir DIR] [--build-dir DIR]" >&2; exit 2 ;;
  esac
done

if [ -z "$FORK_DIR" ]; then
  if [ -d "$PARENT_DIR/obs-studio-build/build_ubuntu" ]; then FORK_DIR="$PARENT_DIR/obs-studio-build";
  elif [ -d "$REPO_ROOT/upstream/build_ubuntu" ]; then FORK_DIR="$REPO_ROOT/upstream";
  else echo "ERREUR: fork build introuvable (option --fork-dir)" >&2; exit 1; fi
fi
if [ -z "$BUILD_DIR" ]; then BUILD_DIR="$PARENT_DIR/pulsar-build"; fi

FORK_BUILD_DIR="$FORK_DIR/build_ubuntu"
for f in "$FORK_BUILD_DIR/libobs/libobs.so" "$FORK_BUILD_DIR/frontend/api/libobs-frontend-api.so"; do
  if [ ! -e "$f" ]; then
    echo "ERREUR: $f absent -- lancer d'abord scripts/build-linux-fork.sh" >&2
    exit 1
  fi
done

mkdir -p "$BUILD_DIR" "$PARENT_DIR/tmp"
export TMPDIR="$PARENT_DIR/tmp"

echo "== configure ($BUILD_DIR) =="
cmake -S "$REPO_ROOT" -B "$BUILD_DIR" -G Ninja -DCMAKE_BUILD_TYPE=Debug \
  "-DPULSAR_UPSTREAM_DIR=$FORK_DIR" \
  "-DPULSAR_UPSTREAM_BUILD_DIR=$FORK_BUILD_DIR" \
  -DPULSAR_BUILD_MULTISTREAM=OFF \
  -DPULSAR_BUILD_SCENE_SOURCE=OFF \
  -DPULSAR_BUILD_BROWSER=OFF \
  -DPULSAR_BUILD_CAMERA_EFFECTS=OFF \
  -DPULSAR_BUILD_CAPTURE_EFFECTS=OFF

echo "== build pulsar-headless pulsar-websocket =="
cmake --build "$BUILD_DIR" --target pulsar-headless pulsar-websocket -- -j2

echo "OK :"
echo "  binaire   : $FORK_BUILD_DIR/rundir/Debug/bin/pulsar"
echo "  websocket : $FORK_BUILD_DIR/rundir/Debug/lib/x86_64-linux-gnu/obs-plugins/obs-websocket.so"
echo "  test      : python3 scripts/probe-loopback-linux.py"
