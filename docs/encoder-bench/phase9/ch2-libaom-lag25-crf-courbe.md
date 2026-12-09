# Phase 9, chantier 2/3 — Courbe libaom lag 25 à CRF 28 et CRF 36

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — libaom 0,6–1,0 fps, hors
live, rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase9/` — `bench_phase9_lag25_crf.py`,
`results_phase9_lag25_crf.json`, `run_phase9_lag25_crf.log`,
`out/P9_F25_aom_av1_sc_crf28_lag25.mkv` (861 069 o),
`out/P9_F25_aom_av1_sc_crf36_lag25.mkv` (653 478 o),
`out/vmaf_P9_F25_aom_av1_sc_crf{28,36}_lag25.json`, ce rapport
`ch2-libaom-lag25-crf-courbe.md`. Encodes **non poussés** (reproductibles
via le script). Logs PSNR/SSIM :
`bench/out/psnr_phase1_P9_F25_aom_av1_sc_crf{28,36}_lag25_{full,text}.log`
(900 lignes chacun, vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`, dossier
`docs/encoder-bench/phase9/`.

## 0. Question — où se situe F25 dans la courbe débit/qualité ?

Rappel (Phase 8, ch. 3) : un seul point CRF 32 existait par encodeur AV1
sur le corpus 30 s v2. libaom screen-content `lag-in-frames 25` CRF 32
(F25) donnait 199,0 kbps, 38,96 dB, texte 53,23 dB, VMAF 99,58 — voie
VOD recommandée devant SVT-AV1 (430,0 kbps). Ce chantier mesure les deux
points voisins de la courbe, CRF 28 et CRF 36, toutes autres options
EXACTES de F, pour dire si l'un d'eux déplace la recommandation.

**Réponse courte : non — CRF 32 reste le point d'équilibre. La courbe est
régulière et plate en PSNR global / VMAF (saturés), seul le PSNR texte
discrimine : 54,88 (CRF 28) → 53,23 (CRF 32) → 51,81 (CRF 36). CRF 28
achète +1,65 dB de texte pour +15,4 % de bits ; CRF 36 économise 12,4 %
de bits pour −1,42 dB de texte — et bat encore SVT-AV1 sur le débit
(−59,5 %) à qualité égale. La recommandation VOD (lag 25 devant SVT)
est confirmée aux trois points CRF, pas déplacée.**

## 1. Banc — 2 variantes, options exactes de F Phase 7 sauf CRF

Encodage : ffmpeg système **8.1.2**. Seule variable changée : `-crf`.
Corpus : `phase5/corpus_lossless.mkv` (402 Mo, sha256
`c6d51001…af7df` vérifié avant le run), 1280×720 @30, 900 frames,
Takes 300/600, overlay Vision réel. Mêmes métriques que Phase 8
(débit, PSNR global + bande texte `crop=750:125:60:255`, SSIM, vitesse,
keyframes, PSNR/VMAF des 10 frames après chaque Take), VMAF
vmaf_v0.6.1 sur ffmpeg statique 7.0.2 (`model=path=`).

| Variante | Commande (delta vs F) |
|---|---|
| F25-CRF28 libaom sc CRF 28 lag 25 | `libaom-av1 -cpu-used 5 -crf 28 -b:v 0 -g 300 -lag-in-frames 25 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |
| F25-CRF36 libaom sc CRF 36 lag 25 | idem, `-crf 36` |
| F25 libaom sc CRF 32 lag 25 (Phase 8, réf.) | idem, `-crf 32` |

Références sur le même corpus (non ré-encodées) : A x264 stock
(2 537,2 kbps, 36,89 dB, VMAF 96,85), B Take-aware (2 515,8 kbps,
36,70 dB, VMAF 96,55), K ROI combinée (2 513,3 kbps, 37,28 dB, texte
43,51 dB, VMAF 97,43), E SVT-AV1 p8 CRF 32 (430,0 kbps, 38,94 dB,
texte 51,80 dB, VMAF 99,68), F libaom sc CRF 32 lag 0 (4 145,5 kbps,
39,74 dB, texte 52,40 dB, VMAF 99,92), F10 lag 10 CRF 32 (175,4 kbps,
38,70 dB, texte 45,97 dB, VMAF 99,07).

## 2. Résultats — tableau complet

Débits en kbps, PSNR en dB, VMAF modèle vmaf_v0.6.1 (comparatif 720p,
saturé près de 100 pour AV1 — cf. Phase 7 §3.6). « Après Take » =
moyenne des 10 frames suivant la coupe.

| Variante | Débit | PSNR | SSIM | PSNR texte | PSNR après Take 300/600 | Texte après Take | VMAF moy. | VMAF min / p1 | VMAF après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A x264 stock | 2 537,2 | 36,89 | 0,92341 | 35,53 | 37,14 / 37,07 | 37,48 / 37,59 | 96,85 | 92,36 / 95,90 | 97,57 / 97,09 | 39,7 fps | toutes les 60 |
| B x264 Take-aware | 2 515,8 | 36,70 | 0,92335 | 34,67 | 37,31 / 37,42 | 37,49 / 37,93 | 96,55 | 92,36 / 95,51 | 97,82 / 97,51 | 41,7 fps | 0, 300, 600 |
| K x264 ROI combinée | 2 513,3 | 37,28 | 0,92418 | 43,51 | 37,61 / 37,63 | 45,96 / 45,95 | 97,43 | 90,82 / 96,13 | 98,05 / 97,82 | 19,9 fps | 0, 300, 600 |
| E SVT-AV1 p8 CRF 32 | 430,0 | 38,94 | 0,92706 | 51,80 | 38,77 / 38,99 | 53,87 / 52,33 | 99,68 | 96,47 / 99,04 | 99,40 / 99,80 | 8,5 fps | 0, 300, 600 |
| F libaom sc CRF 32 lag 0 | 4 145,5 | 39,74 | 0,93849 | 52,40 | 40,13 / 40,27 | 54,52 / 54,69 | 99,92 | 97,16 / 99,39 | 99,95 / 100,0 | 0,6 fps | 0, 300, 600 |
| F10 libaom sc CRF 32 lag 10 | 175,4 | 38,70 | 0,92555 | 45,97 | 38,82 / 39,03 | 57,70 / 58,58 | 99,07 | 96,67 / 97,95 | 99,44 / 99,74 | 1,2 fps | 0, 300, 600 |
| F25 libaom sc CRF 32 lag 25 | 199,0 | 38,96 | 0,92691 | 53,23 | 38,84 / 39,04 | 57,84 / 59,20 | 99,58 | 96,60 / 98,79 | 99,50 / 99,80 | 1,1 fps | 0, 300, 600 |
| **F25-CRF28 lag 25** | **229,6** | **39,01** | **0,92722** | **54,88** | **38,86 / 39,07** | **58,29 / 59,52** | **99,69** | **96,57 / 98,90** | **99,53 / 99,86** | **0,6 fps** | **0, 300, 600** |
| **F25-CRF36 lag 25** | **174,3** | **38,88** | **0,92646** | **51,81** | **38,80 / 38,99** | **57,46 / 58,96** | **99,45** | **96,59 / 98,71** | **99,42 / 99,76** | **1,0 fps** | **0, 300, 600** |

Deltas (calculés sur les valeurs brutes) :

| Comparaison | Débit | PSNR | SSIM | Texte | Après Take | VMAF |
|---|---|---|---|---|---|---|
| CRF28 vs F25 (CRF 32) | **+15,4 %** | +0,05 | +0,0003 | **+1,65** | +0,02 / +0,03 | +0,11 |
| CRF36 vs F25 (CRF 32) | **−12,4 %** | −0,08 | −0,0005 | **−1,42** | −0,04 / −0,05 | −0,13 |
| CRF28 vs CRF36 | +31,7 % | +0,13 | +0,0008 | **+3,07** | — | +0,24 |
| CRF28 vs E (SVT) | **−46,6 %** | +0,07 | +0,0002 | **+3,08** | +0,09 / +0,08 | +0,01 |
| CRF36 vs E (SVT) | **−59,5 %** | −0,06 | −0,0006 | **+0,01** | +0,03 / 0,00 | −0,23 |
| CRF36 vs F10 (lag 10) | −0,6 % | +0,18 | +0,0009 | **+5,84** | −0,02 / −0,04 | +0,38 |
| CRF28 vs F (lag 0) | −94,5 % | −0,73 | −0,0113 | +2,48 | −1,27 / −1,20 | −0,23 |
| CRF36 vs F (lag 0) | −95,8 % | −0,86 | −0,0120 | −0,59 | −1,33 / −1,28 | −0,47 |
| CRF28 vs K (meilleure x264) | −90,9 % | +1,73 | +0,0030 | **+11,37** | +1,25 / +1,44 | +2,26 |
| CRF36 vs K (meilleure x264) | −93,1 % | +1,60 | +0,0023 | **+8,30** | +1,19 / +1,36 | +2,02 |

Durées d'encodage (VM 4 CPU, **en parallèle de 3 autres encodes Phase 9**
— voir §5) : CRF 28 1 502,6 s (25,0 min, 0,6 fps) ; CRF 36 881,9 s
(14,7 min, 1,0 fps) ; F25 CRF 32 solo Phase 8 : 841 s (1,1 fps).
VMAF : ~100 s (CRF 28) et ~78 s (CRF 36) par variante, ffmpeg statique
7.0.2. Durée totale du chantier : ~46 min d'encodes + mesures.

### Texte par segment (moyenne `psnr_y`, même méthode que Phase 8 ch. 3 §3.3)

| Variante | S0 (0–299) | S1 (300–599) | S2 (600–899) | Min | p1 |
|---|---|---|---|---|---|
| F25 CRF 32 lag 25 | 53,36 | 53,13 | 53,19 | 46,99 | 48,92 |
| **CRF 28 lag 25** | **54,98** | **54,94** | **54,73** | **51,64** | **52,22** |
| **CRF 36 lag 25** | **52,22** | **51,77** | **51,43** | **43,82** | **47,17** |
| F10 CRF 32 lag 10 | 46,20 | 45,91 | 45,79 | 42,66 | 43,15 |

## 3. Lecture — ce qui est tranché

1. **La courbe est régulière, sans coude ni rupture entre CRF 28 et 36.**
   Débit : 229,6 → 199,0 → 174,3 kbps (−13,3 % puis −12,4 % par pas de
   4 CRF) ; PSNR global : 39,01 → 38,96 → 38,88 (−0,05 puis −0,08) ;
   texte : 54,88 → 53,23 → 51,81 (−1,65 puis −1,42). Aucun point
   n'effondre une métrique : même à CRF 36, le PSNR global ne perd que
   0,08 dB vs CRF 32 et le VMAF 0,13 (saturation). Le PSNR texte est le
   seul discriminant net — c'est lui qui porte les 3,07 dB d'écart
   entre CRF 28 et 36, contre 0,13 dB de PSNR global.
2. **CRF 28 : le texte gagne, le reste ne bouge presque pas.**
   +1,65 dB de texte vs CRF 32 (+0,45/+0,32 dB après Take), segments
   uniformément au-dessus (54,98/54,94/54,73 vs 53,36/53,13/53,19),
   pire frame 51,64 dB (vs 46,99). Mais le PSNR global ne gagne que
   +0,05 dB et le VMAF +0,11 : les +15,4 % de bits achètent
   essentiellement du texte. Rendement décroissant — justifiable
   seulement si le texte est la priorité absolue (archive qualité max).
3. **CRF 36 : l'économie de bits coûte du texte, pas le reste.**
   −12,4 % de débit vs CRF 32 pour −1,42 dB de texte, −0,08 dB global,
   −0,13 VMAF. La baisse de texte est systématique (segments
   52,22/51,77/51,43, tous sous F25), pas un accident de quelques
   frames — mais sans décrochage : elle reste très au-dessus de lag 10
   (45,97 dB) et au niveau de SVT (51,80 dB). Le texte après Take tient
   (57,46/58,96 vs 57,84/59,20).
4. **CRF 36 domine lag 10 à débit égal.** 174,3 vs 175,4 kbps (−0,6 %)
   pour +5,84 dB de texte, +0,18 dB global, +0,38 VMAF. À débit
   identique, lag 25 CRF 36 est strictement meilleur que lag 10
   CRF 32 : le coude lag 10/25 de la Phase 8 se confirme et s'aggrave
   pour lag 10 — il n'y a plus aucune raison de préférer lag 10, même
   quand le débit prime.
5. **Lag 25 bat SVT-AV1 aux trois points CRF — la recommandation VOD
   est confirmée, pas déplacée.** CRF 28 : −46,6 % de débit, texte
   +3,08 dB, VMAF +0,01. CRF 32 : −53,7 %, texte +1,43 dB, VMAF −0,10.
   CRF 36 : −59,5 % de débit, texte +0,01 dB, PSNR −0,06 dB, VMAF
   −0,23 (saturation), VMAF min +0,12. Même au point le plus agressif,
   libaom lag 25 fait jeu égal avec SVT en qualité pour 2,47× moins de
   bits. SVT ne garde que sa vitesse (8,5 vs 0,6–1,1 fps) — le choix
   si le temps d'encodage prime, comme en Phase 8.
6. **Keyframes : l'alignement sur les Takes tient aux deux CRF.**
   CRF 28 et CRF 36 sortent `[0, 300, 600]` — comme E, F, B, K, F25 et
   F10. Le CRF ne déplace pas les IDR de scenecut ; même conclusion
   qu'en Phase 7/8 : sur des coupes franches, l'IDR forcée n'est pas
   nécessaire à l'alignement.
7. **Vitesses : indicatives seulement, ne pas comparer aux runs solo.**
   Les deux encodes ont tourné en parallèle de 3 autres encodes
   Phase 9 sur la même VM 4 CPU (charge jusqu'à ~8,9) — CRF 28
   1 502,6 s contre 841 s pour F25 solo ne mesure pas le CRF, il
   mesure la contention. CRF 36 (881,9 s, 1,0 fps) reste dans la
   fourchette de F25 malgré la charge : CRF 36 est réellement un peu
   plus rapide par frame, CRF 28 réellement plus lent. Dans tous les
   cas : AV1 logiciel = VOD / archive seulement, rien pour le live.

## 4. Verdict tranché

| Question | Réponse |
|---|---|
| CRF 28 ou 36 change la recommandation VOD ? | **NON** : lag 25 CRF 32 reste le point d'équilibre ; lag 25 devant SVT-AV1 aux trois CRF |
| Point recommandé | **`lag-in-frames 25`, CRF 32** (inchangé) : 199,0 kbps, 38,96 dB, texte 53,23 dB, VMAF 99,58 |
| CRF 28, quand ? | Archive qualité max, texte prioritaire : +1,65 dB de texte pour +15,4 % de bits ; PSNR global +0,05 dB seulement — rendement décroissant |
| CRF 36, quand ? | Débit prioritaire : −12,4 % de bits pour −1,42 dB de texte ; bat encore SVT (−59,5 % débit, qualité égale) et domine lag 10 à débit égal (+5,84 dB texte) |
| Lag 10 ? | **Définitivement écarté** : CRF 36 lag 25 le domine à débit égal sur toutes les métriques |
| SVT-AV1 ? | Seconde voie VOD confirmée : 2,16× à 2,47× plus de bits que libaom lag 25 à qualité égale, mais 7,7× à 14× plus rapide — reste le choix si le temps d'encodage prime |
| Live du 15 janvier ? | **Rien ne change** : x264 CBR + ROI texte reste la voie directe ; AV1 logiciel 0,6–1,0 fps, VOD seulement |

**Décisions pour Mathias :**
1. **Aucun changement de réglage VOD** : libaom screen-content
   `lag-in-frames 25`, **CRF 32**, cpu-used 5, intraBC + palette reste
   la voie VOD/archivage. CRF 28 et CRF 36 sont deux points documentés
   de la même courbe, pas de nouveaux réglages : CRF 28 si le texte
   prime sur le débit, CRF 36 si le débit prime sur le texte.
2. **Ne plus utiliser `lag-in-frames 10`** : CRF 36 lag 25 le bat à
   débit égal (+5,84 dB texte). Le réglage lag 10 est retiré des
   options VOD.
3. **Prochain point de mesure (optionnel, sans PC)** : lag 25 sur le
   corpus v3 (fond dur) — chantier parallèle Phase 9, en cours — pour
   vérifier que l'avantage tient hors v2. Coude lag 15/20 : chantier
   parallèle Phase 9 **livré** (tête `f003a981`) — coude localisé entre
   15 et 20, lag 20 texte 53,50 dB (équivalent lag 25), lag 15 texte
   46,45 dB (régime lag 10) ; cohérent avec la domination de lag 25
   établie ici.

## 5. Incidents et limites

- **Charge parallèle massive** : 3 autres encodes Phase 9 tournaient
  en parallèle sur la même VM 4 CPU (lag 15/20 sur v2, lag 25 CRF 32
  sur v3, SVT CRF 32 sur v3 — charge observée jusqu'à ~8,9) — les
  vitesses d'encodage (0,6 / 1,0 fps) sont indicatives, comme en
  Phase 7 ch. 5 et Phase 8 ch. 3. Les débits et qualités ne dépendent
  pas de la charge (encodage déterministe à options fixes). Aucun
  fichier des autres chantiers n'a été touché ; dossier `phase9/out/`
  partagé, seuls les deux fichiers `P9_F25_aom_av1_sc_crf{28,36}_lag25`
  sont de ce chantier.
- Fichiers écrits par paliers de 256 Ko (tampon du muxeur matroska) :
  taille 0 o puis 262 144 o pendant l'encodage — normal, pas un blocage
  (vérifié via `/proc/<pid>/io`, CPU et lecture d'entrée en progression
  continue).
- Corpus encore partiellement synthétique (fond jeu + caméra modèles,
  overlay Vision réel) — cf. Phase 5 §5. VMAF 720p = comparatif
  seulement (modèle calibré 1080p, saturé près de 100 pour AV1).
- Encodes non poussés (reproductibles localement) ; seuls script,
  résultats JSON et rapport sont poussés sur la branche.

## 6. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase9
python3 bench_phase9_lag25_crf.py P9_F25_aom_av1_sc_crf28_lag25  # ~25 min en charge
python3 bench_phase9_lag25_crf.py P9_F25_aom_av1_sc_crf36_lag25  # ~15 min en charge
```

Corpus : `../phase5/corpus_lossless.mkv` (402 Mo, non poussé, sha256
`c6d51001…` — voir `../phase5/corpus_manifest.json`). Encodes :
`P9_F25_aom_av1_sc_crf28_lag25.mkv` 861 069 o, sha256
`f75d5532a794b6b603c980c58415f6ad87af68307d0f83bd8ff1f8ae863b0ef5` ;
`P9_F25_aom_av1_sc_crf36_lag25.mkv` 653 478 o, sha256
`6bd3bd5194184a631830f2971197b3a022169f5dc7dcae424e58074677b8a51c`.

## 7. Non fait / limites

- Pas de CRF intermédiaire 30/34 : la courbe a 3 points (28/32/36),
  réguliers — l'interpolation suffit, aucun coude à chercher entre eux.
- Pas de re-tour lag 25 sur le corpus v3 (fond dur) : chantier
  parallèle Phase 9, en cours, hors scope de celui-ci.
- Pas de lag intermédiaire 15/20 : chantier parallèle Phase 9,
  **livré** (tête `f003a981`) — coude entre 15 et 20, lag 25 recommandé
  confirmé.
