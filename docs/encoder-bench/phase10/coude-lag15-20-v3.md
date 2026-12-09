# Phase 10, chantier 2/3 — Coude libaom lag-in-frames 15 / 20 sur le corpus v3 (fond réel)

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — libaom 0,3 fps sur v3, hors
live, rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase10/` — `bench_phase10_lag15_20_v3.py`,
`results_phase10_lag15_20_v3.json`, `run_phase10_lag15_20_v3.log`,
`out/P10_F15_aom_av1_sc_crf32_lag15_v3.mkv` (7 069 293 o),
`out/P10_F20_aom_av1_sc_crf32_lag20_v3.mkv` (6 969 087 o),
`out/vmaf_P10_*.json`, ce rapport `coude-lag15-20-v3.md`. Encodes **non
poussés** (reproductibles via le script). Logs PSNR/SSIM :
`bench/out/psnr_phase1_P10_F{15,20}_*_v3_{full,text}.log` (900 lignes chacun,
vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`, dossier
`docs/encoder-bench/phase10/`.

## 0. Question — le coude entre lag 15 et lag 20 tient-il sur fond réel ?

Rappel (Phase 9, ch. 4) : sur le corpus 30 s v2, libaom screen-content
CRF 32, le coude est franc entre lag 15 (176,1 kbps, texte 46,45 dB,
régime effondré) et lag 20 (195,6 kbps, texte 53,50 dB, = lag 25) :
+7,05 dB de texte d'un coup, seuil dans ]15, 20]. Mais v2 a un fond quasi
statique (5,18 % de pixels changés) : le coude pouvait être un artefact de
contenu facile — un fond qui bouge ×4,3 plus vite pouvait déplacer le seuil
ou l'aplatir. Ce chantier re-tourne lag 15 et lag 20 sur le **corpus v3**
(fond testsrc2 réel + grain σ=8, 22,37 % de pixels changés), toutes autres
options EXACTES de F.

**Réponse courte : le coude tient sur fond réel, à la même place et avec
la même amplitude — lag 15 texte 45,85 dB, lag 20 texte 52,46 dB
(+6,61 dB). Lag 20 = lag 25 sur v3 aussi (texte +0,32 dB, débit −1,4 %).
Nouveauté v3, qui aggrave le cas de lag 15 : sur fond dur, lag 15
n'économise plus rien — −0,03 % de débit vs lag 25 (contre −11,5 % en v2)
— sa chute de texte de −6,29 dB est une perte sèche, sans contrepartie.
Lag 15 est disqualifié sur les deux corpus, et plus nettement sur v3.**

## 1. Banc — 2 variantes, options exactes de F, corpus v3

Encodage : ffmpeg système **8.1.2**. Seule variable changée :
`-lag-in-frames`. Corpus : `phase7/corpus_v3_lossless.mkv`
(482 760 628 o, sha256 `e2157c4f…65f2e3` **vérifié avant le run** par le
script lui-même), 1280×720 @30, 900 frames, Takes 300/600, overlay Vision
réel. Mêmes métriques que Phases 7–9 (débit, PSNR global + bande texte
`crop=750:125:60:255`, SSIM, vitesse, keyframes, PSNR/VMAF des 10 frames
après chaque Take), VMAF vmaf_v0.6.1 sur ffmpeg statique 7.0.2
(`model=path=`), + PSNR texte par segment S0/S1/S2 (frames 0–299 /
300–599 / 600–899 ; n 1-based 1–300 / 301–600 / 601–900 dans le log PSNR)
pour vérifier le régime établi.

| Variante | Commande (delta vs F) |
|---|---|
| F15 libaom sc CRF 32 lag 15 (v3) | `libaom-av1 -cpu-used 5 -crf 32 -b:v 0 -g 300 -lag-in-frames 15 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |
| F20 libaom sc CRF 32 lag 20 (v3) | idem, `-lag-in-frames 20` |
| F25 / F0 / E (réfs v3, Phase 9 ch. 3, non ré-encodées) | idem, `-lag-in-frames 25 / 0` ; E = `libsvtav1 -preset 8 -crf 32 -g 300` |

Références v3 (Phase 9, ch. 3, mêmes-run) : F25 lag 25 (1 885,6 kbps,
37,00 dB, texte 52,14 dB, VMAF 99,72), F0 lag 0 (14 615,0 kbps, 40,17 dB,
texte 52,51 dB, VMAF 100,00), E SVT-AV1 p8 CRF 32 (3 202,0 kbps, 36,97 dB,
texte 49,18 dB, VMAF 99,77). Références x264 v3 (Phase 7, ch. 5) : A stock
(2 537,0 kbps, 34,15 dB, texte 33,29 dB, VMAF 95,04), K ROI combinée
(2 536,7 kbps, 34,45 dB, texte 40,95 dB, VMAF 95,77).

## 2. Résultats — tableau complet v3, lag 0 / 15 / 20 / 25 + SVT

Débits en kbps, PSNR en dB, VMAF modèle vmaf_v0.6.1 (comparatif 720p,
saturé près de 100 pour AV1 — cf. Phase 7 §3.6). « Après Take » =
moyenne des 10 frames suivant la coupe.

| Variante (v3) | Débit | PSNR | SSIM | PSNR texte | Texte S0 / S1 / S2 | Texte min frame | PSNR après Take 300/600 | Texte après Take | VMAF moy. | VMAF min / p1 | VMAF après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F libaom sc CRF 32 lag 0 (réf. Ph 9) | 14 615,0 | 40,17 | 0,95327 | 52,51 | 52,32 / 52,59 / 52,62 | 50,32 | 40,80 / 40,65 | 54,82 / 55,35 | 100,00 | 97,07 / 100,00 | 100,00 / 100,00 | 0,4 fps | 0, 300, 600 |
| **F15 libaom sc CRF 32 lag 15** | **1 885,1** | **36,87** | **0,90626** | **45,85** | **46,62 / 44,89 / 46,05** | **42,04** | **37,33 / 37,02** | **57,03 / 59,06** | **99,38** | **96,05 / 98,28** | **99,76 / 100,0** | **0,3 fps** | **0, 300, 600** |
| **F20 libaom sc CRF 32 lag 20** | **1 858,4** | **36,99** | **0,90710** | **52,46** | **52,44 / 52,68 / 52,25** | **46,90** | **37,33 / 37,03** | **57,01 / 58,92** | **99,70** | **96,07 / 98,76** | **99,82 / 100,0** | **0,3 fps** | **0, 300, 600** |
| F25 libaom sc CRF 32 lag 25 (réf. Ph 9) | 1 885,6 | 37,00 | 0,90718 | 52,14 | 52,52 / 52,23 / 51,67 | 45,71 | 37,34 / 37,05 | 56,85 / 58,94 | 99,72 | 96,09 / 98,75 | 99,82 / 100,00 | 0,4 fps | 0, 300, 600 |
| E SVT-AV1 p8 CRF 32 (réf. Ph 9) | 3 202,0 | 36,97 | 0,90831 | 49,18 | 49,50 / 49,02 / 49,03 | 37,70 | 37,36 / 36,93 | 52,31 / 52,62 | 99,77 | 96,38 / 98,78 | 99,78 / 99,99 | 3,3 fps | 0, 300, 600 |

Deltas v3 (calculés sur les valeurs brutes) :

| Comparaison (v3) | Débit | PSNR | SSIM | Texte | Après Take | VMAF |
|---|---|---|---|---|---|---|
| **F20 vs F15** | **−1,4 %** | **+0,12** | **+0,0008** | **+6,61** | 0,00 / +0,01 | **+0,32** |
| F20 vs F25 (lag 25) | −1,4 % | −0,01 | −0,0001 | **+0,32** | −0,01 / −0,02 | −0,02 |
| **F15 vs F25** | **−0,03 %** | −0,13 | −0,0009 | **−6,29** | −0,01 / 0,00 | −0,34 |
| F20 vs E (SVT) | **−42,0 %** | +0,02 | −0,0012 | **+3,28** | −0,03 / +0,10 | −0,07 |
| F15 vs E (SVT) | −41,1 % | −0,10 | −0,0021 | −3,33 | −0,03 / +0,03 | −0,39 |
| F20 vs F (lag 0) | **−87,3 % (÷7,86)** | −3,18 | −0,0462 | −0,05 | −3,47 / −3,62 | −0,30 |
| F15 vs F (lag 0) | −87,1 % (÷7,75) | −3,30 | −0,0470 | −6,66 | −3,47 / −3,60 | −0,62 |
| F20 vs A (x264) | −26,7 % | +2,84 | +0,0127 | **+19,17** | +2,23 / +3,02 | +4,66 |
| F20 vs K (meilleure x264) | −26,7 % | +2,54 | +0,0124 | **+11,51** | +1,96 / +2,21 | +3,93 |

Durées d'encodage (VM 4 CPU) : F15 3 189,4 s (53,2 min, 0,3 fps) ;
F20 2 831,4 s (47,2 min, 0,3 fps). VMAF : F15 115 s (7,8 fps),
F20 87 s (10,4 fps). Durée totale du banc : 6 530,7 s (~1 h 49 min,
encodes + VMAF + mesures PSNR/SSIM). Voir §5 pour la contention et la
lecture des vitesses.

## 3. Comparaison v2 / v3 — le coude se déplace-t-il ?

| Métrique | v2 (Phase 9, ch. 4) | v3 (ce chantier) | Δ v3 − v2 |
|---|---|---|---|
| F15 débit | 176,1 kbps | **1 885,1 kbps** | **×10,70** |
| F15 PSNR / SSIM | 38,73 / 0,92570 | 36,87 / 0,90626 | −1,86 / −0,0194 |
| F15 texte | 46,45 dB | 45,85 dB | −0,60 |
| F15 texte S0 / S1 / S2 | 46,69 / 46,39 / 46,28 | 46,62 / 44,89 / 46,05 | S1 −1,50 |
| F15 VMAF moy. / min | 99,10 / 96,59 | 99,38 / 96,05 | +0,28 / −0,54 |
| F20 débit | 195,6 kbps | **1 858,4 kbps** | **×9,50** |
| F20 PSNR / SSIM | 38,95 / 0,92689 | 36,99 / 0,90710 | −1,96 / −0,0198 |
| F20 texte | 53,50 dB | 52,46 dB | −1,04 |
| F20 texte S0 / S1 / S2 | 53,41 / 53,52 / 53,57 | 52,44 / 52,68 / 52,25 | stables |
| F20 VMAF moy. / min | 99,59 / 96,59 | 99,70 / 96,07 | +0,11 / −0,52 |
| F25 débit | 199,0 kbps | 1 885,6 kbps | ×9,48 |
| F25 texte | 53,23 dB | 52,14 dB | −1,09 |
| **Coude F15 → F20, texte** | **+7,05 dB** (46,45 → 53,50) | **+6,61 dB** (45,85 → 52,46) | même amplitude |
| **F15 vs F25, débit** | **−11,5 %** | **−0,03 %** | économie évaporée |
| **F15 vs F25, texte** | −6,78 dB | −6,29 dB | même chute |
| **F20 vs F25, débit** | −1,7 % | −1,4 % | identique |
| **F20 vs F25, texte** | +0,27 dB | +0,32 dB | identique |
| **F20 vs E (SVT), débit** | −54,5 % | −42,0 % | −12,5 points, comme F25 |

## 4. Lecture — ce qui est tranché

1. **Le coude tient sur fond réel, à la même place, avec la même
   amplitude.** Texte en fonction du lag, v3 : 52,51 (lag 0) → 45,85
   (lag 15) → **52,46 (lag 20)** → 52,14 (lag 25). Le saut entre 15 et
   20 est de +6,61 dB, contre +7,05 dB en v2 — même ordre de grandeur,
   même seuil dans ]15, 20]. Le fond dur ne déplace pas le coude : le
   seuil est une propriété de l'encodeur (lookahead nécessaire à ses
   références long terme sur texte statique), pas du fond. Le texte
   tient remarquablement quand le lag suffit : F20 ne perd que −1,04 dB
   vs v2 alors que le PSNR global perd −1,96 dB — le screen-content
   (intraBC + palette) protège le texte quand le fond se durcit.
2. **Lag 15 = lag 10, confirmé par segment sur v3 aussi.** Texte
   S0/S1/S2 46,62 / 44,89 / 46,05 dB — profil systématique, aucune
   frame au-dessus de ~47 dB en régime établi, pire frame 42,04 dB
   (v2 : 42,79 dB ; lag 10 v2 : 42,66 dB). Le segment S1 est même le
   plus faible (44,89 dB, −1,50 vs v2) : le fond dur aggrave la chute
   en milieu de clip. Le texte après Take tient comme partout
   (57,03 / 59,06) : comme en v2, lag 15 sacrifie le texte en régime
   établi, pas après coupe.
3. **Nouveauté v3 — l'économie de débit de lag 15 s'évapore
   entièrement.** En v2, lag 15 coûtait −6,78 dB de texte mais
   économisait −11,5 % de débit vs lag 25 : un (mauvais) arbitrage.
   Sur v3, lag 15 sort 1 885,1 kbps contre 1 885,6 kbps pour lag 25
   (−0,03 %, 0,5 kbps — dans le bruit) : **la même chute de texte
   (−6,29 dB) n'achète plus rien du tout.** Le fond dur domine le
   débit à CRF 32 ; le texte effondré ne libère aucun bit parce que
   les bits partent dans le fond, pas dans le texte. Lag 15 est donc
   disqualifié sur v3 sans même l'excuse du débit — pire que sur v2.
4. **Lag 20 = lag 25, sur les deux corpus.** Sur v3 : débit −1,4 %,
   PSNR −0,01 dB, SSIM −0,0001, texte **+0,32 dB**, VMAF −0,02,
   VMAF min −0,02, segments stables 52,44 / 52,68 / 52,25 (lag 25 :
   52,52 / 52,23 / 51,67), pire frame 46,90 dB contre 45,71 dB pour
   lag 25 (meilleure pire frame du banc). Toutes les métriques sont
   dans le bruit, comme en v2 (−1,7 % / −0,01 / +0,27 dB). Lag 20 bat
   SVT-AV1 de −42,0 % de débit avec texte +3,28 dB sur v3 (−54,5 % /
   +1,70 dB en v2 — le resserrement vs SVT est le même que pour lag 25,
   Phase 9 ch. 3).
5. **Keyframes : l'alignement sur les Takes tient à lag 15 comme à
   lag 20 sur fond dur.** F15 et F20 sortent `[0, 300, 600]` — comme
   E, F0 et F25 sur v3, et comme tous les lags sur v2. Le lookahead ne
   retarde ni ne déplace les IDR de scenecut, à aucun lag mesuré
   (0/10/15/20/25), sur aucun corpus.
6. **VMAF toujours saturé, PSNR texte discrimine seul.** 99,38 (F15)
   et 99,70 (F20) touchent le plafond 100 ; l'écart F20–F15 en VMAF
   (+0,32) est compressé alors que le PSNR texte les sépare de
   6,61 dB. Le VMAF min ne sépare pas F15 de F20 (96,05 / 96,07) ;
   seul le PSNR texte par segment tranche — d'où la mesure par
   segment, qui confirme le régime établi des deux côtés du coude, sur
   les deux corpus.

## 5. Verdict tranché

| Question | Réponse |
|---|---|
| Le coude entre 15 et 20 tient-il sur fond réel ? | **OUI, à la même place et avec la même amplitude** : texte 45,85 → 52,46 dB (+6,61, contre +7,05 en v2), seuil dans ]15, 20] sur les deux corpus |
| Le coude se déplace-t-il ? | **NON** : pas de déplacement, pas d'aplatissement — le seuil est une propriété de l'encodeur, pas du fond |
| Lag 15 récupère-t-il le texte sur v3 ? | **NON** : 45,85 dB, segments 46,62/44,89/46,05, pire frame 42,04 dB — même régime effondré qu'en v2 |
| Lag 15 économise-t-il des bits sur v3 ? | **NON — nouveauté** : −0,03 % vs lag 25 (contre −11,5 % en v2). La chute de texte n'achète plus rien : disqualification sans excuse débit |
| Lag 20 récupère-t-il le texte sur v3 ? | **OUI, intégralement** : 52,46 dB, +0,32 vs lag 25, segments stables 52,44/52,68/52,25, pire frame 46,90 dB (meilleure du banc) |
| Quel lag recommander pour la VOD ? | **Lag 25 (défaut libaom, marge au-dessus du seuil), CRF 32** — inchangé. **Lag 20 alternative prouvée équivalente sur les deux corpus** (débit −1,4 % v3 / −1,7 % v2, texte +0,32 / +0,27 dB vs lag 25). **Ne jamais descendre à lag 15 ou moins** quand le texte compte — sur fond dur, même l'économie de débit disparaît |
| Live du 15 janvier ? | **Rien ne change** : x264 CBR + ROI texte reste la voie directe ; AV1 logiciel 0,3 fps sur v3, VOD seulement |

**Décisions pour Mathias :**
1. **libaom screen-content `lag-in-frames 25`, CRF 32, cpu-used 5,
   intraBC + palette reste la voie VOD/archivage** : 1 885,6 kbps à
   720p30 sur fond dur avec 37,00 dB / texte 52,14 dB / VMAF 99,72 —
   devant SVT (3 202,0 kbps, texte 49,18 dB) et devant toute x264.
   Budget VOD fond dur : **~1,9 Mbps**, pas 199 kbps (chiffre v2,
   contenu Vision-like).
2. **Lag 20 autorisé comme équivalent, désormais sur les deux
   corpus** : 1 858,4 kbps v3 / 195,6 kbps v2, texte 52,46 / 53,50 dB
   — mêmes chiffres que lag 25 à ~1,5 % de bits en moins. Pas de
   raison de préférer l'un à l'autre hors marge de sécurité
   (lag 25 = défaut libaom).
3. **Ne jamais descendre à lag 15 ou moins** sur du contenu avec
   texte statique : le texte en régime établi s'effondre de ~6,5 dB
   sous le seuil 20, et sur fond dur l'économie de débit censée
   justifier la descente n'existe même plus. Le plancher sûr est
   lag 20, le défaut lag 25.

## 6. Incidents et limites

- **Charge parallèle** : l'autre chantier Phase 10 (courbe CRF 28/36
  lag 25 sur v3) tournait en parallèle sur la même VM 4 CPU (2 encodes
  libaom simultanés pendant la majeure partie du banc, charge observée
  jusqu'à ~14 ; fichiers `P10_F25_aom_av1_sc_crf{28,36}_lag25_v3.mkv`
  dans `phase10/out/`, non touchés, non mesurés ici) — les vitesses
  d'encodage (0,3 fps pour les deux variantes, contre 0,4 fps pour F25
  v3 en Phase 9 et 0,8–0,9 fps en v2) sont indicatives, comme en
  Phases 8–9. Les débits et qualités ne dépendent pas de la charge
  (encodage déterministe à options fixes). F15 plus lent que F20
  (3 189 s vs 2 831 s) est un effet de contention, pas du lag (en v2,
  l'ordre était inverse : 993 s vs 1 128 s). Aucun incident de run :
  EXIT=0, logs PSNR 900 lignes, aucune interruption, aucune reprise.
- Corpus encore partiellement synthétique (fond testsrc2 réel +
  durcissement synthétique, overlay Vision réel) — cf. Phase 7
  ch. 5 §6. Une vraie capture de jeu exigerait le PC. VMAF 720p =
  comparatif seulement (modèle calibré 1080p, saturé près de 100
  pour AV1).
- Encodes non poussés (reproductibles localement) ; seuls script,
  résultats JSON, log et rapport sont poussés sur la branche.
- Le seuil exact dans ]15, 20] n'est pas affiné (lag 16–19 non
  mesurés, sur aucun corpus) : sans intérêt pratique, lag 20 et
  lag 25 étant équivalents et lag 25 étant le défaut.

## 7. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase10
python3 bench_phase10_lag15_20_v3.py  # 2 variantes + VMAF (~1 h 50 min, VM 4 CPU, sans contention)
python3 bench_phase10_lag15_20_v3.py P10_F15_aom_av1_sc_crf32_lag15_v3  # F15 seul (~55 min)
python3 bench_phase10_lag15_20_v3.py P10_F20_aom_av1_sc_crf32_lag20_v3  # F20 seul (~50 min)
```

Corpus : `../phase7/corpus_v3_lossless.mkv` (482 760 628 o, non poussé,
sha256 `e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3`
— vérifié par le script avant le run). Encodes :
`P10_F15_aom_av1_sc_crf32_lag15_v3.mkv` 7 069 293 o, sha256
`448b3d3ec79a1ab0cd9e5042b37ad10e60f0b1178cc9119d6d8820f9ee915739` ;
`P10_F20_aom_av1_sc_crf32_lag20_v3.mkv` 6 969 087 o, sha256
`4676f23e69c964bd047e6b0711758abdb1af2334cb6387e7f09496cf568c451a`.

## 8. Non fait / limites

- Pas de lag 16–19 sur v3 : seuil exact dans ]15, 20] non affiné,
  sans intérêt pratique (cf. §6).
- Pas de CRF 28/36 pour lag 20 sur v3 : la courbe débit/qualité à
  lag 20 n'a qu'un point par corpus (chantier Phase 10 voisin : courbe
  à lag 25 sur v3).
- Pas de vraie capture de jeu : le fond v3 reste un signal de test +
  durcissement synthétique, pas un enregistrement de partie (cf.
  Phase 7 ch. 5 §6).
