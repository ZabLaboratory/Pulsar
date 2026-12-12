# Pulsar sur Linux — installation (v1, socle Linux)

Périmètre : binaire headless `pulsar` + libobs (OpenGL/EGL) +
plugins portables + obs-websocket + `pulsar-linux-compat`
(RNNoise/gblur/chromakey, retour Program/Preview POSIX, fallback
caméra virtuelle v4l2loopback — voir `ETAPE6-7.md`). Browser/CEF
Linux (même Chromium 127.0.6533.120 que Windows) en opt-in
`--with-browser`, défaut OFF (voir `BROWSER.md`). Présentation =
offscreen EGL (pas d'écran requis ; un serveur X virtuel suffit).

Cible vérifiée : **Ubuntu 24.04 (noble) x86_64**. Le tarball de
release est produit depuis un build `RelWithDebInfo` strippé
(`scripts/build-linux.sh --build-type RelWithDebInfo --package`) ;
le défaut des scripts reste `Debug` pour le développement.

## Option A — tarball (recommandé pour tester)

### 1. Prérequis système

```bash
sudo apt-get update
sudo apt-get install -y \
  libqt6widgets6t64 libavcodec60 libavformat60 libavutil58 \
  libswscale7 libswresample4 libx264-164 libva2 libva-drm2 libvpl2 \
  libpulse0 libpipewire-0.3-0t64 libwayland-client0 libegl1 libgl1 \
  libjansson4 libcurl4t64 libfreetype6 libfontconfig1 \
  libsrt1.5-openssl librist4 libvlc5 libv4l-0t64 libasound2t64 \
  libavdevice60 libavfilter9 libspeexdsp1 libmbedtls14 \
  libxcb-xinerama0 libxcb-composite0 libpci3 \
  xvfb
```

Les 7 paquets `libavdevice60 libavfilter9 libspeexdsp1
libmbedtls14 libxcb-xinerama0 libxcb-composite0 libpci3` sont
obligatoires : sans eux, `obs-ffmpeg.so` / `obs-outputs.so` ne se
chargent pas (dépendances directes non tirées par les autres
paquets) et Pulsar ne peut ni streamer ni lire de média. Depuis le
correctif RTMP du 2026-12-11, le démarrage échoue bruyamment
(`PULSAR_RUNTIME_ERROR code=critical_module_missing`, pas de
`PULSAR_READY`) si un module critique (`obs-outputs`, `obs-ffmpeg`,
`obs-x264`, `rtmp-services`) ne charge pas, au lieu de démarrer
dégradé en silence.

`xvfb` n'est nécessaire que sans serveur X/Wayland réel (headless).
Sur une machine avec GPU NVIDIA, NVENC exige en plus le pilote
propriétaire (`libnvidia-encode.so.1`) ; VAAPI/QSV exigent
`/dev/dri` (Intel/AMD). Sans GPU, l'encodeur actif est x264.

### 2. Extraction et lancement

```bash
tar -xzf pulsar-linux-x64-v3.0.3.tar.gz
cd pulsar-linux-x64-v3.0.3
# Headless (X virtuel) :
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp &
DISPLAY=:99 PULSAR_PORT=4455 PULSAR_PASSWORD=<redacted> \
  PULSAR_RUNTIME_ROOT="$PWD/state" ./bin/pulsar
```

Le démarrage publie `PULSAR_READY ...` sur stdout quand
obs-websocket écoute. Arrêt gracieux : `SIGTERM` (exit 0).
Avec un vrai serveur X ou Wayland, lancer `./bin/pulsar` directement
sans Xvfb.

Layout du tarball (layout rundir OBS, ne pas déplacer les morceaux
séparément — les chemins sont relatifs à l'exécutable) :

```
bin/pulsar, bin/obs-ffmpeg-mux
lib/x86_64-linux-gnu/libobs.so*, libobs-opengl.so*,
                     libobs-frontend-api.so*, obs-plugins/*.so
share/obs/{libobs,obs-plugins}/   (effets, locales, assets)
INSTALL.md, MANIFEST.txt
```

## Option B — build depuis les sources

Prérequis : Ubuntu 24.04, accès au fork `ZabLaboratory/obs-studio`
(pin `bd73b922`), ~10 Go de disque, ne pas builder dans `/tmp`
(tmpfs). Le script installe les dépendances apt (86 paquets, liste
du fork), clone le fork, applique les 34 patches de la série Linux
(23 portables + 4 extraits libobs + fix-up + 0066 IDR + 0067 ROI QSV +
0068 présentation + 0069 shared-memory-queue POSIX + 0070 ROI VAAPI +
0071 découplage audio/render — voir NUMEROTATION-PATCHES.md),
configure le preset
`ubuntu` avec `-DENABLE_BROWSER=OFF`, puis build Pulsar.

```bash
scripts/build-linux.sh --build-type RelWithDebInfo --package  # release
scripts/build-linux.sh --package     # Debug (défaut)
# ou par étapes (même --build-type partout) :
scripts/build-linux-fork.sh --build-type RelWithDebInfo   # --skip-apt si deps là
scripts/build-linux-pulsar.sh --build-type RelWithDebInfo --build-dir ../pulsar-build-relwithdebinfo
scripts/package-linux.sh --build-type RelWithDebInfo      # dist/*.tar.gz
```

`patchelf` (optionnel, `sudo apt-get install patchelf`) nettoie le
RUNPATH absolu de la machine de build dans le tarball ; sans lui le
paquet fonctionne quand même (`$ORIGIN` est en premier).

## Tester

Depuis un build (repo) :

```bash
ctest --test-dir ../pulsar-build --output-on-failure   # 14 tests (14/14 le 2026-12-11)
scripts/run-probes.sh                                  # loopback + plugins
```

Depuis le tarball extrait (vérification d'installation) :

```bash
scripts/run-probes.sh --exe /chemin/extraction/bin/pulsar
```

`run-probes.sh` spawn le binaire sous Xvfb, vérifie le bind loopback
obs-websocket, l'auth, le refus de lease dupliquée, l'arrêt SIGTERM
exit 0, et l'enregistrement des 4 plugins portables + le manifest
encodeurs (x264 sans GPU ; `vaapi`/`nvenc`/`qsv` dès que le matériel
répond).

## Limites connues v1

- Encode réel VAAPI/NVENC/QSV, affichage GPU/écran, latence de
  présentation : exigent une machine Linux avec GPU — non prouvés
  en VM (llvmpipe).
- Browser/CEF : opt-in `--with-browser` (rendu logiciel OnPaint
  prouvé en VM ; textures DMA-BUF = fork CEF OBS + GPU, non prouvées).
- Caméra virtuelle : `virtualcam_output` câblé (stock linux-v4l2 ou
  fallback Pulsar) ; start réel exige le module noyau v4l2loopback
  sur la machine (`modprobe v4l2loopback exclusive_caps=1
  card_label='OBS Virtual Camera'`), absent en VM.
- nv-filters : remplacés (RNNoise, gblur, chromakey) sauf
  autoframe/eye-contact, sans équivalent Linux.
- Tarball release `RelWithDebInfo` strippé, **non signé** ; pas encore de
  `.deb`/AppImage. Job CI `linux-native` non installé : push du workflow
  bloqué (403, scope workflows) — diff prêt dans
  `pipeline-linux-native.patch`, aucun run CI volontaire.
- Un writer `shared-memory-queue` tué brutalement (SIGKILL) laisse
  l'objet shm + le sémaphore dans `/dev/shm`, mais le prochain
  `video_queue_create_named()` les récupère (flock writer + pid
  estampillé, patch 0069) ; un writer vivant n'est jamais volé.
