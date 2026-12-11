#!/usr/bin/env bash
# build-linux.sh -- Linux build entry point for Pulsar (socle Linux,
# iterations 1-8).  Orchestre, dans l'ordre :
#   1. scripts/build-linux-fork.sh   (fork OBS, preset ubuntu, patches)
#   2. scripts/build-linux-pulsar.sh (pulsar + plugins + tests)
#   3. scripts/package-linux.sh      (tarball, seulement avec --package)
# Documentation : docs/linux-port/INSTALL.md
# Usage : scripts/build-linux.sh [--skip-apt] [--package] [--work-dir DIR] [--build-type TYPE] [--with-browser]
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKIP_APT=""; PACKAGE=0; WORK_DIR=""; BUILD_TYPE="Debug"; WITH_BROWSER=""
while [ $# -gt 0 ]; do
  case "$1" in
    --skip-apt) SKIP_APT="--skip-apt"; shift ;;
    --package) PACKAGE=1; shift ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --build-type) BUILD_TYPE="$2"; shift 2 ;;
    --with-browser) WITH_BROWSER="--with-browser"; shift ;;
    *) echo "usage: $0 [--skip-apt] [--package] [--work-dir DIR] [--build-type TYPE] [--with-browser]" >&2; exit 2 ;;
  esac
done
FORK_ARGS=()
[ -n "$SKIP_APT" ] && FORK_ARGS+=("$SKIP_APT")
[ -n "$WORK_DIR" ] && FORK_ARGS+=(--work-dir "$WORK_DIR")
bash "$SCRIPT_DIR/build-linux-fork.sh" "${FORK_ARGS[@]}" --build-type "$BUILD_TYPE"
# Build dir Pulsar distinct par type (le Debug garde ../pulsar-build).
PULSAR_BUILD_DIR="$(dirname "$SCRIPT_DIR")/../pulsar-build"
[ "$BUILD_TYPE" != "Debug" ] && PULSAR_BUILD_DIR="$(dirname "$SCRIPT_DIR")/../pulsar-build-$(echo "$BUILD_TYPE" | tr '[:upper:]' '[:lower:]')"
bash "$SCRIPT_DIR/build-linux-pulsar.sh" --build-type "$BUILD_TYPE" --build-dir "$PULSAR_BUILD_DIR" $WITH_BROWSER
if [ "$PACKAGE" = 1 ]; then
  bash "$SCRIPT_DIR/package-linux.sh" --build-type "$BUILD_TYPE"
fi
echo "OK : binaire + plugins dans le rundir du fork ; tests : ctest --test-dir ../pulsar-build --output-on-failure ; probes : scripts/run-probes.sh"
