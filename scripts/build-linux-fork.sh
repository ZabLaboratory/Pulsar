#!/usr/bin/env bash
# build-linux-fork.sh — Build amont Linux du fork OBS (socle Pulsar, etape 1+2).
#
# Reproduit la procedure validee le 2026-12-11 (rapports docs/linux-port/ETAPE1.md
# et ETAPE2.md) :
#   1. dependances apt (Ubuntu 24.04 noble, avec les 2 renommages constates)
#   2. clone du fork ZabLaboratory/obs-studio au pin bd73b922
#   3. application des 23 patches LF portables (etape 0) + des 4 extraits
#      libobs des patches gardes + du fix-up -Werror (etape 2, patches-linux/)
#   4. configure preset ubuntu + -DENABLE_BROWSER=OFF (pas de CEF)
#   5. build ninja -j2 des cibles libobs-opengl obs-x264 obs-ffmpeg obs-nvenc
#      obs-qsv11 obs-frontend-api
#
# Resultat mesure le 2026-12-11 (etape 2) : 15/23 patches portables appliques
# a l'etape 1 + 12/12 (4 extraits libobs + 8 portables dependants + fix-up)
# a l'etape 2, 0 echec ; configure OK (FFnvcodec 12.1.14.0) ; build 55 pas,
# 34 s, 0 erreur, 0 warning ; les 5 composants compilent et lient.
#
# Usage :
#   scripts/build-linux-fork.sh [--patches-dir DIR] [--work-dir DIR] [--fork-dir DIR] [--skip-apt] [--build-type TYPE]
#     --build-type : Debug (defaut, preset ubuntu) ou RelWithDebInfo (release)
#     --patches-dir : copies LF des patches (defaut : ../pulsar-linux/patches-lf
#                     si present, sinon patches-lf/ a cote du script — voir §3)
#     --work-dir    : racine de travail (defaut : ~/workspace/pulsar-linux)
#     --skip-apt    : ne pas lancer apt (dependances deja installees)
# Ne builder JAMAIS dans /tmp (tmpfs 512 Mo sur cette VM).
# Ne touche jamais a main, ne merge rien.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

PATCHES_DIR=""
WORK_DIR="${HOME}/workspace/pulsar-linux"
FORK_DIR=""
SKIP_APT=0
BUILD_TYPE="Debug"

while [ $# -gt 0 ]; do
  case "$1" in
    --patches-dir) PATCHES_DIR="$2"; shift 2 ;;
    --work-dir) WORK_DIR="$2"; shift 2 ;;
    --fork-dir) FORK_DIR="$2"; shift 2 ;;
    --skip-apt) SKIP_APT=1; shift ;;
    --build-type) BUILD_TYPE="$2"; shift 2 ;;
    *) echo "usage: $0 [--patches-dir DIR] [--work-dir DIR] [--fork-dir DIR] [--skip-apt] [--build-type TYPE]" >&2; exit 2 ;;
  esac
done

if [ -z "$PATCHES_DIR" ]; then
  if [ -d "$WORK_DIR/patches-lf" ]; then PATCHES_DIR="$WORK_DIR/patches-lf";
  elif [ -d "$SCRIPT_DIR/../patches-lf" ]; then PATCHES_DIR="$SCRIPT_DIR/../patches-lf";
  elif [ -d "$SCRIPT_DIR/../patches" ]; then
    # Clone frais / CI : copies LF generees depuis patches/ du repo
    # (certains patches y sont en CRLF, git apply les refuse sur Linux).
    PATCHES_DIR="$WORK_DIR/patches-lf"
    mkdir -p "$PATCHES_DIR"
    for f in "$SCRIPT_DIR"/../patches/*.patch; do
      sed 's/\r$//' "$f" > "$PATCHES_DIR/$(basename "$f")"
    done
    echo "patches-lf generes depuis patches/ dans $PATCHES_DIR"
  else echo "ERREUR: patches-lf introuvable (option --patches-dir)" >&2; exit 1; fi
fi

if [ -z "$FORK_DIR" ]; then FORK_DIR="$WORK_DIR/obs-studio-build"; fi
LOG_DIR="$WORK_DIR/logs"
mkdir -p "$LOG_DIR"
PIN="bd73b922891e56839b0bc86bdc519802802f9d68" # pragma: allowlist secret

# --- 1. Dependances apt (liste exacte du script officiel du fork,
#     .github/scripts/utils.zsh/setup_ubuntu + .Aptfile) ---
if [ "$SKIP_APT" -eq 0 ]; then
  echo "== apt-get update =="
  sudo -n apt-get update
  echo "== apt-get install (86 paquets ; 2 noms renommes sur noble) =="
  # libfreetype6-dev -> libfreetype-dev ; libqt6svg6-dev -> qt6-svg-dev (noble).
  sudo -n apt-get install -y \
    build-essential libglib2.0-dev extra-cmake-modules lsb-release dh-cmake \
    libcurl4-openssl-dev libavcodec-dev libavdevice-dev libavfilter-dev \
    libavformat-dev libavutil-dev libswresample-dev libswscale-dev \
    libjansson-dev libx11-xcb-dev libgles2-mesa-dev libwayland-dev \
    libpipewire-0.3-dev libpulse-dev libx264-dev libmbedtls-dev \
    libgl1-mesa-dev uthash-dev libsimde-dev libluajit-5.1-dev python3-dev \
    libx11-dev libxcb-randr0-dev libxcb-shm0-dev libxcb-xinerama0-dev \
    libxcb-composite0-dev libxinerama-dev libxcb1-dev libxcb-xfixes0-dev \
    swig libcmocka-dev libxss-dev libglvnd-dev libxkbcommon-dev \
    libatk1.0-dev libatk-bridge2.0-dev libxcomposite-dev libxdamage-dev \
    libasound2-dev libfdk-aac-dev libfontconfig-dev libfreetype-dev \
    libjack-jackd2-dev libsndio-dev libspeexdsp-dev libudev-dev libv4l-dev \
    libva-dev libvlc-dev libpci-dev libdrm-dev nlohmann-json3-dev \
    libwebsocketpp-dev libasio-dev libqrcodegencpp-dev libffmpeg-nvenc-dev \
    librist-dev libsrt-openssl-dev qt6-base-dev qt6-svg-dev \
    qt6-base-private-dev libvpl-dev libvpl2 \
    ccache cmake curl git jq ninja-build pkg-config
fi

# --- 2. Clone du fork au pin (copie de build, jamais le clone de travail) ---
if [ ! -d "$FORK_DIR/.git" ]; then
  git clone https://github.com/ZabLaboratory/obs-studio.git "$FORK_DIR"
fi
cd "$FORK_DIR"
# Copie de build jetable : repartir propre du pin a chaque run.
# Sans ce reset, un deuxieme run reapplique la serie sur un arbre deja
# patche (mesure 2026-12-11 : 14/31, patches 0066-0068 perdus car
# committes localement puis ecartes par le checkout du pin).
git checkout --quiet "$PIN"
git reset --hard --quiet "$PIN"
# Les fichiers crees par les patches (ex. pulsar-program-present-linux.h)
# survivent a reset --hard : clean obligatoire, build_ubuntu preserve.
git clean -fdq -e build_ubuntu
git submodule update --init --force --quiet plugins/obs-browser plugins/obs-websocket
git -C plugins/obs-browser reset --hard --quiet HEAD
git -C plugins/obs-browser clean -fdq

# --- 3. Application des patches LF, ordre numerique ---
# Etape 2 : les extraits libobs des patches gardes (patches-linux/) sont
# appliques A LEUR PLACE dans la serie numerique -- c'est ce qui fait
# appliquer les 8 portables en echec a l'etape 1 (0016/0018/0026/0045/
# 0046b/0053/0055/0056 attendaient les hunks libobs de 0009/0017/0019/0050).
# Le fix-up -Werror s'applique juste apres 0056. Voir patches-linux/README.md.
PATCH_LOG="$LOG_DIR/patches-apply.log"
: > "$PATCH_LOG"
# Chemin absolu : apply_one cd dans le fork, un chemin relatif
# (bash scripts/build-linux-fork.sh) ne resoudrait plus (mesure : 15/31).
EXTRACTS_DIR="$SCRIPT_DIR/../patches-linux"
apply_one() {
  local file="$1" dir="$2" srcdir="${3:-$PATCHES_DIR}"
  echo "=== $file ===" | tee -a "$PATCH_LOG"
  if (cd "$dir" && git apply --verbose "$srcdir/$file" >> "$PATCH_LOG" 2>&1); then
    echo "APPLY $file rc=0" | tee -a "$PATCH_LOG"
  else
    echo "APPLY $file rc=1 (voir $PATCH_LOG)" | tee -a "$PATCH_LOG"
  fi
}
apply_one "0006-obs-browser-software-osr-and-helper.patch" "$FORK_DIR/plugins/obs-browser"
apply_one "0009-libobs.patch" "$FORK_DIR" "$EXTRACTS_DIR"
for f in \
  0012-feat-libobs-add-low-latency-output-interleaving.patch \
  0013-perf-libobs-decouple-live-video-from-audio-watermark.patch \
  0014-perf-nvenc-drain-ULL-bitstreams-immediately.patch \
  0015-perf-libobs-configurable-aux-view-cache.patch \
  0016-feat-libobs-expose-video-pipeline-stage-telemetry.patch ; do
  apply_one "$f" "$FORK_DIR"
done
apply_one "0017-libobs.patch" "$FORK_DIR" "$EXTRACTS_DIR"
apply_one "0018-feat-libobs-close-video-mix-stage-accounting.patch" "$FORK_DIR"
apply_one "0019-libobs.patch" "$FORK_DIR" "$EXTRACTS_DIR"
for f in \
  0022-perf-libobs-remove-initial-gpu-encode-frame-delay.patch \
  0026-fix-libobs-pipeline-stats-atomic-snapshot.patch \
  0028-feat-libobs-telemetry-output-enqueue-timestamp.patch \
  0030-feat-libobs-interleaver-mutex-wait-telemetry.patch \
  0031-fix-replay-buffer-stop-without-timestamp.patch \
  0045-perf-libobs-preserve-hot-lane-activation.patch \
  0046-perf-libobs-preserve-equal-view-activation.patch \
  0049-fix-telemetry-encode-content-time.patch ; do
  apply_one "$f" "$FORK_DIR"
done
apply_one "0050-libobs.patch" "$FORK_DIR" "$EXTRACTS_DIR"
for f in \
  0051-perf-nvenc-drain-ready-batches.patch \
  0053-fix-libobs-current-readback-audio-alignment.patch \
  0054-fix-libobs-gpu-error-stop-lifecycle.patch \
  0055-perf-libobs-default-qualified-current-readback.patch \
  0056-fix-libobs-auto-readback-hardware-gate.patch ; do
  apply_one "$f" "$FORK_DIR"
done
apply_one "0056-linux-unused-var-fixup.patch" "$FORK_DIR" "$EXTRACTS_DIR"
for f in \
  0057-feat-source-core-memory-readback.patch \
  0058-fix-build-provision-cef-for-full-pulsar.patch \
  0059-fix-source-telemetry-profiling-lease.patch ; do
  apply_one "$f" "$FORK_DIR"
done
# Etape 4 (D5) : patch IDR rebase 0066 (ex-0065 v2, hunk obs-encoder.h
# rebase apres get_pending_packet de 0051), livre dans patches-linux/.
apply_one "0066-feat-libobs-encoder-request-keyframe.patch" "$FORK_DIR" "$EXTRACTS_DIR"
# Encodeur objectif 2 (2026-12-11) : cap ROI QSV v1 0067 (ex-0066 branche
# roi-qsv, renomme selon NUMEROTATION-PATCHES.md), patches-linux/.
apply_one "0067-fix-obs-qsv11-roi-cap-v1.patch" "$FORK_DIR" "$EXTRACTS_DIR"
# Etape 5 (F1) : diagnostics presentation Program OpenGL/EGL 0068 (knob
# PULSAR_EGL_SWAP_INTERVAL + compteurs present), livre dans patches-linux/.
apply_one "0068-linux-opengl-program-present-diagnostics.patch" "$FORK_DIR" "$EXTRACTS_DIR"
# Etape 7 (B3) : backend POSIX shared-memory-queue 0069 (shm_open/mmap +
# semaphore nomme + nettoyage orphelins flock/pid), patches-linux/.
apply_one "0069-linux-shared-memory-queue-posix.patch" "$FORK_DIR" "$EXTRACTS_DIR"
# Continuation chantier 4 : ROI VAAPI 0070 (cap + side-data FFmpeg).
apply_one "0070-linux-ffmpeg-vaapi-roi.patch" "$FORK_DIR" "$EXTRACTS_DIR"
# Fix RTMP 2026-12-11 : decouplage audio/render (0071, snapshot sous lock,
# rendu hors lock) -- sans lui l'audio encode s'arrete a ~5 s en llvmpipe.
apply_one "0071-linux-audio-render-lock-decoupling.patch" "$FORK_DIR" "$EXTRACTS_DIR"
echo "--- resume patches ---"
grep -E '^APPLY' "$PATCH_LOG"
APPLIED="$(grep -c '^APPLY .* rc=0' "$PATCH_LOG")"
echo "appliques: $APPLIED / 34 (23 portables + 4 extraits + 1 fix-up + 0066 IDR + 0067 ROI QSV + 0068 present + 0069 smq POSIX + 0070 VAAPI ROI + 0071 audio/render)"
if [ "$APPLIED" != "34" ]; then
  echo "ERREUR: serie de patches incomplete ($APPLIED/34) -- build refuse (voir $PATCH_LOG)" >&2
  exit 1
fi

# --- 4. Configure preset ubuntu, sans browser (evite le telechargement CEF) ---
cmake --preset ubuntu -DENABLE_BROWSER=OFF -DCMAKE_BUILD_TYPE="$BUILD_TYPE" 2>&1 | tee "$LOG_DIR/configure.log"

# --- 5. Build ninja -j2 (RAM limitee : 8 Go, ~1-2 Go libres) ---
# Forme exacte validee le 2026-12-11 (ninja direct dans build_ubuntu).
# Etape 2 : obs-frontend-api rejoint les 4 cibles de l'etape 1 -- le stub
# et pulsar-websocket lient libobs-frontend-api.so.
START=$(date +%s)
cd "$FORK_DIR/build_ubuntu"
# Cibles plugins = jeu complet du tarball (23 .so avec pulsar/websocket) :
# sans elles un rundir frais (ex. RelWithDebInfo) ne contient que 9 plugins
# et le tarball release perd decklink/capture/filters/outputs/... (mesure
# 2026-12-11 : 307 entrees / 4,8 Mo contre 1389 / 6,5 Mo en Debug).
ninja -j2 libobs-opengl obs-x264 obs-ffmpeg obs-ffmpeg-mux obs-nvenc obs-qsv11 obs-frontend-api \
  decklink image-source linux-alsa linux-capture linux-pipewire \
  linux-pulseaudio linux-v4l2 obs-filters obs-outputs obs-transitions \
  obs-vst rtmp-services text-freetype2 vlc-video 2>&1 | tee "$LOG_DIR/build.log"
echo "BUILD_SECONDS=$(( $(date +%s) - START ))"
echo "OK : artefacts dans $FORK_DIR/build_ubuntu/{libobs,libobs-opengl,plugins/{obs-ffmpeg,obs-nvenc,obs-x264},frontend/api}"
# Etape 2 : le staging rundir du fork copie libobs-opengl.so.30 et cree le
# lien .so.0, mais pas le lien non versionne libobs-opengl.so que
# os_dlopen("libobs-opengl.so") exige au reset_video. Sans lui, le premier
# demarrage echoue avec "libobs-opengl.so: cannot open shared object file".
# (Ecart de staging du fork, pas du code Pulsar.)
ln -sf libobs-opengl.so.30 \
  "$FORK_DIR/build_ubuntu/rundir/$BUILD_TYPE/lib/x86_64-linux-gnu/libobs-opengl.so"
echo "OK : lien libobs-opengl.so -> libobs-opengl.so.30 dans le rundir"
