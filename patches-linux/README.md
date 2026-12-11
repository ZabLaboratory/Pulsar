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
0067 (présentation OpenGL, itération 5),
0068 (shared-memory-queue POSIX, itération 7)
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

**Collision de numéro à trancher** : le patch ROI QSV (branche
`Anaïs-Recherche-pulsar-roi-qsv`, tête `ece1fc2f`) revendique aussi
0066. `patches-linux/` est une série séparée ; quand les deux patches
entreront dans `patches/` de main, un des deux devra passer en 0067.
Le patch ROI QSV lui-même n'est pas recopié ici : `git apply --check`
OK sur la copie de build Linux (itération 4), compilation obs-qsv11
avec le cap ROI v1 vérifiée dans la copie de build.

## 0067 — Présentation Program OpenGL/EGL (itération 5, F1)

`0067-linux-opengl-program-present-diagnostics.patch` : contrepartie Linux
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
(GPU + écran, latence de présentation) : non simulée. Numéro : si le patch
ROI QSV prend 0067 à l'entrée dans `patches/` de main, celui-ci → 0068.

## 0068 — `shared-memory-queue` POSIX (itération 7, B3)

`0068-linux-shared-memory-queue-posix.patch` : le fichier du fork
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
Windows elle vient toujours de la série `patches/`. 551 insertions,
2 fichiers, généré par `git diff` sur la copie de build (série
complète + 0066 + 0067), `git apply --check -R` OK, appliqué après
0067 par `scripts/build-linux-fork.sh` (compteur 31). Preuves :
compilation `-Wall -Wextra -Werror` propre, CTest
`return-queue-runtime` PASS, writer/reader inter-processus PASS,
`/dev/shm` propre après close (voir `docs/linux-port/ETAPE7-8.md`).
Numéro : si le ROI QSV prend 0067 à l'entrée dans `patches/` de
main, 0067 présentation → 0068 et celui-ci → 0069.
