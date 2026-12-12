#!/usr/bin/env bash
# build-linux-pulsar.sh — Configure + build Pulsar cote Linux (etapes 2-3).
#
# Construit pulsar-headless (binaire `pulsar`), pulsar-frontend-stub,
# pulsar-websocket et les quatre plugins portables de l'iteration 3
# (pulsar-multi-stream sans AMF, pulsar-scene-source,
# pulsar-capture-effects, pulsar-camera-effects) contre le fork OBS deja
# builde par scripts/build-linux-fork.sh, plus les tests natifs de
# logique pure cables pour Linux (A4/H1).
# --with-browser (chantier 5, F2) ajoute pulsar-browser +
# pulsar-browser-page contre CEF Linux 6533 (scripts/fetch-cef-linux.sh,
# lance automatiquement si .deps/cef_binary_6533_linux_x64 est absent).
# Sans le flag, comportement v1 inchange (browser OFF).
#
# Pre-requis : scripts/build-linux-fork.sh (pin bd73b922, preset ubuntu,
# 23 portables + 4 extraits libobs + fix-up -Werror, cibles libobs-opengl
# obs-x264 obs-ffmpeg obs-nvenc obs-frontend-api).
#
# Usage :
#   scripts/build-linux-pulsar.sh [--fork-dir DIR] [--build-dir DIR] [--build-type TYPE] [--with-browser]
#     --fork-dir  : checkout du fork (defaut : ../obs-studio-build a cote
#                   du repo, sinon upstream/ du repo)
#     --build-dir : repertoire de build Pulsar (defaut : ../pulsar-build
#                   a cote du repo)
#
# Resultats mesures le 2026-12-11 (VM 4 CPU / 8 Go, ninja -j2) :
#   etape 2 : configure 8 s ; build 46 s (stub) + 233 s (websocket, PCH) ;
#   binaire  : <fork>/build_ubuntu/rundir/Debug/bin/pulsar (9,3 Mo)
#   websocket: <fork>/build_ubuntu/rundir/Debug/lib/x86_64-linux-gnu/obs-plugins/obs-websocket.so
#   etape 3 : voir docs/linux-port/INSTALL.md (plugins + tests).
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
BUILD_TYPE="Debug"
WITH_BROWSER=0
while [ $# -gt 0 ]; do
  case "$1" in
    --fork-dir) FORK_DIR="$2"; shift 2 ;;
    --build-dir) BUILD_DIR="$2"; shift 2 ;;
    --build-type) BUILD_TYPE="$2"; shift 2 ;;
    --with-browser) WITH_BROWSER=1; shift ;;
    *) echo "usage: $0 [--fork-dir DIR] [--build-dir DIR] [--build-type TYPE] [--with-browser]" >&2; exit 2 ;;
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

BROWSER_CMAKE_ARGS=(-DPULSAR_BUILD_BROWSER=OFF)
BROWSER_TARGETS=()
if [ "$WITH_BROWSER" = 1 ]; then
  bash "$SCRIPT_DIR/fetch-cef-linux.sh"
  BROWSER_CMAKE_ARGS=(-DPULSAR_BUILD_BROWSER=ON
    "-DPULSAR_CEF_ROOT=$REPO_ROOT/.deps/cef_binary_6533_linux_x64")
  BROWSER_TARGETS=(pulsar-browser pulsar-browser-page)
fi

echo "== configure ($BUILD_DIR) =="
cmake -S "$REPO_ROOT" -B "$BUILD_DIR" -G Ninja -DCMAKE_BUILD_TYPE="$BUILD_TYPE" \
  "-DPULSAR_UPSTREAM_DIR=$FORK_DIR" \
  "-DPULSAR_UPSTREAM_BUILD_DIR=$FORK_BUILD_DIR" \
  -DPULSAR_BUILD_MULTISTREAM=ON \
  -DPULSAR_BUILD_SCENE_SOURCE=ON \
  "${BROWSER_CMAKE_ARGS[@]}" \
  -DPULSAR_BUILD_CAMERA_EFFECTS=ON \
  -DPULSAR_BUILD_CAPTURE_EFFECTS=ON

echo "== build pulsar + plugins portables + tests logique pure =="
cmake --build "$BUILD_DIR" --target pulsar-headless pulsar-websocket pulsar-trinity \
  pulsar-multi-stream pulsar-scene-source pulsar-capture-effects \
  pulsar-camera-effects pulsar-linux-compat "${BROWSER_TARGETS[@]}" \
  output-classify-probe-test output-attempt-settled-probe-test \
  ws-debug-probe-test log-handler-probe-test \
  pulsar-dual-lane-config-probe pulsar-transition-controller-probe \
  pulsar-media-transition-config-probe equal-view-swap return-queue-runtime \
  return-queue-orphan encoder-roi-probe program-present-linux-probe \
  linux-compat-probe -- -j2

echo "OK :"
echo "  binaire   : $FORK_BUILD_DIR/rundir/$BUILD_TYPE/bin/pulsar"
echo "  websocket : $FORK_BUILD_DIR/rundir/$BUILD_TYPE/lib/x86_64-linux-gnu/obs-plugins/obs-websocket.so"
echo "  plugins   : $FORK_BUILD_DIR/rundir/$BUILD_TYPE/lib/x86_64-linux-gnu/obs-plugins/pulsar-*.so"
echo "  tests     : ctest --test-dir \"$BUILD_DIR\" --output-on-failure"
echo "  probes    : scripts/run-probes.sh"
