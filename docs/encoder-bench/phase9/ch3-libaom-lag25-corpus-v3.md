# Phase 9, chantier 3/5 — Re-tour libaom lag-in-frames 25 sur le corpus v3 (fond réel)

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — libaom 0,4 fps sur v3, hors
live, rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase9/` — `bench_phase9_ch3.py`,
`results_phase9_ch3.json`, `run_phase9_ch3.log`, `run_phase9_ch3_f0.log`,
`out/P9_E_svtav1_p8_crf32_v3.mkv` (12 007 470 o),
`out/P9_F25_aom_av1_sc_crf32_lag25_v3.mkv` (7 071 075 o),
`out/P9_F0_aom_av1_sc_crf32_lag0_v3.mkv` (54 806 081 o),
`out/vmaf_P9_*.json`, ce rapport `ch3-libaom-lag25-corpus-v3.md`. Encodes
**non poussés** (reproductibles via le script). Logs PSNR/SSIM :
`bench/out/psnr_phase1_P9_*_{full,text}.log` (900 lignes chacun, vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`, dossier
`docs/encoder-bench/phase9/`.

## 0. Question — le gain spectaculaire de lag 25 tient-il sur fond réel ?

Rappel (Phase 8, ch. 3) : sur le corpus v2 (fond quasi statique, 5,18 % de
pixels changés), libaom screen-content CRF 32 lag 25 tombait à **199,0 kbps
(−95,2 % vs lag 0, −53,7 % vs SVT-AV1)** à qualité égale ou meilleure,
texte 53,23 dB — voie VOD recommandée devant SVT. Mais le corpus v2 est
partiellement synthétique et son fond quasi statique masquait peut-être le
handicap lag 0 autant qu'il flattait lag 25. Ce chantier re-tourne la
variante F25 sur le **corpus v3** (fond testsrc2 réel 30 s + grain σ=8,
22,37 % de pixels changés, ×4,3 vs v2), avec les deux références
nécessaires au verdict, mesurées ici **même-run sur v3** (jamais mesurées
sur v3 avant) : F lag 0 et E SVT-AV1 p8 CRF 32, options exactes Phase 7.

**Réponse courte : la recommandation VOD SURVIT, mais les chiffres
spectaculaires se resserrent — et le « 199 kbps » est un chiffre de
contenu Vision-like, pas un chiffre général. Sur v3, lag 25 reste devant
SVT (−41,1 % de débit à qualité égale, texte +2,96 dB) et écrase lag 0
(−87,1 %, ÷7,75), mais le débit absolu est ×9,5 plus élevé qu'en v2
(1 885,6 kbps) : le fond dur coûte des bits même avec lookahead. La voie
libaom lag 25 reste la voie VOD/archivage recommandée sur les deux
corpus ; la marge vs SVT doit être citée par corpus (−53,7 % v2,
−41,1 % v3), et le budget VOD sur fond dur est ~1,9 Mbps à 720p30 CRF 32,
pas 199 kbps.**

## 1. Corpus v3 — structure exacte (mêmes Takes que v2)

Référence `phase7/corpus_v3_lossless.mkv` (482 760 628 o, sha256
`e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3`
**vérifié avant le run**, conforme à `corpus_v3_manifest.json`), 1280×720
@30, 900 frames, 30 s, **Takes 300/600 (10 s / 20 s) — identiques à v2**.
Couches (Phase 7, ch. 5) : fond **testsrc2 réel** 30 s (lavfi, mires
couleur, cercle mobile, damier haute fréquence, ligne diagonale,
timecode), miroir H + BGR en S1, miroir V + R↔G en S2 aux Takes ; grain
σ=8 (v2 : σ=4), 12 unités mobiles, bandes sinusoïdales (synthétique) ;
caméra PiP 320×180 synthétique (stand-in) ; **overlay compteur Vision
réel** (bande 750×125, x=60 y=255, mêmes vraies frames que v2) ; titres +
ticker synthétiques. Mouvement thr12 : 22,37 % moyenne (v2 : 5,18 %,
**×4,3**), 88,63 % / 88,70 % aux Takes (v2 : 88,72 % / 88,79 %, coupes
aussi franches) ; dureté CRF 23 3 s : 4 432 kbps (v2 : 1 294, ×3,4).
Bande texte mesurée : `crop=750:125:60:255`, identique à v2.

## 2. Banc — 3 variantes, options F exactes

Encodage : ffmpeg système **8.1.2**. Seule variable changée entre F25 et
F0 : `-lag-in-frames`. Mêmes métriques que Phases 7–8, VMAF vmaf_v0.6.1
sur ffmpeg statique 7.0.2 (`model=path=`).

| Variante | Commande |
|---|---|
| F25 libaom sc CRF 32 lag 25 (v3) | `libaom-av1 -cpu-used 5 -crf 32 -b:v 0 -g 300 -lag-in-frames 25 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |
| F0 libaom sc CRF 32 lag 0 (v3, réf. même-run) | idem, `-lag-in-frames 0` |
| E SVT-AV1 p8 CRF 32 (v3, réf. même-run) | `libsvtav1 -preset 8 -crf 32 -g 300 -pix_fmt yuv420p` |

Références v2 (non ré-encodées) : Phase 8 ch. 3 (F25 199,0 kbps, F10
175,4 kbps) + Phase 7 ch. 3 (E SVT 430,0 kbps, F lag 0 4 145,5 kbps).
Références x264 v3 (Phase 7 ch. 5, non ré-encodées) : A stock 2 537,0 kbps
/ 34,15 dB / texte 33,29 / VMAF 95,04 ; K ROI combinée 2 536,7 kbps /
34,45 dB / texte 40,95 / VMAF 95,77.

## 3. Résultats — tableau complet v3

Débits en kbps, PSNR en dB, VMAF modèle vmaf_v0.6.1 (comparatif 720p,
saturé près de 100 pour AV1 — cf. Phase 7 §3.6). « Après Take » =
moyenne des 10 frames suivant la coupe.

| Variante | Débit | PSNR | SSIM | PSNR texte | PSNR après Take 300/600 | Texte après Take | VMAF moy. | VMAF min / p1 | VMAF après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A x264 stock (v3, réf.) | 2 537,0 | 34,15 | 0,89437 | 33,29 | 35,10 / 34,01 | 35,03 / 35,23 | 95,04 | 92,26 / 92,67 | 97,08 / 96,79 | 12,9 fps* | toutes les 60 |
| K x264 ROI combinée (v3, réf.) | 2 536,7 | 34,45 | 0,89475 | 40,95 | 35,37 / 34,82 | 44,17 / 44,46 | 95,77 | 90,52 / 94,41 | 97,12 / 97,65 | 26,4 fps* | 0, 300, 600 |
| E SVT-AV1 p8 CRF 32 (v3) | 3 202,0 | 36,97 | 0,90831 | 49,18 | 37,36 / 36,93 | 52,31 / 52,62 | 99,77 | 96,38 / 98,78 | 99,78 / 99,99 | 3,3 fps | 0, 300, 600 |
| F0 libaom sc CRF 32 lag 0 (v3) | 14 615,0 | 40,17 | 0,95327 | 52,51 | 40,80 / 40,65 | 54,82 / 55,35 | 100,00 | 97,07 / 100,00 | 100,00 / 100,00 | 0,4 fps | 0, 300, 600 |
| **F25 libaom sc CRF 32 lag 25 (v3)** | **1 885,6** | **37,00** | **0,90718** | **52,14** | **37,34 / 37,05** | **56,85 / 58,94** | **99,72** | **96,09 / 98,75** | **99,82 / 100,00** | **0,4 fps** | **0, 300, 600** |

\* Vitesses x264 v3 indicatives (contention Phase 7 ch. 5).

Deltas v3 (calculés sur les valeurs brutes) :

| Comparaison | Débit | PSNR | SSIM | Texte | Texte après Take | VMAF |
|---|---|---|---|---|---|---|
| F25 vs F0 (lag 0), v3 | **−87,1 % (÷7,75)** | −3,17 | −0,0461 | −0,37 | **+2,03 / +3,59** | −0,28 |
| F25 vs E (SVT), v3 | **−41,1 %** | +0,03 | −0,0011 | **+2,96** | +4,54 / +6,32 | −0,05 |
| F0 vs E (SVT), v3 | +356,4 % | +3,20 | +0,0450 | +3,33 | +2,51 / +2,73 | +0,23 |
| F25 vs A (x264), v3 | −25,7 % | +2,85 | +0,0128 | **+18,85** | +21,82 / +23,71 | +4,68 |
| F25 vs K (meilleure x264), v3 | −25,7 % | +2,55 | +0,0124 | **+11,19** | +12,68 / +14,48 | +3,95 |
| E vs A (x264), v3 | +26,2 % | +2,82 | +0,0139 | +15,89 | +2,33 / +2,69 | +4,73 |

Durées d'encodage (VM 4 CPU) : E 270,8 s (3,3 fps) ; F25 2 267,2 s
(37,8 min, 0,4 fps) ; F0 2 234,8 s (37,2 min, 0,4 fps). VMAF : ~96–97 s
par variante. Voir §5 pour la contention et la lecture des vitesses.

## 4. Comparaison v2 vs v3 — le gain tient-il ?

| Métrique | v2 (Phase 8 ch. 3 / Phase 7 ch. 3) | v3 (ce chantier) | Δ v3 − v2 |
|---|---|---|---|
| F25 débit | 199,0 kbps | **1 885,6 kbps** | **×9,48** |
| F25 PSNR / SSIM | 38,96 / 0,92691 | 37,00 / 0,90718 | −1,96 / −0,0197 |
| F25 texte | 53,23 dB | 52,14 dB | −1,09 |
| F25 VMAF moy. / min | 99,58 / 96,60 | 99,72 / 96,09 | +0,14 / −0,51 |
| F25 texte après Take | 57,84 / 59,20 | 56,85 / 58,94 | −0,99 / −0,26 |
| F0 débit | 4 145,5 kbps | 14 615,0 kbps | ×3,53 |
| F0 PSNR / texte | 39,74 / 52,40 | 40,17 / 52,51 | +0,43 / +0,11 |
| E SVT débit | 430,0 kbps | 3 202,0 kbps | ×7,45 |
| E SVT PSNR / texte | 38,94 / 51,80 | 36,97 / 49,18 | −1,97 / −2,62 |
| **F25 vs F0** | **−95,2 % (÷20,8)** | **−87,1 % (÷7,75)** | gain ÷2,7 plus petit |
| **F25 vs E (SVT)** | **−53,7 %** | **−41,1 %** | gain −12,6 points |
| F25 vs E, PSNR / texte | +0,02 / +1,43 dB | +0,03 / +2,96 dB | qualité égale, texte mieux |
| F25 vs K (x264), débit / texte | −92,1 % / +9,72 dB | −25,7 % / +11,19 dB | débit : x264 sature à 2 537k |

Stabilité par segment (logs PSNR texte, 900 frames) : F25 v3 S0 52,52 /
S1 52,23 / S2 51,67 dB, pire frame 45,71 dB (n=452) — pas de décrochage
en régime établi, contrairement à lag 10 en v2 (45,97 dB de moyenne).
F0 v3 : 52,32 / 52,59 / 52,62, pire frame 50,32 dB — plus uniforme, au
prix de 7,75× les bits. E SVT v3 : 49,50 / 49,02 / 49,03, pire frame
**37,70 dB** (n=421) — SVT a un frame de texte faible que F25 n'a pas
(45,71 dB). PSNR global par segment : F25 37,05 / 37,03 / 36,91, F0
40,18 / 40,21 / 40,12, E 37,04 / 37,03 / 36,83 — stables tous les trois.

## 5. Lecture — ce qui est tranché

1. **Le gain vs lag 0 se resserre mais reste énorme : −87,1 % (÷7,75)
   contre −95,2 % (÷20,8) en v2.** Le mécanisme de la Phase 8 tient :
   sans lookahead ni alt-refs, libaom re-codait chaque frame animée
   presque en intra ; avec, les alt-refs absorbent le fond. Mais
   l'ampleur ÷20,8 était en partie un artefact du fond quasi statique
   de v2 : lag 0 y était catastrophique (4 145,5 kbps pour un fond qui
   ne bouge presque pas) ET lag 25 y était miraculeux (199,0 kbps).
   Sur fond dur, lag 0 ne gonfle « que » ×3,53 (14 615 kbps — il
   dépensait déjà au maximum) tandis que lag 25 gonfle ×9,48. Le
   handicap lag 0 est réel sur les deux corpus ; son ampleur dépend
   du contenu.
2. **Le gain vs SVT se resserre aussi : −41,1 % contre −53,7 % en v2
   — et c'est toujours une victoire nette à qualité égale.** PSNR
   global +0,03 dB, texte **+2,96 dB** (mieux qu'en v2 : +1,43 dB),
   texte après Take +4,54 / +6,32 dB, VMAF −0,05 (dans la saturation),
   VMAF min −0,29. SVT dépense 3 202 kbps sur v3 contre 430 en v2
   (×7,45) : le fond dur coûte cher aux deux encodeurs AV1, un peu
   moins cher à libaom avec lookahead qu'à SVT. **La recommandation
   VOD survit : libaom lag 25 reste devant SVT sur les deux corpus.**
3. **Le chiffre « 199 kbps » est un chiffre de contenu Vision-like,
   pas un chiffre général.** Sur fond dur, le même réglage (CRF 32,
   cpu-used 5, intraBC + palette, lag 25) sort **1 885,6 kbps** à
   720p30 — ×9,5. Quiconque budgète une archive AV1 sur du contenu
   réel doit compter ~1,9 Mbps, pas 199 kbps. Inversement, le texte
   tient remarquablement : 52,14 dB sur v3 contre 53,23 en v2 (−1,09
   dB seulement) alors que le PSNR global perd −1,96 dB — le
   screen-content (intraBC + palette) protège le texte quand le fond
   se durcit, et le texte après Take est même meilleur que lag 0
   (+2,03 / +3,59 dB) malgré 7,75× moins de bits.
4. **Lag 0 reste disqualifié, sur les deux corpus.** Sur v3 il coûte
   14 615 kbps (+356 % vs SVT, ÷7,75 vs lag 25) pour +3,17 dB global
   et +0,37 dB de texte seulement — et un texte après Take
   **moins bon** que lag 25. Le VMAF 100,00 (moyenne et p1) montre
   que le modèle est au plafond : il ne peut plus discriminer F0 de
   F25 sur v3, le PSNR/SSIM le font (−3,17 dB / −0,0461).
5. **Contre x264, l'avantage débit s'inverse en apparence, pas en
   substance.** F25 v3 : −25,7 % vs A/K (2 537 kbps) contre −92,1 %
   en v2 — parce que x264 est en CBR 2 500k saturé sur les deux
   corpus : son débit ne bouge pas quand le contenu se durcit, c'est
   sa qualité qui s'effondre (34,15 dB, texte 33,29 dB). À budget
   comparable, AV1 lag 25 donne +2,85 dB global et **+18,85 dB
   texte** vs x264 stock, +11,19 dB vs la meilleure x264 (K, ROI
   combinée). SVT, lui, dépasse même le CBR x264 en débit sur v3
   (3 202 kbps, +26,2 %) — à CRF 32, SVT n'est plus « moins cher que
   x264 » sur fond dur, libaom lag 25 l'est encore.
6. **Keyframes : l'alignement sur les Takes tient avec lookahead sur
   fond dur.** F25, F0 et E sortent `[0, 300, 600]` — comme en v2.
   La détection de coupe franche survit au tampon de 25 frames même
   quand le fond bouge ×4,3 plus vite en régime.
7. **Vitesses : 0,4 fps pour libaom sur v3 (les deux lags), 3,3 fps
   pour SVT.** F25 a tourné en contention avec les deux autres
   chantiers libaom Phase 9 (3 encodes en parallèle sur 4 CPU, load
   jusqu'à ~8,9) ; F0 a tourné seul après le redémarrage VM (§6) et
   sort pourtant le même 0,4 fps — le fond dur domine la vitesse,
   pas la contention. En v2, F25 sortait 1,1 fps : le fond dur coûte
   ~×2,7 en vitesse aussi. Rien ne change pour le 15 janvier : AV1
   logiciel = VOD / archive seulement, ~75× le temps réel sur v3.

## 6. Verdict tranché

| Question | Réponse |
|---|---|
| Gain F25 vs lag 0 tient-il sur fond réel ? | **Oui, resserré : −87,1 % (÷7,75) contre −95,2 % (÷20,8) en v2.** Toujours un effondrement du débit, plus un artefact d'ampleur v2 qu'un renversement. |
| Gain F25 vs SVT tient-il sur fond réel ? | **Oui, resserré : −41,1 % contre −53,7 % en v2, à qualité égale (PSNR +0,03, texte +2,96 dB).** |
| Recommandation VOD (lag 25 devant SVT) survit-elle ? | **OUI, survit — nuancée, pas restreinte.** Lag 25 reste la voie VOD/archivage recommandée sur les deux corpus (meilleur rapport qualité/débit, meilleur texte : 53,23 dB v2, 52,14 dB v3). Mais les marges se citent **par corpus** (−53,7 % / −41,1 % vs SVT), et le budget absolu sur fond dur est **~1,9 Mbps à 720p30 CRF 32**, pas 199 kbps. |
| Le « 199 kbps » est-il généralisable ? | **NON.** Chiffre de contenu Vision-like (fond quasi statique). Sur fond réel dur : ×9,5. Ne pas le présenter comme un débit AV1 général. |
| Lag 0 disqualifié ? | **OUI, confirmé sur v3** : 14 615 kbps pour +0,37 dB de texte et un texte après Take moins bon que lag 25. |
| Live du 15 janvier ? | **Rien ne change** : x264 CBR + ROI texte reste la voie directe ; AV1 logiciel 0,4 fps sur v3, VOD seulement. |

**Décisions pour Mathias :**
1. **libaom screen-content `lag-in-frames 25`, CRF 32, cpu-used 5,
   intraBC + palette reste la voie VOD/archivage** : 1 885,6 kbps à
   720p30 sur fond dur avec 37,00 dB / texte 52,14 dB / VMAF 99,72 —
   devant SVT (3 202,0 kbps, texte 49,18 dB) et devant toute x264.
   Candidat pour les rediffusions / archives du live, pas pour le
   direct.
2. **Citer les marges par corpus** : −53,7 % vs SVT sur contenu
   Vision-like (v2), −41,1 % sur fond dur (v3) ; budget VOD
   ~1,9 Mbps sur fond dur. Le « 199 kbps » ne se cite qu'avec son
   contexte (fond quasi statique).
3. **Ne plus jamais utiliser `lag-in-frames 0`** sur du contenu
   animé : confirmé disqualifié sur les deux corpus.
4. **Prochain point de mesure (optionnel, sans PC)** : la courbe
   lag 25 à CRF 28/36 existe désormais en v2 (chantier Phase 9
   voisin) — un point CRF 28/36 sur v3 dirait si l'écart lag25/SVT
   se resserre ou s'élargit quand le budget monte ; et le coude
   lag 15/20 sur v2 (chantier Phase 9 voisin) mériterait un
   re-tour sur v3 si le coude v2 tombe entre 15 et 25.

## 7. Incidents et limites

- **Redémarrage VM pendant le run F0 lag 0** (~12:07–12:14 CET,
  uptime 1 min à la reprise 12:15) : le premier run F0 a été tué en
  cours d'encodage (fichier 0 o, aucune entrée F0 dans les
  résultats, E et F25 terminés avant, non affectés). Reprise par
  relance du même script (variantes déjà complètes sautées) :
  F0 re-encodé seul depuis zéro, 2 234,8 s, EXIT=0, logs PSNR 900
  lignes. Aucun résultat ne provient du run interrompu.
- **Charge parallèle** : les deux autres chantiers libaom Phase 9
  (courbe CRF, coude lag 15/20) tournaient en parallèle sur la même
  VM 4 CPU pendant E et F25 (fichiers `P9_F15/F20`,
  `P9_F25_..._crf28/crf36` dans `phase9/out/`, non touchés, non
  mesurés ici) — les vitesses d'encodage sont indicatives, comme en
  Phases 7–8. Les débits et qualités ne dépendent pas de la charge
  (encodage déterministe à options fixes). F0, tourné seul, confirme
  le 0,4 fps sur v3.
- Corpus encore partiellement synthétique (fond testsrc2 réel +
  durcissement synthétique, overlay Vision réel) — cf. Phase 7
  ch. 5 §6. Une vraie capture de jeu exigerait le PC. VMAF 720p =
  comparatif seulement (modèle calibré 1080p, saturé près de 100
  pour AV1, au plafond 100,00 pour F0).
- Encodes non poussés (reproductibles localement) ; seuls scripts,
  résultats JSON, logs et rapport sont poussés sur la branche.

## 8. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase9
python3 bench_phase9_ch3.py   # 3 variantes + VMAF (~85 min, VM 4 CPU, sans contention)
python3 bench_phase9_ch3.py P9_F25_aom_av1_sc_crf32_lag25_v3  # F25 seul (~40 min)
```

Corpus : `../phase7/corpus_v3_lossless.mkv` (482 760 628 o, non poussé,
sha256 `e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3`
— voir `../phase7/corpus_v3_manifest.json`). Encodes :
`P9_E_svtav1_p8_crf32_v3.mkv` 12 007 470 o, sha256
`9a99e23c1e7dd243126d7676c9f76ada356e460120dedfd9fb8b222e36f40c41` ;
`P9_F25_aom_av1_sc_crf32_lag25_v3.mkv` 7 071 075 o, sha256
`a47ae7ecb9dad967dde976eb71e02f7d1ae4edb47bb8b2765499690222dca653` ;
`P9_F0_aom_av1_sc_crf32_lag0_v3.mkv` 54 806 081 o, sha256
`32bc48b9adc6bc08aacc2321b1e7414e208d31519e6f2f8a852a0c62c6c7b67f`.

## 9. Non fait / limites

- Pas de CRF 28/36 pour libaom lag 25 sur v3 : la courbe débit/qualité
  AV1 sur v3 n'a qu'un point par encodeur (cf. §6.4).
- Pas de lag intermédiaire 15/20 sur v3 : le coude est localisé entre
  10 et 25 en v2, non affiné sur v3.
- Pas de vraie capture de jeu : le fond v3 reste un signal de test +
  durcissement synthétique, pas un enregistrement de partie (cf.
  Phase 7 ch. 5 §6).
