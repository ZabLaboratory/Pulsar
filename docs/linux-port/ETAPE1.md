# ÉTAPE 1 — Build amont Linux du fork OBS — RAPPORT LIVRÉ

**Date :** 2026-12-11
**Objectif :** goal_7e243009a2f4 — portage complet de Pulsar sur Linux
**Statut : LIVRÉ — build amont OK sur 15/23 patches, 4/4 composants compilent.**
**Procédure reproductible :** `scripts/build-linux-fork.sh` (cette branche).
**Base :** fork `ZabLaboratory/obs-studio`, pin `bd73b922891e56839b0bc86bdc519802802f9d68`.

## 0. Verdict en une phrase

Le socle compile : `libobs-opengl`, `obs-x264`, `obs-ffmpeg` (VAAPI inclus) et
`obs-nvenc` (FFnvcodec 12) se buildent en 20 s, 154/154 pas, 0 erreur,
0 warning — mais seulement 15 des 23 patches portables s'appliquent seuls,
les 8 autres dépendent des hunks libobs des patches gardés 0009/0017/0019/0050.

## 1. Dépendances : 86/86 résolues

Blocage levé : le verrou apt était tenu par un `apt-get update` d'un autre
travail (PID 2438, job blue-linux-installer, 07:16–07:31 CET) — attendu sans le
tuer, puis listes Ubuntu récupérées (59 fichiers). `apt-get update` :
`UPDATE_EXIT=0`. Installation : `INSTALL_EXIT=0`, 0 erreur.

- 84 paquets installés tels quels depuis la liste du script officiel du fork
  (`setup_ubuntu` + `.Aptfile`) : Qt6 6.4.2, FFmpeg dev 6.1.1, libx264-dev,
  libva-dev 2.20.0, libvpl-dev 2023.3.0, libffmpeg-nvenc-dev 12.1.14.0,
  ninja-build 1.11.1, ccache 4.9.1, cmake 3.28.3, jq, etc.
- 2 renommages sur noble (24.04) :
  - `libfreetype6-dev` n'existe pas → `libfreetype-dev` 2.13.2 (déjà présent
    comme dépendance).
  - `libqt6svg6-dev` n'existe pas → `qt6-svg-dev` 6.4.2, installé ensuite
    (`EXIT=0`).
- Log : `~/workspace/pulsar-linux/logs/apt-install.log`.

## 2. Configure : OK en 5 s

`cmake --preset ubuntu -DENABLE_BROWSER=OFF` — `CONFIGURE_EXIT=0`.
Preset `ubuntu` : générateur Ninja, `CMAKE_BUILD_TYPE=Debug`,
`ENABLE_AJA=false`, `ENABLE_VLC=true`, `ENABLE_WAYLAND=true`,
`ENABLE_WEBRTC=false`.

- Sous-module `obs-websocket` manquant dans la copie (`Required submodule
  'obs-websocket' not available`, `plugins/CMakeLists.txt:39`) : initialisé
  (`1fcb95b1`, 5.7.3). Le script reproduit cette étape.
- Détections : FFmpeg 6.1, **FFnvcodec v12.1.14.0 (12)**,
  modules activés : `obs-ffmpeg`, `obs-nvenc`, `obs-x264`, `obs-qsv11`,
  `libobs-opengl`, Wayland, PipeWire, PulseAudio.
- `-DENABLE_BROWSER=OFF` évite le téléchargement CEF 6533 (hors périmètre v1).
- Log : `~/workspace/pulsar-linux/logs/configure.log`.

## 3. Patches : 15/23 appliqués, 8 en échec (mesuré, non compensé)

Copies LF (`~/workspace/pulsar-linux/patches-lf/`), ordre numérique,
0006 dans le sous-module `plugins/obs-browser`. Log :
`~/workspace/pulsar-linux/logs/patches-apply.log`.

**Appliqués (15) :** 0006, 0012, 0013, 0014, 0015, 0022b, 0028, 0030, 0031,
0049, 0051, 0054, 0057, 0058, 0059. 17 fichiers modifiés dans la copie de build
(+ 3 dans obs-browser), 347 insertions / 42 suppressions.

**En échec (8)** — `git apply` atomique par patch, rien n'est appliqué pour
chacun. Cause unique : les pré-images attendent des hunks des patches gardés
(0009/0017/0019/0050), absents du sous-ensemble. Erreurs littérales :

| Patch | Erreur littérale (1re) |
|---|---|
| 0016 | `error: patch failed: libobs/obs-video.c:1124` — contexte `obs_view_apply_pending_atomic_swap` + `source_profiler_render_begin` (0009/0017) |
| 0018 | `error: patch failed: libobs/obs-internal.h:1268` (`borrowed_video_active`, 0017) ; `libobs/obs-video.c:935` ; `libobs/obs.h:935` (`struct obs_video_mix_pipeline_stats`, 0016/0017) |
| 0026 | `error: patch failed: libobs/obs-internal.h:1268` ; `libobs/obs-output.c:204` ; `libobs/obs-video.c:130` ; `libobs/obs.c:623` |
| 0045 | `error: while searching for: struct obs_source *old_second = swap->second_view->channels[swap->second_channel];` (dual-lane swap, 0009) |
| 0046b | `error: while searching for: const bool preserve_active_pair =` (introduit par 0045) |
| 0053 | `error: patch failed: libobs/obs-video.c:974` — contexte `bool current_content = current_readback;` + staging GPU `#ifdef _WIN32` (0019/0050) |
| 0055 | `error: patch failed: libobs/obs-video.c:923` (idem) |
| 0056 | `error: patch failed: libobs/obs-video.c:927` (idem) |

Constat nouveau vs étape 0 : la dépendance est plus large que prévu —
0016 dépend de 0009 (gardé), 0045/0046b aussi, pas seulement
0018/0026/0053/0055/0056 de 0017/0019/0050. **Non compensé** : les patches
gardés n'ont pas été appliqués (décision d'étape ultérieure) ; la voie reste
l'extraction des hunks libobs des 6 gardés (0009, 0017, 0019, 0042, 0050,
0052), pas leur application entière. Le patch IDR v2 n'est pas appliqué
(rebase 1 hunk nécessaire, itération 4).

## 4. Build : 4/4 composants compilent

`ninja -j2 libobs-opengl obs-x264 obs-ffmpeg obs-nvenc` dans `build_ubuntu`.
Log : `~/workspace/pulsar-linux/logs/build.log`.

| Composant | Artefact | Verdict |
|---|---|---|
| libobs (+ libobs-opengl) | `build_ubuntu/libobs/libobs.so.30` (3,4 Mo, ELF, debug_info, not stripped), `libobs-opengl/libobs-opengl.so.30` (1,1 Mo) | ✅ compile, 0 warning |
| obs-x264 | `plugins/obs-x264/obs-x264.so` (81 Ko) | ✅ compile |
| obs-ffmpeg / VAAPI | `plugins/obs-ffmpeg/obs-ffmpeg.so` (790 Ko) ; objets `obs-ffmpeg-vaapi.c.o`, `vaapi-utils.c.o` compilés ; symboles `av1_vaapi`, `ffmpeg_vaapi` présents | ✅ compile |
| obs-nvenc | `plugins/obs-nvenc/obs-nvenc.so` (972 Ko) ; encodeurs `obs_nvenc_{h264,hevc,av1}_{cuda,soft,tex}` présents ; headers `ffnvcodec/nvEncodeAPI.h` (1452 références NV_ENC) | ✅ compile |

- **154/154 pas, `BUILD_EXIT=0`, 20 s, 0 erreur, 0 warning.**
- `ldd` : aucune bibliothèque manquante sur les 3 plugins.
- Symbole patché vérifié dans libobs : `source_profiler_request_telemetry`
  (patch 0059).
- Machine : 4 CPU, 8 Go RAM, `ninja -j2`, 6,7 Go libres sur `/` en fin de
  build (attention : le disque est juste, 7,5 Go au total).

## 5. Non mesuré (exige une machine Linux avec GPU)

Aucune preuve d'exécution : pas de lancement d'OBS, pas d'encodage réel
(x264/NVENC/VAAPI), pas de rendu OpenGL — la VM n'a ni GPU ni affichage.
Ces preuves exigent une machine Linux avec GPU ; elles ne sont pas simulées.

## 6. Fichiers livrés (cette branche, 1 commit)

- `scripts/build-linux-fork.sh` — procédure complète reproductible
  (deps apt + clone pin + 23 patches LF + configure preset ubuntu
  `-DENABLE_BROWSER=OFF` + build `ninja -j2` des 4 cibles).
- `docs/linux-port/ETAPE1.md` — ce fichier.

Hors repo (VM, `~/workspace/pulsar-linux/`) : copie de build
`obs-studio-build/` (15 patches appliqués, build `build_ubuntu/`),
logs `logs/{apt-install,configure,patches-apply,build}.log`.
