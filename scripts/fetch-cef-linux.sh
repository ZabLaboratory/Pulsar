#!/usr/bin/env bash
# fetch-cef-linux.sh -- Provisionne CEF Linux pour pulsar-browser
# (chantier 5, blocage F2).
#
# Version : CEF 127.3.5+g114ea2a, Chromium 127.0.6533.120 -- exactement
# le Chromium du CEF Windows vendu (cef_binary_6533_windows_x64_v2,
# runtime 127.0.6533.120 constate dans evidence/). Le CDN OBS ne publie
# pas de build Linux 6533 (cef_binary_6533_linux64.tar.bz2 et variantes
# linux_x64 : 404 verifies le 2026-12-11) : OBS Linux obtient son CEF
# par les distributions / Flatpak, construit depuis le fork CEF d'OBS
# (define CEF_OSR_EXTRA_INFO, textures DMA-BUF). Ici on prend le
# binaire officiel CEF (Spotify CDN), distribution "minimal" : memes
# headers/API Chromium 6533, mais sans CEF_OSR_EXTRA_INFO, donc sans
# le chemin textures partagees DMA-BUF (rendu logiciel OnPaint ; voir
# plugins/pulsar-browser/CMakeLists.txt et docs/linux-port/BROWSER.md).
#
# Destination par defaut : <repo>/.deps/cef_binary_6533_linux_x64
# (miroir du vendoring Windows upstream/.deps/cef_binary_6533_windows_x64,
# gitignore). CMake cherche aussi upstream/.deps/cef_binary_*linux* et
# accepte -DPULSAR_CEF_ROOT=<dir>.
#
# Usage : scripts/fetch-cef-linux.sh [--dest DIR] [--force]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

CEF_VERSION="127.3.5+g114ea2a+chromium-127.0.6533.120"
CEF_ARCHIVE="cef_binary_${CEF_VERSION}_linux64_minimal.tar.bz2"
CEF_URL="https://cef-builds.spotifycdn.com/cef_binary_127.3.5%2Bg114ea2a%2Bchromium-127.0.6533.120_linux64_minimal.tar.bz2"
# SHA1 publie par l'index officiel cef-builds.spotifycdn.com/index.json
CEF_SHA1="5116dec271b16baf3940bdb51a900fb5138c7f76" # pragma: allowlist secret
CEF_SIZE=354893823

DEST="$REPO_ROOT/.deps/cef_binary_6533_linux_x64"
FORCE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dest) DEST="$2"; shift 2 ;;
    --force) FORCE=1; shift ;;
    *) echo "usage: $0 [--dest DIR] [--force]" >&2; exit 2 ;;
  esac
done

if [ "$FORCE" = 0 ] && [ -f "$DEST/include/cef_version.h" ] && \
   grep -q "CHROME_VERSION_BUILD 6533" "$DEST/include/cef_version.h"; then
  echo "OK : CEF 6533 deja provisionne dans $DEST"
  exit 0
fi

mkdir -p "$(dirname "$DEST")"
TMP_ARCHIVE="$(dirname "$DEST")/$CEF_ARCHIVE"
if [ ! -f "$TMP_ARCHIVE" ] || \
   [ "$(stat -c%s "$TMP_ARCHIVE" 2>/dev/null || echo 0)" != "$CEF_SIZE" ]; then
  echo "== telechargement $CEF_ARCHIVE ($CEF_SIZE octets) =="
  curl -L --retry 3 -o "$TMP_ARCHIVE.part" "$CEF_URL"
  mv "$TMP_ARCHIVE.part" "$TMP_ARCHIVE"
fi

echo "== verification SHA1 =="
echo "$CEF_SHA1  $TMP_ARCHIVE" | sha1sum -c -

echo "== extraction vers $DEST =="
rm -rf "$DEST.tmp"
mkdir -p "$DEST.tmp"
tar --no-same-owner -xjf "$TMP_ARCHIVE" -C "$DEST.tmp" --strip-components=1
rm -rf "$DEST"
mv "$DEST.tmp" "$DEST"

grep -E "CEF_VERSION |CHROME_VERSION_(MAJOR|BUILD|PATCH) " \
  "$DEST/include/cef_version.h" || true
echo "OK : CEF Linux provisionne dans $DEST"
echo "     configure : -DPULSAR_BUILD_BROWSER=ON -DPULSAR_CEF_ROOT=$DEST"
