# Phase 9, chantier 4/— — Coude libaom lag-in-frames 15 / 20

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — libaom 0,8–0,9 fps, hors live,
rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase9/` — `bench_phase9_lag15_20.py`,
`results_phase9_lag15_20.json`, `run_phase9_lag15_20.log`, `push_phase9_ch4.py`,
`out/P9_F15_aom_av1_sc_crf32_lag15.mkv` (660 327 o),
`out/P9_F20_aom_av1_sc_crf32_lag20.mkv` (733 484 o),
`out/vmaf_P9_*.json`, ce rapport `ch4-libaom-lag-coude-15-20.md`. Encodes **non
poussés** (reproductibles via le script). Logs PSNR/SSIM :
`bench/out/psnr_phase1_P9_F{15,20}_*_{full,text}.log` (900 lignes chacun,
vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`, dossier
`docs/encoder-bench/phase9/`.

## 0. Question — où est le coude entre lag 10 et lag 25 ?

Rappel (Phase 8, ch. 3) : sur le corpus 30 s v2, libaom screen-content
CRF 32, lag 25 = 199,0 kbps, texte 53,23 dB (voie VOD recommandée) ; lag 10
= 175,4 kbps mais texte 45,97 dB, chute systématique en régime établi
(segments 46,20 / 45,91 / 45,80 dB). Le coude était localisé entre 10 et 25,
non affiné. Ce chantier mesure les deux points intermédiaires lag 15 et
lag 20, toutes autres options EXACTES de F.

**Réponse courte : le coude est entre 15 et 20, et il est franc — lag 15
reste dans le régime effondré (texte 46,45 dB, +0,48 seulement vs lag 10),
lag 20 récupère le texte intégralement (53,50 dB, +7,05 vs lag 15, +0,27 vs
lag 25) à 195,6 kbps. Lag 20 est statistiquement identique à lag 25 ; la
recommandation Phase 8 (lag 25, lag 10 seulement si le débit prime) est
CONFIRMÉE et affinée : lag 20 est une alternative équivalente, lag 15 est
disqualifié comme lag 10.**

## 1. Banc — 2 variantes, options exactes de F Phase 7

Encodage : ffmpeg système **8.1.2**. Seule variable changée :
`-lag-in-frames`. Corpus : `phase5/corpus_lossless.mkv` (402 Mo, sha256
`c6d51001…af7df` vérifié avant le run), 1280×720 @30, 900 frames,
Takes 300/600, overlay Vision réel. Mêmes métriques que Phase 8
(débit, PSNR global + bande texte `crop=750:125:60:255`, SSIM, vitesse,
keyframes, PSNR/VMAF des 10 frames après chaque Take), VMAF
vmaf_v0.6.1 sur ffmpeg statique 7.0.2 (`model=path=`), + PSNR texte par
segment S0/S1/S2 (frames 0–299 / 300–599 / 600–899 ; n 1-based 1–300 /
301–600 / 601–900 dans le log PSNR) pour vérifier le régime établi.

| Variante | Commande (delta vs F) |
|---|---|
| F15 libaom sc CRF 32 lag 15 | `libaom-av1 -cpu-used 5 -crf 32 -b:v 0 -g 300 -lag-in-frames 15 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |
| F20 libaom sc CRF 32 lag 20 | idem, `-lag-in-frames 20` |
| F lag 0 / F10 / F25 (réfs Phase 7/8) | idem, `-lag-in-frames 0 / 10 / 25` |

Références sur le même corpus (non ré-encodées) : A x264 stock
(2 537,2 kbps, 36,89 dB, VMAF 96,85), B Take-aware (2 515,8 kbps,
36,70 dB, VMAF 96,55), K ROI combinée (2 513,3 kbps, 37,28 dB, texte
43,51 dB, VMAF 97,43), E SVT-AV1 p8 CRF 32 (430,0 kbps, 38,94 dB,
texte 51,80 dB, VMAF 99,68), F lag 0 (4 145,5 kbps, 39,74 dB, texte
52,40 dB, VMAF 99,92), F10 lag 10 (175,4 kbps, 38,70 dB, texte 45,97 dB,
VMAF 99,07), F25 lag 25 (199,0 kbps, 38,96 dB, texte 53,23 dB,
VMAF 99,58).

## 2. Résultats — tableau complet lag 0 / 10 / 15 / 20 / 25

Débits en kbps, PSNR en dB, VMAF modèle vmaf_v0.6.1 (comparatif 720p,
saturé près de 100 pour AV1 — cf. Phase 7 §3.6). « Après Take » =
moyenne des 10 frames suivant la coupe.

| Variante | Débit | PSNR | SSIM | PSNR texte | Texte S0 / S1 / S2 | Texte min frame | PSNR après Take 300/600 | Texte après Take | VMAF moy. | VMAF min / p1 | VMAF après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F libaom sc CRF 32 lag 0 | 4 145,5 | 39,74 | 0,93849 | 52,40 | — | — | 40,13 / 40,27 | 54,52 / 54,69 | 99,92 | 97,16 / 99,39 | 99,95 / 100,0 | 0,6 fps | 0, 300, 600 |
| F10 libaom sc CRF 32 lag 10 | 175,4 | 38,70 | 0,92555 | 45,97 | 46,20 / 45,91 / 45,80 | 42,66 | 38,82 / 39,03 | 57,70 / 58,58 | 99,07 | 96,67 / 97,95 | 99,44 / 99,74 | 1,2 fps | 0, 300, 600 |
| **F15 libaom sc CRF 32 lag 15** | **176,1** | **38,73** | **0,92570** | **46,45** | **46,69 / 46,39 / 46,28** | **42,79** | **38,82 / 39,04** | **57,83 / 58,81** | **99,10** | **96,59 / 98,09** | **99,47 / 99,84** | **0,9 fps** | **0, 300, 600** |
| **F20 libaom sc CRF 32 lag 20** | **195,6** | **38,95** | **0,92689** | **53,50** | **53,41 / 53,52 / 53,57** | **47,52** | **38,84 / 39,04** | **58,00 / 59,48** | **99,59** | **96,59 / 98,73** | **99,52 / 99,81** | **0,8 fps** | **0, 300, 600** |
| F25 libaom sc CRF 32 lag 25 | 199,0 | 38,96 | 0,92691 | 53,23 | 53,36 / 53,12 / 53,19 | — | 38,84 / 39,04 | 57,84 / 59,20 | 99,58 | 96,60 / 98,79 | 99,50 / 99,80 | 1,1 fps | 0, 300, 600 |
| E SVT-AV1 p8 CRF 32 (réf.) | 430,0 | 38,94 | 0,92706 | 51,80 | — | — | 38,77 / 38,99 | 53,87 / 52,33 | 99,68 | 96,47 / 99,04 | 99,40 / 99,80 | 8,5 fps | 0, 300, 600 |

Deltas (calculés sur les valeurs brutes) :

| Comparaison | Débit | PSNR | SSIM | Texte | Après Take | VMAF |
|---|---|---|---|---|---|---|
| F15 vs F10 (lag 10) | +0,4 % | +0,03 | +0,0002 | **+0,48** | 0,00 / +0,01 | +0,03 |
| **F20 vs F15** | **+11,1 %** | **+0,22** | **+0,0012** | **+7,05** | +0,02 / 0,00 | **+0,49** |
| F20 vs F25 (lag 25) | −1,7 % | −0,01 | −0,0000 | **+0,27** | 0,00 / 0,00 | +0,01 |
| F15 vs F25 | −11,5 % | −0,23 | −0,0012 | **−6,78** | −0,02 / 0,00 | −0,48 |
| F20 vs E (SVT) | **−54,5 %** | +0,01 | −0,0002 | **+1,70** | +0,07 / +0,05 | −0,09 |
| F15 vs E (SVT) | −59,0 % | −0,21 | −0,0014 | −5,35 | +0,05 / +0,05 | −0,58 |
| F20 vs F (lag 0) | **−95,3 % (÷21,2)** | −0,79 | −0,0116 | +1,10 | −1,29 / −1,23 | −0,33 |
| F20 vs A (x264) | −92,3 % | +2,06 | +0,0035 | **+17,97** | +1,70 / +1,97 | +2,74 |
| F20 vs K (meilleure x264) | −92,2 % | +1,67 | +0,0027 | **+9,99** | +1,23 / +1,41 | +2,16 |

Durées d'encodage (VM 4 CPU) : F15 993 s (16,5 min, 0,9 fps) ;
F20 1 128 s (18,8 min, 0,8 fps). VMAF : 89 s par variante, ffmpeg
statique 7.0.2. Durée totale du chantier : ~41 min d'encodes + mesures.

## 3. Lecture — ce qui est tranché

1. **Le coude est entre 15 et 20, et il est franc.** La courbe du PSNR
   texte en fonction du lag n'est pas progressive : 45,97 (lag 10) →
   46,45 (lag 15, +0,48) → **53,50 (lag 20, +7,05)** → 53,23 (lag 25,
   −0,27). Entre 10 et 15, rien ne bouge ; entre 15 et 20, le texte
   récupère d'un coup l'intégralité de son niveau ; entre 20 et 25,
   plus rien ne bouge. Le seuil de bascule est donc dans ]15, 20] —
   un lag de 20 suffit à donner à l'encodeur le lookahead nécessaire
   pour ses références long terme sur ce contenu, 15 ne suffit pas.
2. **Lag 15 = lag 10 : régime effondré, confirmé par segment.** Texte
   S0/S1/S2 46,69 / 46,39 / 46,28 dB — même profil systématique que
   lag 10 (46,20 / 45,91 / 45,80), aucune frame au-dessus de ~47 dB
   en régime établi, pire frame 42,79 dB (lag 10 : 42,66). Le texte
   après Take tient comme pour lag 10 (57,83 / 58,81) : lag 15, comme
   lag 10, sacrifie le texte en régime établi pour économiser des
   bits. Le gain débit vs lag 25 (−11,5 %) coûte −6,78 dB de texte.
   **Lag 15 disqualifié au même titre que lag 10.**
3. **Lag 20 = lag 25 : récupération intégrale, à débit légèrement
   inférieur.** Texte 53,50 dB (+0,27 vs lag 25, meilleur PSNR texte
   de tout le banc), segments 53,41 / 53,52 / 53,57 (stables, comme
   lag 25 : 53,36 / 53,12 / 53,19), pire frame 47,52 dB (+4,7 dB vs
   lag 15). PSNR global 38,95 vs 38,96 (−0,01), SSIM −0,0000, VMAF
   99,59 vs 99,58 (+0,01), VMAF min 96,59 vs 96,60 (−0,01) : toutes
   les métriques sont dans le bruit de mesure. Débit 195,6 vs 199,0
   kbps (−1,7 %). Lag 20 bat SVT-AV1 de −54,5 % de débit avec texte
   +1,70 dB, et la meilleure x264 (K) de −92,2 % avec texte +9,99 dB.
4. **Recommandation Phase 8 CONFIRMÉE et affinée.** Lag 25 reste le
   réglage recommandé : c'est le défaut libaom, il a 5 frames de marge
   au-dessus du seuil mesuré, et rien ne le distingue de lag 20.
   **Lag 20 est désormais une alternative prouvée équivalente**
   (même qualité, −1,7 % de débit) — utilisable si le défaut doit être
   abaissé, sans risque texte. Lag 15 rejoint lag 10 (débit seul) et
   lag 0 (disqualifié) : à ne pas utiliser quand le texte compte.
5. **Keyframes : l'alignement sur les Takes tient à lag 15 comme à
   lag 20.** F15 et F20 sortent `[0, 300, 600]` — comme E, F, B, M,
   F10 et F25. Le lookahead ne retarde ni ne déplace les IDR de
   scenecut, à aucun lag mesuré (0/10/15/20/25).
6. **VMAF toujours saturé, PSNR texte discrimine seul.** 99,10 (F15)
   et 99,59 (F20) touchent le plafond 100 ; l'écart F20–F15 en VMAF
   (+0,49) est compressé alors que le PSNR texte les sépare de
   7,05 dB. Le VMAF min ne sépare pas F15 de F20 (96,59 / 96,59) ;
   seul le PSNR texte par segment tranche — d'où la mesure par
   segment, qui confirme le régime établi des deux côtés du coude.

## 4. Verdict tranché

| Question | Réponse |
|---|---|
| Où est le coude ? | **Entre lag 15 et lag 20** : texte 46,45 → 53,50 dB (+7,05), seuil franc, pas progressif |
| Lag 15 récupère-t-il le texte ? | **NON** : +0,48 dB vs lag 10, segments 46,69/46,39/46,28 — même régime effondré |
| Lag 20 récupère-t-il le texte ? | **OUI, intégralement** : 53,50 dB, +0,27 vs lag 25, segments stables 53,41/53,52/53,57 |
| Recommandation Phase 8 confirmée ? | **OUI, confirmée et affinée** : lag 25 recommandé (défaut, marge au-dessus du seuil) ; **lag 20 alternative équivalente prouvée** (−1,7 % débit) ; lag 15 disqualifié comme lag 10 ; lag 0 disqualifié |
| Live du 15 janvier ? | **Rien ne change** : x264 CBR + ROI texte reste la voie directe ; AV1 logiciel 0,8–0,9 fps, VOD seulement |

**Décisions pour Mathias :**
1. **libaom screen-content `lag-in-frames 25`, CRF 32, cpu-used 5,
   intraBC + palette reste la voie VOD/archivage** : 199 kbps à 720p30
   avec 38,96 dB / texte 53,23 dB / VMAF 99,58 — inchangé.
2. **Lag 20 autorisé comme équivalent** : 195,6 kbps, 38,95 dB /
   texte 53,50 dB / VMAF 99,59 — mêmes chiffres que lag 25 à 1,7 %
   de bits en moins. Pas de raison de préférer l'un à l'autre hors
   marge de sécurité (lag 25 = défaut libaom).
3. **Ne jamais descendre à lag 15 ou moins** sur du contenu avec
   texte statique : le texte en régime établi s'effondre de ~7 dB
   sous le seuil 20. Le plancher sûr est lag 20, le défaut lag 25.

## 5. Incidents et limites

- **Charge parallèle** : deux autres chantiers Phase 9 tournaient en
  parallèle sur la même VM 4 CPU (courbe CRF lag 25 + re-tour lag 25
  corpus v3, 3 encodes libaom simultanés, charge observée jusqu'à
  ~12) — les vitesses d'encodage (0,9 / 0,8 fps, contre 1,2 / 1,1 fps
  en Phase 8) sont indicatives, comme en Phase 8 ch. 3. Les débits
  et qualités ne dépendent pas de la charge (encodage déterministe à
  options fixes). Aucun incident de run : EXIT=0, logs PSNR 900
  lignes, aucune interruption.
- **Fichiers étrangers dans `phase9/out/`** : `P9_F25_aom_av1_sc_crf28_lag25.mkv`,
  `P9_F25_aom_av1_sc_crf36_lag25.mkv` (courbe CRF, autre chantier),
  `P9_F25_aom_av1_sc_crf32_lag25_v3.mkv` et `P9_E_svtav1_p8_crf32_v3.mkv`
  (corpus v3, autre chantier) — non touchés, non mesurés ici.
- Corpus encore partiellement synthétique (fond jeu + caméra
  modèles, overlay Vision réel) — cf. Phase 5 §5. VMAF 720p =
  comparatif seulement (modèle calibré 1080p, saturé près de 100
  pour AV1).
- Encodes non poussés (reproductibles localement) ; seuls script,
  résultats JSON, log et rapport sont poussés sur la branche.
- Le seuil exact dans ]15, 20] n'est pas affiné (lag 16–19 non
  mesurés) : sans intérêt pratique, lag 20 et lag 25 étant
  équivalents et lag 25 étant le défaut.

## 6. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase9
python3 bench_phase9_lag15_20.py P9_F15_aom_av1_sc_crf32_lag15  # ~17 min
python3 bench_phase9_lag15_20.py P9_F20_aom_av1_sc_crf32_lag20  # ~19 min
```

Corpus : `../phase5/corpus_lossless.mkv` (402 Mo, non poussé, sha256
`c6d51001…` — voir `../phase5/corpus_manifest.json`). Encodes :
`P9_F15_aom_av1_sc_crf32_lag15.mkv` 660 327 o, sha256
`fdcaaf49f17664fcea2fd9954ddeea1fc464d768f086479b820a2da6849e2af2` ;
`P9_F20_aom_av1_sc_crf32_lag20.mkv` 733 484 o, sha256
`a3b7ceed253a9a46dddae8df3d8d9dcdd401a4c72ef1431b36051f544d86151b`.

## 7. Non fait / limites

- Pas de lag 16–19 : seuil exact dans ]15, 20] non affiné, sans
  intérêt pratique (cf. §5).
- Pas de CRF 28/36 pour lag 20 : la courbe débit/qualité à lag 20
  n'a qu'un point (autre chantier Phase 9 : courbe à lag 25).
- Pas de re-tour lag 20 sur le corpus v3 (fond dur) : autre chantier
  Phase 9 (lag 25 sur v3).
