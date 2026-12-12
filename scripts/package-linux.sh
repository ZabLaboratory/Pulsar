#!/usr/bin/env bash
# package-linux.sh -- G1 (Linux socle, iteration 8): tarball installable.
#
# Assemble, depuis le rundir du fork (build-linux-fork.sh +
# build-linux-pulsar.sh), un tarball autonome au layout rundir :
#   pulsar-linux-x64-v<VERSION>/
#     bin/pulsar (+ obs-ffmpeg-mux)
#     lib/x86_64-linux-gnu/libobs.so* libobs-opengl.so*
#                          libobs-frontend-api.so* obs-plugins/*.so
#     share/obs/{libobs,obs-plugins}/...
#     INSTALL.md  MANIFEST.txt
# Le binaire resout ses libs par $ORIGIN/../lib/x86_64-linux-gnu
# (RUNPATH pose par le build) ; si patchelf est present, les chemins
# absolus de la machine de build sont retires du RUNPATH.  Les
# binaires sont strippes dans le paquet (la copie de build ne l'est
# pas).  Les dependances systeme (Qt6, FFmpeg, X11/EGL, ...) ne sont
# PAS embarquees : liste apt dans docs/linux-port/INSTALL.md.
#
# Usage : scripts/package-linux.sh [--rundir DIR] [--out-dir DIR]
#                                  [--no-strip] [--build-type TYPE]
# Defauts : rundir = ../obs-studio-build/build_ubuntu/rundir/<TYPE>
#           (TYPE=Debug par defaut ; RelWithDebInfo pour la release),
#           out = dist/. Avec --build-type, le MANIFEST note le type.
# Sortie : dist/pulsar-linux-x64-v<VERSION>.tar.gz + .sha256
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PARENT_DIR="$(dirname "$REPO_ROOT")"
VERSION="$(tr -d ' \t\r\n' < "$REPO_ROOT/VERSION")"

RUNDIR=""
OUT_DIR="$REPO_ROOT/dist"
STRIP=1
BUILD_TYPE="Debug"
while [ $# -gt 0 ]; do
  case "$1" in
    --rundir) RUNDIR="$2"; shift 2 ;;
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    --no-strip) STRIP=0; shift ;;
    --build-type) BUILD_TYPE="$2"; shift 2 ;;
    *) echo "usage: $0 [--rundir DIR] [--out-dir DIR] [--no-strip] [--build-type TYPE]" >&2; exit 2 ;;
  esac
done
if [ -z "$RUNDIR" ]; then
  for candidate in \
    "$PARENT_DIR/obs-studio-build/build_ubuntu/rundir/$BUILD_TYPE" \
    "$REPO_ROOT/upstream/build_ubuntu/rundir/$BUILD_TYPE"; do
    if [ -x "$candidate/bin/pulsar" ]; then RUNDIR="$candidate"; break; fi
  done
fi
if [ -z "$RUNDIR" ] || [ ! -x "$RUNDIR/bin/pulsar" ]; then
  echo "ERREUR: rundir introuvable (bin/pulsar absent) -- lancer scripts/build-linux.sh d'abord" >&2
  exit 1
fi
LIBDIR="$RUNDIR/lib/x86_64-linux-gnu"
for f in "$LIBDIR/libobs.so.30" "$LIBDIR/libobs-opengl.so.30" \
         "$LIBDIR/libobs-frontend-api.so.30" \
         "$LIBDIR/obs-plugins/obs-websocket.so" \
         "$LIBDIR/obs-plugins/pulsar-multi-stream.so" \
         "$LIBDIR/obs-plugins/obs-filters.so" \
         "$LIBDIR/obs-plugins/linux-v4l2.so" \
         "$LIBDIR/obs-plugins/pulsar-linux-compat.so"; do
  if [ ! -e "$f" ]; then echo "ERREUR: $f absent du rundir" >&2; exit 1; fi
done

NAME="pulsar-linux-x64-v$VERSION"
STAGE="$OUT_DIR/$NAME"
rm -rf "$STAGE"
mkdir -p "$STAGE/bin" "$STAGE/lib/x86_64-linux-gnu/obs-plugins" "$STAGE/share/obs"

for tool in pulsar pulsar-cell pulsar-studio pulsar-twin pulsar-concordia pulsar-theseus continuum_tool continuum_writer; do
  cp "$RUNDIR/bin/$tool" "$STAGE/bin/"
done
test -f "$LIBDIR/obs-plugins/pulsar-continuum.so" || { echo "Missing Continuum module" >&2; exit 1; }
[ -e "$RUNDIR/bin/obs-ffmpeg-mux" ] && cp "$RUNDIR/bin/obs-ffmpeg-mux" "$STAGE/bin/"
cp -a --no-preserve=ownership "$LIBDIR"/libobs.so* "$LIBDIR"/libobs-opengl.so* \
      "$LIBDIR"/libobs-frontend-api.so* "$STAGE/lib/x86_64-linux-gnu/"
# Lien non versionne exige par os_dlopen("libobs-opengl.so").
ln -sf libobs-opengl.so.30 "$STAGE/lib/x86_64-linux-gnu/libobs-opengl.so"
cp -a --no-preserve=ownership "$LIBDIR"/obs-plugins/*.so "$STAGE/lib/x86_64-linux-gnu/obs-plugins/"
# Chantier 5 (F2) : payload CEF a cote de pulsar-browser.so (helper,
# .pak, locales, snapshots) si le plugin browser a ete build
# (--with-browser). Sans lui, paquet v1 inchange.
if [ -e "$LIBDIR/obs-plugins/pulsar-browser.so" ]; then
  for f in pulsar-browser-page chrome-sandbox icudtl.dat resources.pak \
           chrome_100_percent.pak chrome_200_percent.pak \
           snapshot_blob.bin v8_context_snapshot.bin \
           vk_swiftshader_icd.json libvulkan.so.1; do
    cp -a --no-preserve=ownership "$LIBDIR/obs-plugins/$f" \
      "$STAGE/lib/x86_64-linux-gnu/obs-plugins/"
  done
  cp -a --no-preserve=ownership "$LIBDIR/obs-plugins/locales" \
    "$STAGE/lib/x86_64-linux-gnu/obs-plugins/"
  echo "payload CEF inclus (pulsar-browser + runtime)"
fi
cp -a --no-preserve=ownership "$RUNDIR/share/obs/libobs" "$RUNDIR/share/obs/obs-plugins" "$STAGE/share/obs/"
mkdir -p "$STAGE/trinity"
cp "$REPO_ROOT/trinity/README.md" "$STAGE/trinity/"
for component in concordia continuum theseus twin cell studio scanlines mixer concordia/frames; do
  mkdir -p "$STAGE/trinity/$component"
  cp "$REPO_ROOT/trinity/$component/README.md" "$STAGE/trinity/$component/"
done
cp "$REPO_ROOT/docs/linux-port/INSTALL.md" "$STAGE/INSTALL.md"

if [ "$STRIP" = 1 ]; then
  strip "$STAGE/bin/pulsar" "$STAGE"/lib/x86_64-linux-gnu/*.so.30 \
        "$STAGE"/lib/x86_64-linux-gnu/obs-plugins/*.so 2>/dev/null || true
  [ -e "$STAGE/bin/obs-ffmpeg-mux" ] && strip "$STAGE/bin/obs-ffmpeg-mux" || true
  # libcef.so fait ~1,3 Go non strippe (symboles) : le strip ci-dessus
  # (obs-plugins/*.so) le couvre, ainsi que le helper.
  [ -e "$STAGE/lib/x86_64-linux-gnu/obs-plugins/pulsar-browser-page" ] && \
    strip "$STAGE/lib/x86_64-linux-gnu/obs-plugins/pulsar-browser-page" || true
fi

# RUNPATH : ne garder que le chemin relatif $ORIGIN (retire les
# chemins absolus de la machine de build poses par CMake).
if command -v patchelf >/dev/null 2>&1; then
  patchelf --set-rpath '$ORIGIN/../lib/x86_64-linux-gnu' "$STAGE/bin/pulsar"
  [ -e "$STAGE/bin/obs-ffmpeg-mux" ] && \
    patchelf --set-rpath '$ORIGIN/../lib/x86_64-linux-gnu' "$STAGE/bin/obs-ffmpeg-mux"
  for so in "$STAGE"/lib/x86_64-linux-gnu/*.so.30; do
    patchelf --set-rpath '$ORIGIN' "$so"
  done
  for so in "$STAGE"/lib/x86_64-linux-gnu/obs-plugins/*.so; do
    patchelf --set-rpath '$ORIGIN/..' "$so"
  done
  # pulsar-browser resout libcef.so dans son propre repertoire.
  if [ -e "$STAGE/lib/x86_64-linux-gnu/obs-plugins/pulsar-browser.so" ]; then
    patchelf --set-rpath '$ORIGIN:$ORIGIN/..' \
      "$STAGE/lib/x86_64-linux-gnu/obs-plugins/pulsar-browser.so"
    patchelf --set-rpath '$ORIGIN:$ORIGIN/..' \
      "$STAGE/lib/x86_64-linux-gnu/obs-plugins/pulsar-browser-page"
  fi
  echo "RUNPATH nettoye (patchelf)"
else
  echo "AVERTISSEMENT: patchelf absent, RUNPATH absolu de build conserve (inoffensif, \$ORIGIN en premier)" >&2
fi

{
  echo "pulsar-linux-x64 v$VERSION"
  echo "rundir source: $RUNDIR"
  echo "build-type: $BUILD_TYPE"
  echo "plugins:"
  ls "$STAGE/lib/x86_64-linux-gnu/obs-plugins" | sed 's/^/  /'
  echo "dependances systeme: voir INSTALL.md (apt, Ubuntu 24.04)"
} > "$STAGE/MANIFEST.txt"

mkdir -p "$OUT_DIR"
TARBALL="$OUT_DIR/$NAME.tar.gz"
tar --owner=0 --group=0 --numeric-owner -C "$OUT_DIR" -czf "$TARBALL" "$NAME"
(cd "$OUT_DIR" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
echo "OK: $TARBALL ($(du -h "$TARBALL" | cut -f1), stage $(du -sh "$STAGE" | cut -f1))"
cat "$OUT_DIR/$NAME.tar.gz.sha256"
