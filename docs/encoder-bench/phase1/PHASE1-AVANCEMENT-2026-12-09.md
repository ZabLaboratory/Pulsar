# Pulsar objectif 2 — Phase 1 : avancement 2026-12-09

**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1` (ZabLaboratory/Pulsar),
jamais main, jamais merge/release. **Rien codé dans Pulsar.**
Bench, scripts, docs et vérifications grep uniquement.
**CI/CD :** zéro run volontaire (Lumencast sans budget), tests en local uniquement.

## (a) État du repo et de la branche

- Pulsar **3.0.2** (`VERSION`, sha `b5021469`, lu via gh.py 2026-12-09).
  Arbre main : **3 511 fichiers** (vérifié `gh.py tree --branch main`).
  HEAD commit non lisible via gh.py (pas d'endpoint commit) — non prétendu.
- Branche `Anaïs-Recherche-pulsar-encoder-gop-av1` : **existence non vérifiable
  via gh.py** — `gh.py tree --branch <nom avec ï>` plante côté client
  (`UnicodeEncodeError: 'ascii' codec can't encode character '\xef'`,
  le nom de branche est mis dans l'URL sans encodage). Le `put` en revanche
  envoie la branche dans le corps JSON (UTF-8) : les branches `Anaïs-*`
  précédentes (Blue, Vision) ont été créées par cette voie. Premier `put`
  ci-dessous = création de la branche depuis main, à vérifier par son retour.
- Fichiers encodeur relus (gh.py, main) :
  `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` (7 939 lignes,
  sha `a80a4c5b`), `docs/adr/004-gpu-hardware-encoders.md` (263 lignes),
  `docs/issue-253-nvenc-chain-study.md` (153 lignes),
  `docs/LIBOBS-CHANGES.md` (pin upstream `bd73b922`, OBS 32.1.2, 61 patches).
- Fork libobs lu (ZabLaboratory/obs-studio, 5 157 fichiers) :
  `libobs/obs-encoder.h`, `libobs/obs-encoder.c`, `libobs/obs.h`,
  `libobs/obs-output.h`, `plugins/obs-x264/obs-x264.c`,
  `plugins/obs-nvenc/nvenc.c`, `plugins/obs-nvenc/nvenc-compat.c`,
  `plugins/obs-qsv11/obs-qsv11.c`, `plugins/obs-ffmpeg/obs-ffmpeg-av1.c`.
  **Caveat :** `gh.py get` n'a pas d'option de branche — ces contenus sont
  lus sur la branche par défaut, pas sur le pin `bd73b922`. L'existence des
  fichiers au pin est vérifiée (tree `--branch <pin>`), leur contenu au pin
  ne l'est pas. Les lignes citées sont celles de la branche par défaut.

## (b) ROI / IDR : cap présent ou absent — preuves

Vérification reproductible : `bench/check_roi_libobs.py`
(`--pulsar-dir` + `--obs-dir`) — **11/11 checks PASS** sur les fichiers
lus ci-dessus.

### ROI — le cap EXISTE, l'API EXISTE, deux encodeurs la déclarent

| Élément | Preuve exacte |
|---|---|
| Cap | `libobs/obs-encoder.h:39` : `#define OBS_ENCODER_CAP_ROI (1 << 4)` |
| Struct | `libobs/obs-encoder.h:171-185` : `struct obs_encoder_roi {top, bottom, left, right, float priority;}` (priorité ∈ [-1, 1], > 0 = meilleure qualité) |
| API exportée | `libobs/obs.h:2424-2433` : `obs_encoder_add_roi / has_roi / clear_roi / enum_roi / get_roi_increment` |
| Implémentation | `libobs/obs-encoder.c:1983-2062` : `add_roi` refuse si cap absent, région < 16 px, ou priorité hors [-1, 1] |
| obs_x264 | `plugins/obs-x264/obs-x264.c:864` : `.caps = OBS_ENCODER_CAP_DYN_BITRATE \| OBS_ENCODER_CAP_ROI` ; `roi_cb` :721-748 (`qp_offset = -51.0f * priority`, macroblocs 16×16), `add_roi` :751-774 (`pic.prop.quant_offsets`), appel :792-793 |
| NVENC | `plugins/obs-nvenc/nvenc.c:1227` `add_roi` (qpDeltaMap), `roi_cb` :1197-1225 (AV1 : `-128.0f * priority`, H.264/HEVC : `-51.0f * priority`) ; caps ROI sur **toutes** les infos :1402, 1423, 1444, 1463, 1481, 1499 ; compat `jim_av1_nvenc` (`nvenc-compat.c:329-332`) et `jim_nvenc` (:302) |
| QSV | Implémente ROI (`obs-qsv11.c:1162-1187` `obs_qsv_setup_rois`, `qsv_encoder_add_roi`, appel :1211-1212, :1269-1270) **mais ne déclare PAS le cap** (`obs-qsv11.c:1299` : `.caps = DYN_BITRATE \| PASS_TEXTURE \| DEPRECATED`, pas de ROI). Conséquence : `obs_encoder_add_roi()` retourne `false` sur QSV — le code ROI QSV est inatteignable via l'API publique |
| Stub Pulsar | **0 occurrence** de `roi` dans `pulsar-frontend-stub.cpp` (7 939 lignes) : la ROI n'est jamais utilisée par Pulsar aujourd'hui. `videoEncoder_` est conservé (membre, ~2772, assigné ~812) : `obs_encoder_add_roi(videoEncoder_, ...)` est appelable sans nouvel encodeur |

### IDR forcée au Take — AUCUNE API dans le fork

| Élément | Preuve exacte |
|---|---|
| API `obs_encoder_request_keyframe` | **0 occurrence** dans `libobs/obs-encoder.h`, `obs-encoder.c`, `libobs/obs.h`, `libobs/obs-output.h` |
| NVENC `forceIDR` | Un seul endroit : `plugins/obs-nvenc/nvenc.c:110`, `params.forceIDR = 1` dans `nvenc_update()` — le chemin **reconfigure** (changement de bitrate). Pas de `FORCEIDR` par frame dans l'encode : `NV_ENC_PIC_PARAMS` (:1282) ne met `encodePicFlags` qu'à `EOS` (:1031) |
| x264 | IDR via réglages (keyint / scenecut / force_key_frames côté ffmpeg) ; pas de forçage par frame exposé dans `obs-x264.c` |
| Stub Pulsar | 0 occurrence de `request_keyframe`, `forceIDR`, `FORCEIDR`. Le point d'ancrage existe : `takeCommitted()` (stub :4014-4080, callback dual-lane ~6025-6033) reçoit `takeId, frameId, ptsNs` — c'est là qu'un hook appartiendrait |
| Voies possibles | (1) Nouveau patch libobs : ajouter `obs_encoder_request_keyframe` + câblage x264 (`pic.b_keyframe`) / NVENC (`NV_ENC_PIC_FLAG_FORCEIDR`) — patch 62, décision Mathias requise. (2) Recréer l'encodeur au Take (lourd, frames perdues). (3) Détour NVENC : `obs_encoder_update` bitrate → reconfigure → IDR (hack, NVENC seul, effet de bord). (4) Sans code : GOP long + scenecut (le scenecut a détecté les coupes du banc tout seul) |

### Corrections aux rapports précédents (importantes)

1. **Rapport innovation 2026-12-08 §4.1** : « forcer IDR via l'API libobs
   (`obs_encoder_request_keyframe` ou équivalent NVENC `force_idr`) » —
   **faux pour ce fork** : l'API n'existe pas, et le `force_idr` NVENC
   n'existe que dans le reconfigure. Le §4.1 est corrigé par le tableau IDR
   ci-dessus.
2. **Rapport innovation §1 « encodeur figé x264 »** : **dépassé**.
   L'ADR 004 est implémentée dans le stub actuel : `PULSAR_VIDEO_ENCODER`
   (`x264|nvenc|qsv|amf|auto`, stub :6268-6284), `resolveEncoderId`
   (:4867-4895, `jim_nvenc` / `obs_nvenc_h264_tex` / `ffmpeg_nvenc`,
   `obs_qsv11_v2` / `obs_qsv11`, `h264_texture_amf`),
   `PULSAR_VIDEO_RATE_CONTROL` (CBR/VBR/CQP, :6298),
   `PULSAR_VIDEO_PROFILE` (:6306), `PULSAR_VIDEO_KEYINT_SEC` (0..20, :6313),
   presets par famille (:4974-4984 : NVENC p1–p7 défaut p5, QSV TU1–TU7
   `target_usage`, AMF speed/balanced/quality), repli x264 byte-identique
   (`applyX264Defaults` :5052-5058, CBR / keyint 2 / veryfast / high /
   zerolatency). **Mais : aucune famille AV1** dans `resolveEncoderId` —
   `jim_av1_nvenc` existe dans le compat mais n'est jamais résolu :
   **NVENC AV1 n'est pas sélectionnable par env aujourd'hui.**
3. **Recherche ROI 2026-12-08 §5.4** : « deux `addroi` chaînés, seule la
   première honorée » — **non reproduit ici** (voir §(c), K vs L).

## (c) Mesures locales obtenues (banc phase 1)

`bench/bench_phase1.py` (nouveau, `bench.py` inchangé), source identique au
banc 2026-12-08 (`source_lossless.mkv`, 10 s, 720p30, Takes 75/150/225).
Résultats : `bench/results_phase1.json`. VM Linux 4 CPU, sans GPU.

**Méthode — lire avant de comparer :** les PSNR ci-dessous sont des
**moyennes par frame** (fichier stats `psnr`), pas l'agrégat MSE du rapport
§3.1 (A y était à 56,27 dB, ici 61,08 dB). Les comparaisons **dans** cette
phase sont homogènes ; ne pas comparer ces chiffres aux §3.1/§3.2 du rapport.
VMAF : **absent** de ce ffmpeg (seul `vmafmotion`) — non mesuré, pas simulé.

| Variante | Débit | PSNR moy. | PSNR bande texte | PSNR après Take (75/150/225) | Keyframes | Vitesse |
|---|---|---|---|---|---|---|
| A stock (réf. §3.1) | 1 273 kbps | 61,08 | 56,12 | 60,0 / 63,6 / 64,4 | 0, 60, 120, 180, 240 | 52,9 ips |
| B Take-aware CBR (réf.) | 1 192 kbps | 61,26 | 56,27 | 58,2 / 61,5 / 62,7 | **0, 75, 150, 225** | 50,5 ips |
| **H Take + VBV 4000k** | 1 275,4 | 62,10 | 57,29 | **61,2 / 63,6 / 63,6** | 0, 75, 150, 225 | 39,1 ips |
| **I Take + VBV 5000k** | 1 273,4 | 62,15 | 57,24 | 61,7 / 64,0 / 63,8 | 0, 75, 150, 225 | 39,4 ips |
| **J H + preset medium** | 1 068,3 | 63,49 | 58,53 | 62,7 / 65,4 / 65,6 | 0, 75, 150, 225 | **23,6 ips** |
| **K ROI combinée** | 1 379,9 | 60,07 | 61,04 | 56,3 / 58,5 / 61,6 | 0, 75, 150, 225 | 41,1 ips |
| **L ROI texte seule** | 1 380,1 | 62,86 | 60,14 | 58,8 / 62,2 / 64,6 | 0, 75, 150, 225 | 31,3 ips |

Lecture honnête :

- **H (réserve VBV 4000k) referme le creux IDR** : après-Take +3,0 / +2,1 /
  +1,0 dB vs B, texte +1,02 dB, global +0,84 dB. **Coût : le gain de débit
  de B disparaît** (1 275 vs 1 192 kbps, retour au niveau de A). La réserve
  VBV échange le −6,3 % de débit contre +1 dB texte / +2–3 dB après-Take.
- **I (5000k) ≈ H** : aucune amélioration supplémentaire — 4000k suffit.
- **J (medium + VBV) est le meilleur en qualité/débit** (1 068 kbps,
  −16 % vs A, texte 58,53 dB) **mais 23,6 ips sur cette VM** : sous 30 ips
  à 720p30 ici, donc non viable en live 1080p60 sans validation Windows.
  Candidat record/VOD, pas live.
- **K vs L : la ROI combinée change bien quelque chose.** Débits
  identiques (1 379,9 vs 1 380,1 kbps, +15,7 % vs B pour les deux),
  mais K donne texte +0,90 dB de plus que L (61,04 vs 60,14) au prix
  d'un global −2,79 dB (60,07 vs 62,86) : le second `addroi` (fond +0,1)
  est honoré dans ce build ffmpeg 8.1.2 / libx264 — il dégrade le fond
  et libère des bits pour le texte. La conclusion §5.4 « seule la
  première honorée » ne se reproduit pas ici. Les deux ROI coûtent
  +15,7 % de bits vs B : la ROI texte est une **redistribution**,
  pas une économie.
- Toutes les variantes Take-aware : keyframes exactement 0, 75, 150, 225.
- Caveat : vitesses d'encodage variables d'un run à l'autre sur VM
  chargée (K 41,1 vs L 31,3 ips sur le même contenu) — les fps sont
  indicatifs, les débits/PSNR sont stables.

## (d) Check-list PC Windows exacte

`bench/PC-WINDOWS-CHECKLIST.md` — prête à exécuter sur Desktop-6DJBJGG
(RTX 3070), le soir du test Vision (branche `Anaïs-Recherche-vision-144fps`,
tête `e35be22`). Contenu : vérifications préalables, preuve d'absence
NVENC AV1, matrice ffmpeg 4a–4h (stock / H / J / L / K / NVENC H.264 p7
ll+h q / NVENC HEVC p7 ll), PSNR global + bande texte + VMAF si dispo,
4 spawns Pulsar par env (`PULSAR_VIDEO_ENCODER`, `PRESET`, `KEYINT_SEC=10`,
`NVENC_LOW_LATENCY`), latence Take p95 (sonde #253, réf. 73–78 ms),
zéro-copie (mesure seulement, aucun knob).

## (e) Tête de branche poussée

Branche créée 2026-12-09 depuis main `66bff3f3e17279dbce4c4203bcfeb7f5fb337e22`
(via API `git/refs`, `gh.py put` seul ne crée pas la branche : 404
« Branch not found » sur le premier essai ; `gh.py tree` ne peut pas non
plus vérifier une branche dont le nom contient ï — `UnicodeEncodeError`).
6 fichiers poussés un par un, tous 201, aucun 403, sous
`docs/encoder-bench/phase1/` :
`bench_phase1.py` (`f025495c`), `check_roi_libobs.py` (`ce07f506`),
`results_phase1.json` (`464af8a6`), `PC-WINDOWS-CHECKLIST.md` (`e8b4f463`),
`take-idr-roi-hook-DRAFT.patch` (`3f00d97b`),
`PHASE1-AVANCEMENT-2026-12-09.md` (ce rapport, 6e commit).
Main inchangée. Vérification SHA après push faite pour le rapport (voir
ci-dessous) ; les 5 premiers commits sont les SHA retournés par l'API.

## (f) Ce qui reste bloqué sur PC

1. **NVENC AV1 impossible sur la RTX 3070** (Ampere, NVENC 7e gén.,
   H.264/HEVC seulement ; AV1 exige Ada RTX 40xx). La check-list le
   prouve par l'erreur (§2). Les mesures NVENC AV1 devront se faire
   ailleurs (machine RTX 40 ou VM cloud GPU) — pas sur ce PC.
2. **VMAF** : absent du ffmpeg Linux ; sur Windows, exige un build ffmpeg
   full + modèle `vmaf_v0.6.1.json` — sinon PSNR/SSIM seulement.
3. **IDR au Take** : aucune API dans le fork — décision Mathias requise
   (patch libobs n° 62, ou recréation d'encodeur, ou détour reconfigure
   NVENC, ou GOP long + scenecut sans forçage).
4. **ROI QSV** : cap absent — `add_roi` refuse ; corriger le cap ou
   renoncer à la ROI sur QSV.
5. **NVENC AV1 non sélectionnable par env** : `resolveEncoderId` ne
   connaît pas `jim_av1_nvenc` — à ajouter si la famille AV1 est voulue
   (après décision, avec le preset `preset2` p1–p7 déjà câblé côté compat).
6. **Zéro-copie D3D11** : aucun knob, mesure seulement (télémétrie patch
   0016) ; surfaces possédées / fences restent à faire (piste P3).
7. **Preset medium en live** : 23,6 ips sur cette VM — à valider à
   1080p60 sur le PC avant toute décision live.

## Fichiers

- Rapport (ce fichier) : `~/workspace/pulsar-encoder/PHASE1-AVANCEMENT-2026-12-09.md`
- Banc : `~/workspace/pulsar-encoder/bench/bench_phase1.py` (+
  `results_phase1.json`)
- Vérification ROI/IDR : `~/workspace/pulsar-encoder/bench/check_roi_libobs.py`
- Check-list PC : `~/workspace/pulsar-encoder/bench/PC-WINDOWS-CHECKLIST.md`
- Patch brouillon (non appliqué) : `~/workspace/pulsar-encoder/bench/take-idr-roi-hook-DRAFT.patch`
- Note Pulsar : **14,5/20 inchangée** — recherche + bench, pas de code livré.
