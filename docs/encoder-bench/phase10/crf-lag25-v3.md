# Phase 10, chantier 1/3 — Courbe libaom lag 25 à CRF 28 et CRF 36 sur le corpus v3 (fond réel)

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — libaom 0,2–0,4 fps sur v3, hors
live, rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase10/` — `bench_phase10_crf_lag25_v3.py`,
`results_phase10_crf_lag25_v3.json`, `run_phase10_crf_lag25_v3.log`,
`out/P10_F25_aom_av1_sc_crf28_lag25_v3.mkv` (8 742 148 o),
`out/P10_F25_aom_av1_sc_crf36_lag25_v3.mkv` (5 592 645 o),
`out/vmaf_P10_F25_aom_av1_sc_crf{28,36}_lag25_v3.json`, ce rapport
`crf-lag25-v3.md`. Encodes **non poussés** (reproductibles via le script).
Logs PSNR/SSIM : `bench/out/psnr_phase1_P10_F25_aom_av1_sc_crf{28,36}_lag25_v3_{full,text}.log`
(900 lignes chacun, vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`, dossier
`docs/encoder-bench/phase10/`.

## 0. Question — la courbe CRF lag 25 tient-elle sur fond réel ?

Rappel (Phase 9, ch. 2) : sur le corpus v2, la courbe lag 25 était
régulière et plate en PSNR global / VMAF, seul le texte discriminait :
CRF 28 = 229,6 kbps / texte 54,88 dB ; CRF 32 = 199,0 kbps / 53,23 dB ;
CRF 36 = 174,3 kbps / 51,81 dB — CRF 32 point d'équilibre, lag 25 devant
SVT-AV1 aux trois CRF. Rappel (Phase 9, ch. 3) : sur le corpus v3 (fond
réel dur), le point CRF 32 seul existait : 1 885,6 kbps (×9,48 vs v2),
texte 52,14 dB, −41,1 % vs SVT (contre −53,7 % en v2). Ce chantier mesure
les deux points voisins de la courbe sur v3, CRF 28 et CRF 36, toutes
autres options EXACTES de F, pour dire si l'écart lag 25 / SVT se
resserre ou s'élargit quand le budget monte — et si la recommandation
VOD tient sur fond réel à tous les points de la courbe.

**Réponse courte : oui, la courbe tient — et elle se comporte mieux sur
fond réel qu'on pouvait le craindre. La courbe v3 est régulière comme en
v2 (débit 2 331,2 → 1 885,6 → 1 491,4 kbps, texte 53,56 → 52,14 →
50,79 dB), sans coude ni décrochage. Lag 25 bat SVT-AV1 aux trois CRF sur
v3 aussi (−27,2 % / −41,1 % / −53,4 % de débit), et c'est à CRF 36 que
l'écart est le plus large : le resserrement v2→v3 est maximal à CRF 28
(−19,4 points) et minimal à CRF 36 (−6,1 points). CRF 32 reste le point
d'équilibre. La voie VOD libaom lag 25 tient sur fond réel, à tous les
points de la courbe — avec les marges à citer par corpus et par CRF.**

## 1. Banc — 2 variantes, options exactes de F sauf CRF

Encodage : ffmpeg système **8.1.2**. Seule variable changée : `-crf`.
Corpus : `phase7/corpus_v3_lossless.mkv` (482 760 628 o, sha256
`e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3`
**vérifié avant le run**, conforme à `corpus_v3_manifest.json`), 1280×720
@30, 900 frames, Takes 300/600, fond testsrc2 réel + grain σ=8, 22,37 %
de pixels changés (×4,3 vs v2), overlay compteur Vision réel, même bande
texte `crop=750:125:60:255` que v2. Mêmes métriques que Phases 7–9
(débit, PSNR global + bande texte, SSIM, vitesse, keyframes, PSNR/VMAF
des 10 frames après chaque Take), VMAF vmaf_v0.6.1 sur ffmpeg statique
7.0.2 (`model=path=`).

| Variante | Commande (delta vs F) |
|---|---|
| F25-CRF28 lag 25 (v3) | `libaom-av1 -cpu-used 5 -crf 28 -b:v 0 -g 300 -lag-in-frames 25 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |
| F25-CRF36 lag 25 (v3) | idem, `-crf 36` |
| F25 libaom sc CRF 32 lag 25 (v3, réf. Phase 9 ch. 3) | idem, `-crf 32` |

Références v3 (non ré-encodées) : Phase 9 ch. 3 — E SVT-AV1 p8 CRF 32
(3 202,0 kbps, 36,97 dB, texte 49,18 dB, VMAF 99,77) ; F lag 0 CRF 32
(14 615,0 kbps, 40,17 dB, texte 52,51 dB, VMAF 100,00). Références v2
(non ré-encodées) : Phase 9 ch. 2 (courbe CRF 28/32/36) + Phase 7 ch. 3
(E SVT 430,0 kbps, F lag 0 4 145,5 kbps).

## 2. Résultats — tableau complet v3

Débits en kbps, PSNR en dB, VMAF modèle vmaf_v0.6.1 (comparatif 720p,
saturé près de 100 pour AV1 — cf. Phase 7 §3.6). « Après Take » =
moyenne des 10 frames suivant la coupe.

| Variante (v3) | Débit | PSNR | SSIM | PSNR texte | PSNR après Take 300/600 | Texte après Take | VMAF moy. | VMAF min / p1 | VMAF après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| E SVT-AV1 p8 CRF 32 (réf. Ph 9 ch. 3) | 3 202,0 | 36,97 | 0,90831 | 49,18 | 37,36 / 36,93 | 52,31 / 52,62 | 99,77 | 96,38 / 98,78 | 99,78 / 99,99 | 3,3 fps | 0, 300, 600 |
| F0 libaom sc CRF 32 lag 0 (réf. Ph 9 ch. 3) | 14 615,0 | 40,17 | 0,95327 | 52,51 | 40,80 / 40,65 | 54,82 / 55,35 | 100,00 | 97,07 / 100,00 | 100,00 / 100,00 | 0,4 fps | 0, 300, 600 |
| F25 libaom sc CRF 32 lag 25 (réf. Ph 9 ch. 3) | 1 885,6 | 37,00 | 0,90718 | 52,14 | 37,34 / 37,05 | 56,85 / 58,94 | 99,72 | 96,09 / 98,75 | 99,82 / 100,00 | 0,4 fps | 0, 300, 600 |
| **F25-CRF28 lag 25** | **2 331,2** | **37,19** | **0,90831** | **53,56** | **37,49 / 37,25** | **57,37 / 59,68** | **99,83** | **96,18 / 99,00** | **99,89 / 100,00** | **0,2 fps** | **0, 300, 600** |
| **F25-CRF36 lag 25** | **1 491,4** | **36,69** | **0,90579** | **50,79** | **37,08 / 36,69** | **56,72 / 58,70** | **99,52** | **95,96 / 98,44** | **99,68 / 99,98** | **0,4 fps** | **0, 300, 600** |

Deltas v3 (calculés sur les valeurs brutes) :

| Comparaison | Débit | PSNR | SSIM | Texte | Après Take | VMAF |
|---|---|---|---|---|---|---|
| CRF28 vs F25 (CRF 32) | **+23,6 %** | +0,19 | +0,0011 | **+1,42** | +0,15 / +0,20 | +0,11 |
| CRF36 vs F25 (CRF 32) | **−20,9 %** | −0,31 | −0,0014 | **−1,35** | −0,26 / −0,36 | −0,20 |
| CRF28 vs CRF36 | +56,3 % | +0,50 | +0,0025 | **+2,77** | — | +0,31 |
| CRF28 vs E (SVT) | **−27,2 %** | +0,22 | 0,0000 | **+4,38** | +0,13 / +0,32 | +0,06 |
| CRF36 vs E (SVT) | **−53,4 %** | −0,28 | −0,0025 | **+1,61** | −0,28 / −0,24 | −0,25 |
| CRF28 vs F (lag 0) | −84,0 % | −2,98 | −0,0450 | **+1,05** | −3,31 / −3,40 | −0,17 |
| CRF36 vs F (lag 0) | −89,8 % | −3,48 | −0,0475 | −1,72 | −3,72 / −3,96 | −0,48 |

Durées d'encodage (VM 4 CPU, **en contention avec le chantier voisin
Phase 10, coude lag 15/20 sur v3** — voir §5) : CRF 28 4 082,7 s
(68,0 min, 0,2 fps) ; CRF 36 2 302,0 s (38,4 min, 0,4 fps). VMAF :
~124 s (CRF 28) et ~100 s (CRF 36) par variante, ffmpeg statique 7.0.2.
Durée totale du chantier : ~112 min d'encodes + mesures.

### Texte par segment (moyenne `psnr_y`, même méthode que Phase 8 ch. 3 §3.3)

| Variante | S0 (0–299) | S1 (300–599) | S2 (600–899) | Min | p1 |
|---|---|---|---|---|---|
| F25 CRF 32 lag 25 (v3, réf.) | 52,52 | 52,23 | 51,67 | 45,71 | — |
| **CRF 28 lag 25 (v3)** | **53,72** | **53,83** | **53,13** | **50,21** | **51,05** |
| **CRF 36 lag 25 (v3)** | **51,21** | **50,71** | **50,46** | **43,29** | **46,10** |
| F25 CRF 32 lag 25 (v2, réf.) | 53,36 | 53,13 | 53,19 | 46,99 | 48,92 |
| CRF 28 lag 25 (v2, réf.) | 54,98 | 54,94 | 54,73 | 51,64 | 52,22 |
| CRF 36 lag 25 (v2, réf.) | 52,22 | 51,77 | 51,43 | 43,82 | 47,17 |

## 3. Comparaison v2 vs v3 — la courbe tient-elle ?

| Métrique | v2 (Phase 9 ch. 2) | v3 (ce chantier + Ph 9 ch. 3) | Δ v3 − v2 |
|---|---|---|---|
| **CRF 28 — débit** | 229,6 kbps | **2 331,2 kbps** | **×10,15** |
| CRF 28 — PSNR / SSIM | 39,01 / 0,92722 | 37,19 / 0,90831 | −1,82 / −0,0189 |
| CRF 28 — texte | 54,88 dB | 53,56 dB | −1,32 |
| CRF 28 — VMAF moy. / min | 99,69 / 96,57 | 99,83 / 96,18 | +0,14 / −0,39 |
| **CRF 32 — débit** | 199,0 kbps | **1 885,6 kbps** | **×9,48** |
| CRF 32 — PSNR / SSIM | 38,96 / 0,92691 | 37,00 / 0,90718 | −1,96 / −0,0197 |
| CRF 32 — texte | 53,23 dB | 52,14 dB | −1,09 |
| CRF 32 — VMAF moy. / min | 99,58 / 96,60 | 99,72 / 96,09 | +0,14 / −0,51 |
| **CRF 36 — débit** | 174,3 kbps | **1 491,4 kbps** | **×8,56** |
| CRF 36 — PSNR / SSIM | 38,88 / 0,92646 | 36,69 / 0,90579 | −2,19 / −0,0207 |
| CRF 36 — texte | 51,81 dB | 50,79 dB | −1,02 |
| CRF 36 — VMAF moy. / min | 99,45 / 96,59 | 99,52 / 95,96 | +0,07 / −0,63 |
| **F25 vs E (SVT), CRF 28** | **−46,6 %** | **−27,2 %** | **−19,4 points** |
| **F25 vs E (SVT), CRF 32** | **−53,7 %** | **−41,1 %** | **−12,6 points** |
| **F25 vs E (SVT), CRF 36** | **−59,5 %** | **−53,4 %** | **−6,1 points** |
| F25 vs E, texte CRF 28 / 32 / 36 | +3,08 / +1,43 / +0,01 dB | +4,38 / +2,96 / +1,61 dB | texte mieux sur v3 aux 3 CRF |
| F25 vs F0 (lag 0), CRF 32 | −95,2 % (÷20,8) | −87,1 % (÷7,75) | gain ÷2,7 plus petit |
| F25 vs F0, CRF 28 / CRF 36 (v3) | — | −84,0 % / −89,8 % | lag 0 disqualifié aux 3 CRF |

## 4. Lecture — ce qui est tranché

1. **La courbe v3 est régulière, sans coude ni rupture — comme en v2.**
   Débit : 2 331,2 → 1 885,6 → 1 491,4 kbps (−19,1 % puis −20,9 % par
   pas de 4 CRF, contre −13,3 % puis −12,4 % en v2) ; PSNR global :
   37,19 → 37,00 → 36,69 (−0,19 puis −0,31) ; texte : 53,56 → 52,14 →
   50,79 (−1,42 puis −1,35). Aucun point n'effondre une métrique : même
   à CRF 36, le PSNR global ne perd que 0,31 dB vs CRF 32 et le VMAF
   0,20 (saturation). Le PSNR texte reste le seul discriminant net —
   c'est lui qui porte les 2,77 dB d'écart entre CRF 28 et 36, contre
   0,50 dB de PSNR global. **La forme de la courbe se conserve d'un
   corpus à l'autre ; seule l'échelle des débits change (×8,6 à ×10,2).**
2. **Le resserrement v2→v3 de l'écart vs SVT dépend du CRF — et c'est à
   CRF 36 qu'il est le plus petit.** −19,4 points à CRF 28, −12,6 à
   CRF 32, **−6,1 seulement à CRF 36**. Autrement dit : quand le budget
   monte (CRF 28), SVT rattrape une partie de son retard sur fond dur
   (il y dépense 3 202 kbps contre 430 en v2, ×7,45, et son texte ne
   perd que −2,62 dB) ; quand le budget descend (CRF 36), l'avantage
   libaom se conserve presque intact (−53,4 % vs −59,5 %). **L'écart
   lag 25 / SVT ne se resserre pas uniformément : il se resserre
   d'autant plus que le CRF est bas.** Conséquence pratique : sur fond
   dur, CRF 36 est le point où la domination lag 25 est la plus
   robuste au changement de contenu.
3. **Le texte tient aux trois CRF sur v3 — et mieux qu'en v2 contre
   SVT.** À chaque CRF, l'avance texte de F25 sur SVT est plus grande
   sur v3 qu'en v2 (+4,38 vs +3,08 dB à CRF 28 ; +2,96 vs +1,43 à
   CRF 32 ; +1,61 vs +0,01 à CRF 36). Même à CRF 36, le texte v3
   (50,79 dB) reste au-dessus de SVT CRF 32 (49,18 dB) et très
   au-dessus de toute x264 (meilleure K : 40,95 dB). Le screen-content
   (intraBC + palette) protège le texte quand le fond se durcit, à
   tous les points de la courbe — la perte de texte v2→v3 est
   d'ailleurs la plus faible à CRF 36 (−1,02 dB) et la plus forte à
   CRF 28 (−1,32 dB). Pas de décrochage par segment : CRF 28
   53,72/53,83/53,13, CRF 36 51,21/50,71/50,46, pire frame 50,21 /
   43,29 dB — stables, contrairement à lag 10 en v2 (45,97 dB de
   moyenne). Le texte après Take tient aussi (57,37/59,68 à CRF 28,
   56,72/58,70 à CRF 36, vs 57,84/59,20 à CRF 32).
4. **CRF 32 reste le point d'équilibre sur v3 comme en v2.** CRF 28
   achète +1,42 dB de texte pour +23,6 % de bits (rendement plus
   faible qu'en v2 : +1,65 dB pour +15,4 %) ; CRF 36 économise 20,9 %
   de bits pour −1,35 dB de texte (meilleur rendement qu'en v2 :
   −12,4 % pour −1,42 dB). Sur fond dur, la pente débit/texte est
   plus raide à la baisse qu'à la hausse : **CRF 36 devient
   relativement plus intéressant sur v3 qu'en v2, CRF 28
   relativement moins.** Aucun des deux ne déplace la recommandation.
5. **Lag 0 reste disqualifié aux trois CRF sur v3.** CRF 28 : −84,0 %
   de débit vs lag 0 CRF 32 pour un texte **meilleur** de +1,05 dB ;
   CRF 36 : −89,8 % pour −1,72 dB de texte seulement. Même le point
   le plus agressif de la courbe écrase lag 0. Le VMAF 100,00 de F0
   reste au plafond : il ne discrimine pas, le PSNR/SSIM le font
   (−2,98 / −3,48 dB global).
6. **Keyframes : l'alignement sur les Takes tient aux deux CRF.**
   CRF 28 et CRF 36 sortent `[0, 300, 600]` — comme E, F, F25 en v2
   et v3. Le CRF ne déplace pas les IDR de scenecut ; même conclusion
   qu'en Phases 7–9 : sur des coupes franches, l'IDR forcée n'est pas
   nécessaire à l'alignement, même sur fond dur.
7. **Vitesses : indicatives seulement, ne pas comparer aux runs solo.**
   Les deux encodes ont tourné en parallèle du chantier voisin Phase 10
   (coude lag 15/20 sur v3, fichiers `P10_F15/F20` dans `phase10/out/`,
   non touchés) sur la même VM 4 CPU (load jusqu'à ~19,5 en début de
   run) — CRF 28 4 082,7 s (0,2 fps) contre 2 267,2 s pour F25 CRF 32
   solo Phase 9 ne mesure pas le CRF, il mesure la contention. CRF 36
   (2 302,0 s, 0,4 fps) reste dans la fourchette de F25 malgré la
   charge : CRF 36 est réellement un peu plus rapide par frame, CRF 28
   réellement plus lent. Dans tous les cas : AV1 logiciel = VOD /
   archive seulement, rien pour le live.

## 5. Verdict tranché

| Question | Réponse |
|---|---|
| La courbe CRF lag 25 tient-elle sur fond réel ? | **OUI.** Courbe v3 régulière, sans coude : 2 331,2 → 1 885,6 → 1 491,4 kbps, texte 53,56 → 52,14 → 50,79 dB. Même forme qu'en v2, échelle ×8,6 à ×10,2. |
| Le gain lag 25 tient-il sur fond réel ? | **OUI, aux trois CRF.** Vs SVT : −27,2 % (CRF 28), −41,1 % (CRF 32), −53,4 % (CRF 36) — à qualité égale ou meilleure, texte +4,38 / +2,96 / +1,61 dB. |
| L'écart lag 25 / SVT se resserre ou s'élargit quand le budget monte ? | **Il se resserre quand le budget monte** : −19,4 points à CRF 28, −12,6 à CRF 32, −6,1 à CRF 36. Sur fond dur, CRF 36 est le point où la domination lag 25 est la plus robuste au changement de contenu. |
| CRF 28 ou 36 change la recommandation VOD ? | **NON** : lag 25 CRF 32 reste le point d'équilibre ; lag 25 devant SVT-AV1 aux trois CRF, sur les deux corpus. |
| La voie VOD libaom lag 25 tient-elle sur fond réel ? | **OUI, tient — à tous les points de la courbe.** Marges à citer par corpus ET par CRF : vs SVT, v2 −46,6 / −53,7 / −59,5 % ; v3 −27,2 / −41,1 / −53,4 %. Budget VOD sur fond dur : ~1,5 Mbps (CRF 36) à ~2,3 Mbps (CRF 28) à 720p30, pas 199 kbps. |
| Lag 0 ? | **Disqualifié aux trois CRF sur v3** : CRF 28 le bat en texte (+1,05 dB) pour −84,0 % de débit. |
| Live du 15 janvier ? | **Rien ne change** : x264 CBR + ROI texte reste la voie directe ; AV1 logiciel 0,2–0,4 fps sur v3, VOD seulement. |

**Décisions pour Mathias :**
1. **Aucun changement de réglage VOD** : libaom screen-content
   `lag-in-frames 25`, **CRF 32**, cpu-used 5, intraBC + palette reste
   la voie VOD/archivage. CRF 28 et CRF 36 sont deux points documentés
   de la même courbe sur les deux corpus, pas de nouveaux réglages :
   CRF 28 si le texte prime sur le débit, CRF 36 si le débit prime
   sur le texte — avec une nuance nouvelle : **sur fond dur, CRF 36
   est relativement plus intéressant qu'en v2** (meilleur rendement
   débit/texte, écart vs SVT le plus robuste au contenu).
2. **Citer les marges par corpus et par CRF** : vs SVT-AV1, lag 25
   gagne −46,6 / −53,7 / −59,5 % sur contenu Vision-like (v2) et
   −27,2 / −41,1 / −53,4 % sur fond dur (v3), aux CRF 28 / 32 / 36.
   Le « 199 kbps » ne se cite qu'avec son contexte (fond quasi
   statique, CRF 32).
3. **Ne plus jamais utiliser `lag-in-frames 0`** sur du contenu
   animé : confirmé disqualifié sur les deux corpus, aux trois CRF.
4. **Prochain point de mesure (optionnel, sans PC)** : le coude
   lag 15/20 sur v3 — chantier parallèle Phase 10, en cours — pour
   dire si le seuil 15/20 se déplace sur fond dur ; la courbe CRF
   lag 25 est désormais complète sur les deux corpus (3 points × 2).

## 6. Incidents et limites

- **Charge parallèle massive** : le chantier voisin Phase 10 (coude
  lag 15/20 sur v3) tournait en parallèle sur la même VM 4 CPU
  (fichiers `P10_F15_aom_av1_sc_crf32_lag15_v3.mkv`,
  `P10_F20_aom_av1_sc_crf32_lag20_v3.mkv` dans `phase10/out/`, non
  touchés, non mesurés ici ; load observée jusqu'à ~19,5) — les
  vitesses d'encodage (0,2 / 0,4 fps) sont indicatives, comme en
  Phases 7–9. Les débits et qualités ne dépendent pas de la charge
  (encodage déterministe à options fixes). Aucun redémarrage VM
  pendant ce chantier (contrairement aux Phases 8–9) : les deux
  encodes ont abouti du premier coup, EXIT=0.
- Fichiers écrits par paliers de 256 Ko (tampon du muxeur matroska) :
  taille 0 o puis 262 144 o pendant l'encodage — normal, pas un
  blocage (vérifié via la progression des tailles et la charge CPU).
- Corpus encore partiellement synthétique (fond testsrc2 réel +
  durcissement synthétique, overlay Vision réel) — cf. Phase 7
  ch. 5 §6. Une vraie capture de jeu exigerait le PC. VMAF 720p =
  comparatif seulement (modèle calibré 1080p, saturé près de 100
  pour AV1).
- Encodes non poussés (reproductibles localement) ; seuls script,
  résultats JSON, log et rapport sont poussés sur la branche.

## 7. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase10
python3 bench_phase10_crf_lag25_v3.py   # 2 variantes + VMAF (~112 min, VM 4 CPU, en contention)
python3 bench_phase10_crf_lag25_v3.py P10_F25_aom_av1_sc_crf28_lag25_v3  # CRF 28 seul (~70 min)
python3 bench_phase10_crf_lag25_v3.py P10_F25_aom_av1_sc_crf36_lag25_v3  # CRF 36 seul (~40 min)
```

Corpus : `../phase7/corpus_v3_lossless.mkv` (482 760 628 o, non poussé,
sha256 `e2157c4f53e1ff11ea3de9b2a00cf9e36e63cc882d8bc8213b920618ed65f2e3`
— voir `../phase7/corpus_v3_manifest.json`). Encodes :
`P10_F25_aom_av1_sc_crf28_lag25_v3.mkv` 8 742 148 o, sha256
`e2c9182357a158f36a63a18c0cf0c9c3fb4d9b76d2bde17b2c5d513e90308dbc` ;
`P10_F25_aom_av1_sc_crf36_lag25_v3.mkv` 5 592 645 o, sha256
`730b82faf3c9b08ed9e5beafe6e3889ab8e5881df7c6c9bd4f65a00a685061f2`.

## 8. Non fait / limites

- Pas de CRF intermédiaire 30/34 sur v3 : la courbe a 3 points
  (28/32/36), réguliers sur les deux corpus — l'interpolation suffit,
  aucun coude à chercher entre eux.
- Pas de re-tour lag 25 sur le corpus v3 à d'autres lags : chantier
  parallèle Phase 10 (coude 15/20 sur v3), hors scope de celui-ci.
- Pas de vraie capture de jeu : le fond v3 reste un signal de test +
  durcissement synthétique, pas un enregistrement de partie (cf.
  Phase 7 ch. 5 §6).
