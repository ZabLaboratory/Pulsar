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
0057, 0058, 0059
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
- Le patch IDR 0066 : itération 4 (rebase 1 hunk, étape 0 §5.4).
