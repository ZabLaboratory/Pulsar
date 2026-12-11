# Étape 4 — Encodeurs Linux (D1/D2/D5, ROI)

**Date :** 2026-12-11 · **Branche :** `Anaïs-Recherche-pulsar-linux-socle`
**Rapport complet :** `ETAPE4-ENCODEURS-2026-12-11.md` (dossier de
l'objectif, hors repo). Main non touchée, aucun merge, zéro run CI.

## Verdict

La whitelist encodeurs connaît maintenant Linux (VAAPI, NVENC
soft/cuda, QSV soft), le patch IDR est rebasé/renommé 0066/appliqué/
compilé, `obs-qsv11` compile et se charge, et la ROI est prouvée
appelable sur x264 Linux. Le manifest reste honnêtement
`encoders=['x264'] active=x264` dans la VM : VAAPI/NVENC/QSV sont
compilés mais leur enregistrement est gardé par le matériel
(`/dev/dri` absent, `libnvidia-encode.so.1` absent, aucun adaptateur
Intel) — ils apparaîtront sur une machine Linux avec GPU, sans
changement de code.

## D1 — Manifest encodeurs Linux

- `pulsar-multi-stream` : `ffmpeg_vaapi`/`ffmpeg_vaapi_tex` → famille
  `vaapi` (hors Windows ; AV1/HEVC VAAPI écartés, scope H.264),
  `obs_nvenc_h264_{soft,cuda}` → `nvenc`, `obs_qsv11_soft{,_v2}` →
  `qsv`. Table des familles 4 → 5 entrées. AMF reste Windows (D3).
- `pulsar-frontend-stub` : mêmes ids en résolution (ajoutés après
  l'ordre historique, résolution Windows inchangée), famille `vaapi`
  sélectionnable via `PULSAR_VIDEO_ENCODER=vaapi` hors Windows,
  `auto` essaie VAAPI avant x264 sur Linux, pas d'écriture des knobs
  preset/profile string pour VAAPI (pas de propriété preset, profile
  int côté obs-ffmpeg).
- Mesuré avant/après au boot loopback : `encoders=['x264']
  active=x264` → idem, et c'est le résultat correct ici : log
  `FFmpeg VAAPI H264 encoding not supported`,
  `os_dlopen(libnvidia-encode.so.1): cannot open shared object file`,
  `obs-qsv11.so` chargé sans rien enregistrer.
  `PULSAR_VIDEO_ENCODER=vaapi` : repli propre
  `encoder 'vaapi' unavailable on this machine, falling back to x264`.
- Probe plugins : nouveau check whitelist D1 (familles ⊆
  {x264,nvenc,qsv,vaapi}, active ∈ encoders).

## D5 — Patch IDR 0066

`patches-linux/0066-feat-libobs-encoder-request-keyframe.patch` :
rebase de la v2 (ex-0065) sur la série Linux complète. 1 hunk en
conflit (`libobs/obs-encoder.h`) : `request_keyframe` appendu après
`get_pending_packet` (0051 ; 0052 non appliqué dans la série Linux)
au lieu d'après `get_priming_samples`. Garde ajoutée après segfault
mesuré par la probe ROI : dispatch propre sur encodeur non initialisé
(`context.data` NULL), callbacks x264/NVENC gardés. 102 insertions,
6 fichiers. `git apply --check` OK aller (scratch) et retour (copie
de build) ; libobs + obs-x264 + obs-nvenc compilent
(`NV_ENC_PIC_FLAG_FORCEIDR` résout dans
`/usr/include/ffnvcodec/nvEncodeAPI.h`), symbole
`obs_encoder_request_keyframe` exporté par libobs.
`scripts/build-linux-fork.sh` applique 0066 après 0059 et build
`obs-qsv11`.

**Collision de numéro** : le patch ROI QSV revendique aussi 0066 —
un des deux passera en 0067 à l'entrée dans `patches/` de main.
Preuve 100 Takes : PC ou machine Linux avec GPU, non simulée.

## D2 — QSV via libva

`obs-qsv11` compile dans la copie de build (libva + libvpl présents,
`common_utils_linux.cpp`) : 3,8 s, warnings deprecated libvpl
seulement, `obs-qsv11.so` 368 Ko, `ldd` OK (libvpl/libva/libva-drm).
Chargé au boot, n'enregistre rien (aucun adaptateur Intel).
Patch ROI QSV (branche `Anaïs-Recherche-pulsar-roi-qsv`, tête
`ece1fc2f`, cap ROI sur les infos v1) : `git apply --check` OK sur la
copie de build Linux, appliqué et recompilé OK. Les infos v2/AV1/HEVC
déclarent déjà le cap au pin. Preuve d'encode : machine Intel iGPU.

## ROI

Nouvelle probe `tests/encoder-roi-probe` (CTest, xvfb-run) contre le
vrai libobs + module obs-x264 : cap ROI déclaré (`caps=0x14`),
`add_roi`/`has_roi`/`enum_roi`/`clear_roi`/increment OK, ROI
invalides refusées, `request_keyframe` sur encodeur froid refusé
proprement (régression du segfault). CTest Linux : **10/10**.
Effet qualité ROI / atterrissage IDR : machine avec GPU/encode réel.

## Blocages restants exacts

- Encode réel VAAPI/NVENC/QSV, preuve 100 Takes, effet ROI :
  machine Linux avec GPU (NVIDIA pour NVENC, Intel iGPU pour QSV).
- Collision numéro 0066 IDR vs ROI QSV : à trancher avant main.
- Inchangés : F1 présentation EGL, F2 browser/CEF, B3/B4 caméra
  virtuelle, G1 packaging, NVML Linux, CI Linux (H3).
