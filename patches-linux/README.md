# patches-linux/ — extraits libobs des patches gardés + fix-up Linux

Etape 2 du socle Linux (2026-12-11). Les patches gardés 0009/0017/0019/0050
ne peuvent pas s'appliquer entiers sur Linux : leur moitié win-dshow n'a
aucune cible compilée sous Linux. Le build headless exige pourtant les API
libobs qu'ils introduisent — le stub ne compile pas sans elles (125 erreurs,
voir `docs/linux-port/ETAPE2.md` §3). On extrait donc **uniquement les
hunks `libobs/`** de ces quatre patches, sans rien inventer : les sections
win-dshow sont écartées, les sections libobs sont reprises telles quelles.

Générés par `~/workspace/pulsar-linux/extract-libobs-hunks.py` (copie de
travail hors repo) depuis les copies LF `patches-lf/` de l'étape 0.

## Contenu

| Fichier | Source | Sections libobs gardées | Sections écartées | API apportées |
|---|---|---|---|---|
| `0009-libobs.patch` | `0009-feat-libobs-add-frame-boundary-dual-lane-swaps.patch` | 5 (`obs-internal.h`, `obs-video.c`, `obs-view.c`, `obs.c`, `obs.h`) | 6 win-dshow | `obs_view_queue_atomic_swap_with_floor`, `obs_get_main_view`, `obs_view_cancel_atomic_swap` |
| `0017-libobs.patch` | `0017-perf-libobs-pipeline-borrowed-preview-publication.patch` | 6 (`obs-internal.h`, `obs-output.c`, `obs-output.h`, `obs-video.c`, `obs.c`, `obs.h`) | 1 (`virtualcam.c`) | `obs_video_add/remove_borrowed_callback` |
| `0019-libobs.patch` | `0019-perf-win-dshow-pipeline-program-return-publication.patch` | 1 (`obs-video.c`) | 1 (`virtualcam.c`) | publication Program/Preview (readback) |
| `0050-libobs.patch` | `0050-perf-libobs-current-readback-content-identity.patch` | 5 (`media-io/video-io.c/.h`, `obs-encoder.c/.h`, `obs-video.c`) | 1 (`virtualcam.c`) | `video_data.content_pts_ns` |
| `0056-linux-unused-var-fixup.patch` | fix-up Linux, pas un extrait | — (`obs-video.c`, 2 gardes `#ifdef _WIN32`) | — | rien : les variables `hardware_readback_capable` et `qualified_readback` (0053/0055/0056) ne sont utilisées que sous `#ifdef _WIN32` ; non gardées, elles cassent le build libobs avec `-Werror=unused-variable` sur Linux. Code Windows byte-identique. Généré par `git diff` sur la base 12-patches, vérifié par `git apply --check` + application dans un clone scratch. |

## Ordre d'application (dans la copie de build du fork)

Ordre numérique, extraits à leur place dans la série — c'est l'ordre qui
fait appliquer les 8 portables en échec à l'étape 1 :

```
0006 (obs-browser, sous-module)
0009-libobs, 0012, 0013, 0014, 0015,
0016, 0017-libobs, 0018, 0019-libobs, 0022b, 0026,
0028, 0030, 0031, 0045, 0046b, 0049,
0050-libobs, 0051, 0053, 0054, 0055, 0056,
0056-linux-unused-var-fixup,
0057, 0058, 0059,
0066 (IDR, itération 4),
0067 (ROI QSV v1, encodeur objectif 2, 2026-12-11),
0068 (présentation OpenGL, itération 5),
0069 (shared-memory-queue POSIX + orphelins, itération 7 + continuation),
0070 (ROI VAAPI, continuation),
0071 (découplage audio/render, fix RTMP 2026-12-11)
```

Résultat mesuré 2026-12-11 : **12/12 appliqués, 0 échec** (11 extraits +
portables + fix-up ; vérifié une seconde fois dans un clone scratch
indépendant de la copie de build). Le script `scripts/build-linux-fork.sh`
(§3) applique cette séquence.

## Ce qui n'est PAS extrait

- Les moitiés win-dshow de 0009/0017/0019/0050 : abandonnées en v1 Linux
  (caméra virtuelle hors périmètre, décision étape 0 §6.1).
- 0042 et 0052 (gardés, partie `libobs/graphics/` et `threading.h` /
  `nvenc`) : non requis par le build headless — à extraire quand un
  consommateur Linux les exigera.
- Le patch IDR : livré en itération 4, voir ci-dessous.

## 0066 — IDR `obs_encoder_request_keyframe()` (itération 4, D5)

`0066-feat-libobs-encoder-request-keyframe.patch` : rebase du patch IDR
v2 (ex-0065) sur la série Linux complète. 1 seul hunk en conflit
(`libobs/obs-encoder.h`) : `request_keyframe` est appendu après
`get_pending_packet` (0051 ; commentaire retouché par 0052, non appliqué
dans la série Linux) au lieu d'après `get_priming_samples`. Reste
celui de la v2 plus une garde `context.data` NULL (segfault mesuré par
la probe ROI sur encodeur non initialisé, corrigé) : 102 insertions,
6 fichiers, commentaires renommés 0065 → 0066. Application en dernier, après 0059.
`git apply --check` OK aller (clone scratch sur la série complète) et
retour (copie de build appliquée) ; compilation libobs + obs-x264 +
obs-nvenc mesurée en itération 4 (`NV_ENC_PIC_FLAG_FORCEIDR` résout
dans les headers FFnvcodec installés). Preuve 100 Takes : PC ou machine
Linux avec GPU, non simulée.

**Collision tranchée (2026-12-11)** : file d'allocation append-only
dans `docs/linux-port/NUMEROTATION-PATCHES.md` — 0066 IDR, **0067 ROI
QSV** (branche `Anaïs-Recherche-pulsar-roi-qsv`, tête `ece1fc2f`, à
renommer 0066 → 0067 sur cette branche), 0068 présentation, 0069 smq
POSIX, 0070 ROI VAAPI. Entrée dans `patches/` de main sans renommage.
Le patch ROI QSV lui-même n'est pas recopié ici : `git apply --check`
OK sur la copie de build Linux (itération 4), compilation obs-qsv11
avec le cap ROI v1 vérifiée dans la copie de build.

## 0068 — Présentation Program OpenGL/EGL (itération 5, F1)

`0068-linux-opengl-program-present-diagnostics.patch` (ex-0067) : contrepartie Linux
du patch 0065 (file D3D11). EGL n'a ni maximum-frame-latency ni waitable
object : pas de file à borner, le compositeur/serveur X possède le rythme.
Le patch apporte le knob opt-in `PULSAR_EGL_SWAP_INTERVAL=0|1` (défaut 0,
valeur historiquement codée en dur dans `gl-x11-egl.c`/`gl-wayland-egl.c`)
et des compteurs readiness/present exportés par
`pulsar_opengl_program_present_snapshot()` (`gl-nix.c`, header
`pulsar-program-present-linux.h`). 100 insertions, 5 fichiers, défaut et
Windows inchangés. Généré par `git diff` sur la copie de build (série
complète + 0066), `git apply --check -R` OK, compilation libobs-opengl
mesurée, probe `tests/program-present-linux-probe` PASS sous
Xvfb/llvmpipe (voir `docs/linux-port/ETAPE5.md`). Preuve d'affichage réelle
(GPU + écran, latence de présentation) : non simulée.

## 0069 — `shared-memory-queue` POSIX + orphelins (itération 7, B3)

`0069-linux-shared-memory-queue-posix.patch` (ex-0068) : le fichier du fork
(229 lignes au pin, pas 609 — les patches 0011/0023/0035/0040/0048
qui l'étendent ne sont pas dans la série Linux) était Win32
uniquement. Le patch garde le code Windows byte-identique sous
`#ifdef _WIN32` et ajoute le backend POSIX sous `#else` :
`shm_open`/`mmap` (lecteur `PROT_READ`, atomic loads uniquement) +
sémaphore nommé comme jeton d'exclusion writer (`O_EXCL`, comme la
sonde `OpenFileMappingW` ; unlink writer avec l'objet shm). Layout
inchangé (`queue_header` + 3 slots) ; `reserved[0..2]`, à zéro dans
la file legacy, portent magic POSIX, version metadata et taille de
frame-header. Les files nommées de retour utilisent le layout
0011/0023 (seqlock + metadata 576 o) ; `OBSVirtualCamVideo` garde
son header legacy 32 o. L'API étendue 0011/0023/0048
(`write_ex`/`read_ex`/`has_unread_frame`/compteurs) est déclarée
sans condition dans le header et implémentée côté POSIX ; côté
Windows elle vient toujours de la série `patches/`. Nettoyage des
orphelins (continuation chantier 3) : le writer tient un
`flock(LOCK_EX)` sur le fd shm toute sa vie (libéré par le noyau à
toute mort, SIGKILL inclus) et estampille `reserved[3]` = pid,
`reserved[4..5]` = start-time /proc, `reserved[6]` = version du
protocole. `video_queue_create_named()` balaye `/dev/shm`
(`video_queue_sweep_orphans()`, exporté POSIX uniquement) et ne
récupère une file que si le verrou est libre ET le writer estampillé
prouvablement parti (pid mort ou réutilisé), ou état `STOPPING` ;
file legacy sans estampille : `STOPPING` ou âge > 300 s seulement.
Sémaphore orphelin seul : unlink sous propriété du shm. Un writer
vivant n'est jamais volé. Appliqué après 0068 par
`scripts/build-linux-fork.sh` (compteur 32 avec 0070). Preuves :
compilation `-Wall -Wextra -Werror` propre, CTest
`return-queue-runtime` + `return-queue-orphan` PASS (writer SIGKILL
récupéré, writer vivant refusé, `/dev/shm` propre).

## 0070 — ROI VAAPI (continuation chantier 4)

`0070-linux-ffmpeg-vaapi-roi.patch` : au pin, aucune des 6 infos
VAAPI ne déclare `OBS_ENCODER_CAP_ROI` et le chemin d'encode ne
consomme jamais les régions (aucun `obs_encoder_has_roi/enum_roi`
dans `obs-ffmpeg-vaapi.c`) — contrairement au QSV v1, ce n'est pas
un simple oubli de déclaration : déclarer le cap seul rendrait la
ROI silencieusement ignorée. FFmpeg consomme la ROI VAAPI via le
side-data `AV_FRAME_DATA_REGIONS_OF_INTEREST` (`vaapi_encode`,
`roi_allowed` H.264/HEVC, gate driver `VAConfigAttribEncROI` dans
FFmpeg). Le patch fait les deux moitiés : cap sur les infos H.264 et
HEVC (copy + texture), attache des régions libobs en side-data à
chaque frame dans `vaapi_encode_internal` (`qoffset = -priority`,
convention obs-x264). Infos AV1 non déclarées : `roi_allowed` pour
`av1_vaapi` non établi, cap non prouvé. Sans ROI ajoutée, aucun
side-data, chemin d'encode inchangé. Preuve : build obs-ffmpeg +
cap lu par `encoder-roi-probe` dans le `.so` construit ; effet ROI
sur la qualité = machine Linux avec GPU VAAPI, non simulé.

## 0071 — Découplage audio/render (fix RTMP 2026-12-11)

`0071-linux-audio-render-lock-decoupling.patch` : le thread audio
bloquait ~100 ms par tick de 21 ms derrière le rendu llvmpipe
(`mixes_mutex` tenu pendant `output_frame`, `channels_mutex` pendant
`obs_view_render`, `full_lock` de scène pendant l'énumération des
sources actives) ; la timeline audio avançait ~1/8 du temps réel,
l'AAC encodé s'arrêtait à ~5 s d'un stream de 35 s, trou vidéo de
2,0 s au démarrage et chute adaptive. Correctif : snapshot sous
lock, travail hors lock, références pour la durée de vie (sources
de canal, sources énumérées, nouveau refcount sur
`obs_core_video_mix`). Après : audio complet 35,03 s, gap vidéo max
34 ms, 0 frame droppée, pas de chute adaptive, 2672 kbps moyens
pour 2628 visés. Le lag de composition llvmpipe (~68 % à 720p30)
est inchangé : c'est le coût du rendu logiciel, pas un verrou.
