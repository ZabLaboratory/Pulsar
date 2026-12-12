# Étapes 6-7 — Remplacement nv-filters (B5) + caméra virtuelle / retour (B4)

**Date :** 2026-12-11 · **Branche :** `Anaïs-Recherche-pulsar-linux-filters-vcam`
(base `83c28c4`, tête socle v1) · **Mergé depuis dans main
(`ef2f3a08`) : fallback caméra virtuelle v4l2loopback fait (start réel
exige le module noyau, absent en VM).** Zéro run CI volontaire,
Windows intact (plugin Linux-only, CMake retourne sur WIN32).

## Verdict

Les deux familles abandonnées en v1 ont leurs équivalents Linux
câblés et prouvés en VM, sauf ce qui exige du matériel : le module
noyau `v4l2loopback` (absent de la VM, vérifié) et le rendu GPU.
Carte complète fonction → équivalent → écart :
`plugins/pulsar-linux-compat/README.md`.

## Chantier 6 — nv-filters

- **Audio** : RNNoise. Stock `noise_suppress_filter` (obs-filters,
  build interne) câblé au build fork, + `pulsar_linux_denoise_filter`
  (même moteur, sources vendored du fork) dans le nouveau plugin
  `pulsar-linux-compat`. Mesure : signal type voix (harmoniques
  120 Hz modulées) + bruit blanc ~0 dB SNR → erreur vs signal propre
  **ratio 0,078 (−11,1 dB)**, délai 528 échantillons. Honnêteté :
  RNNoise seul sur bruit blanc stationnaire fort ne donne que
  −1,5 dB et supprime un sinus pur (non-voix) — c'est un modèle
  voix, pas un denoise générique. FFmpeg `afftdn` testé puis écarté
  (0,0 dB mesuré aux réglages par défaut sur bruit blanc).
- **Vidéo blur** : `pulsar_linux_background_blur_filter` (FFmpeg
  gblur CPU async BGRA). Variance damier 16256 → 4,2 (ratio 0,0003).
  Écart : flou plein cadre, pas de segmentation IA.
- **Greenscreen** : stock `chroma_key_filter` (GPU) + repli CPU
  `pulsar_linux_greenscreen_filter` (FFmpeg chromakey) : alpha
  vert 0, sujet rouge 255. Écart : exige un vrai fond vert, pas de
  segmentation sans fond.
- **Sans équivalent** : autoframe, eye-contact (AR SDK), video
  denoise non câblé (hqdn3d/nlmeans dispo dans libavfilter).

## Chantier 7 — caméra virtuelle + retour

- **Découverte** : le stock `linux-v4l2` enregistre déjà
  `virtualcam_output` (même id que win-dshow, celui que le stub
  crée) — mais **seulement si `loopback_module_available()`**
  (module chargé ou `modinfo` OK). Dans la VM : `modinfo
  v4l2loopback` rc=256, aucun `/dev/video*`, log exact
  « v4l2loopback not installed, virtual camera not registered ».
- **Fallback Pulsar** : `pulsar-linux-compat` enregistre
  `virtualcam_output` en `obs_module_post_load` uniquement si
  personne ne l'a fait (sur machine provisionnée, le stock gagne).
  Start : scan `/dev/video*` pour `V4L2_CAP_VIDEO_OUTPUT` (ou
  setting `device_path`), négociation YUYV, écriture frames brutes ;
  sans module, échec propre avec la commande `modprobe` exacte
  dans le log. Packing BGRA→YUY2 prouvé (rouge 82/90/82/240,
  blanc 235/128/128, BT.601 limité).
- **Retour Program/Preview** : `program_return_output` +
  `preview_return_output` publient du NV12 + metadata (`write_ex`,
  frame_id/timestamps) sur les files B3 POSIX
  `OBSPulsarProgramReturnVideo` / `OBSPulsarPreviewReturnVideo`
  (mêmes noms/format que Windows). Preuve inter-processus : lecteur
  forké ouvre la file par nom, vérifie frame_id=1, Y0=0xa5, UV0=0x5a.

## Preuves VM

- Nouveau CTest `linux-compat-probe` : **PASS** (signal audio/vidéo,
  YUY2, retour inter-processus, enregistrement réel obs-filters +
  linux-v4l2 + pulsar-linux-compat dans libobs, état v4l2 rapporté).
- Probes websocket : **pass=3 fail=0**, les 5 nouveaux filter kinds
  visibles en live dans `GetSourceFilterKindList`.
- CTest complet : 12/13, seul `program-present-linux-probe` échoue
  sur cadence llvmpipe (15,7 fps < plancher 30) sous charge des
  builds parallèles de la VM — flake de charge déjà documenté en v1,
  sans rapport avec ces chantiers (aucun code présentation touché).

## Exige une machine Linux réelle (non simulé)

1. `modprobe v4l2loopback exclusive_caps=1 card_label='OBS Virtual Camera'`
   puis start `virtualcam_output` et consommation par une appli V4L2.
2. Rendu GPU du `chroma_key_filter` stock et qualité RNNoise sur
   voix réelle/micro réel.
3. Lecteur cockpit du retour Program/Preview sur la file POSIX.

## Tester

```bash
scripts/build-linux-fork.sh --skip-apt   # + obs-filters, linux-v4l2
scripts/build-linux-pulsar.sh            # + pulsar-linux-compat
ctest --test-dir ../pulsar-build -R linux-compat-probe --output-on-failure
scripts/run-probes.sh                    # pass=3 fail=0 attendu
```
