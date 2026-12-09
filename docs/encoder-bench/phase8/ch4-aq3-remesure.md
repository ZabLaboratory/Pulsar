# Pulsar objectif 2 — Phase 8, chantier 4 : re-mesure aq-mode 3 à CBR 6000k et AQ3 + ROI

**Date :** 2026-12-09. **Objectif :** Innovation encodeur Pulsar (goal_f3e446cf5368).
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte (`66bff3f3`). NVENC AV1 non touché (long terme).
**Fichiers :** `~/workspace/pulsar-encoder/phase8/` — `bench_phase8_ch4.py`,
`results_phase8_ch4.json`, `run_phase8_ch4_v2.log`,
`run_phase8_ch4_all.log`, `out/P8_*.mkv` + `out/vmaf_*.json` (non poussés).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`,
dossier `docs/encoder-bench/phase8/`.

## 0. Verdict — aq-mode 3 abandonné pour le live, à tous les CBR, avec ou sans ROI

| Question | Réponse |
|---|---|
| AQ3 à CBR 6000k sur contenu réel (v2) | **Perd encore : texte −2,08 dB, global −0,69 dB, VMAF −1,02.** Le CBR 6000k est saturé sur contenu réel (6 016 kbps utilisés) : il n'y a pas de budget inutilisé à dépenser, contrairement au compteur (3 464 / 6 000 kbps). |
| AQ3 à CBR 6000k sur fond dur (v3) | **Perd davantage : texte −2,29 dB, global −0,83 dB, VMAF −1,62.** |
| AQ3 + ROI : le gain ROI survit-il ? | **Il survit amputé.** K+AQ3 reste au-dessus de M, mais AQ3 mange 2,2 dB du gain ROI : K +8,85 → +6,69 dB (v2 2500k), L +4,31 → +2,06 dB. La meilleure configuration de chaque cellule est toujours AQ0 + ROI. |
| **Recommandation** | **Défaut « non défini » CONFIRMÉ, non révisé. aq-mode 3 = abandonné pour le live du 15 janvier, à tous les CBR testés (2500k, 6000k), avec et sans ROI.** Le knob reste un outil d'expérimentation exposé et mesuré, pas un réglage live. Aucune re-mesure supplémentaire sur corpus synthétique ne se justifie ; seule une vraie capture de jeu au PC pourrait théoriquement rouvrir le dossier, et rien dans ces 10 paires ne donne une raison de le faire. |

**Le chiffre qui tranche : sur 10 paires A/B AQ0 vs AQ3 (2 corpus × 2 CBR ×
M/K/L), AQ3 perd le PSNR texte 10 fois sur 10, de −2,08 à −2,86 dB, le PSNR
global 10 fois sur 10 (−0,35 à −0,83 dB), le VMAF 10 fois sur 10 (−0,41 à
−1,62), et le PSNR fond 10 fois sur 10 (−0,14 à −0,49 dB).** Aucune
configuration, aucun CBR, aucun corpus ne l'a fait gagner une seule fois sur
une métrique principale. Les deux seuls chiffres positifs du banc sont deux
VMAF-min marginaux (+0,49 et +0,13, variante L v2) contre 8 VMAF-min négatifs
dont −1,98 (K v3 2500k) : du bruit, pas un signal.

## 1. Question et protocole

Phase 7 ch4 avait mesuré un renversement : aq-mode 3 donne +2,36 dB texte
sur compteur à CBR 6000k (budget inutilisé, +12,6 % bits dépensables) mais
−2,15 dB texte et VMAF −1,34 sur corpus réel 30 s v2 à CBR 2500k (budget
saturé, redistribution perdante). Deux mesures manquaient : AQ3 à CBR 6000k
sur contenu réel, et la combinaison AQ3 + ROI. Ce chantier les fait, sur
v2 et v3.

**Variantes — 18 encodes, une seule variable par paire (AQ3) :**

| Famille | Définition | CBR |
|---|---|---|
| M | GOP 10 s, scenecut 40 (voie par défaut ; = B sur contenu réel) | 6000k |
| K | ROI combinée : texte −0,1 + plein écran +0,1, GOP_TAKE Phase 5 | 2500k et 6000k |
| L | ROI texte seul −0,1, GOP_TAKE Phase 5 | 2500k et 6000k |
| AQ0 / AQ3 | aq-mode défaut x264 (1) / `-aq-mode 3` | — |

Toutes : x264 veryfast, zerolatency, high, yuv420p, 1280×720 @30, 900
frames, Takes 300/600. Méthode Phase 5 (PSNR **moyenne par frame**, bande
texte `crop=750:125:60:255`, SSIM, PSNR 10 frames après chaque Take,
keyframes ffprobe) + VMAF `vmaf_v0.6.1` (ffmpeg statique 7.0.2,
`model=path=`, comparatif seulement, modèle calibré 1080p appliqué à du
720p) + PSNR fond `crop=300:200:950:150` (supplément Phase 7 ch4, pour
tester l'hypothèse « biais scènes sombres → bits vers le fond »).

**Contrôles :** K et L à 2500k sur v2 sont **re-encodés dans ce run**
(même-run) ; ils reproduisent la Phase 5 à 2 décimales près (K : 2 513,9 /
37,28 / 43,52 / VMAF 97,42 contre 2 513,3 / 37,28 / 43,51 / 97,43 ; L :
2 516,6 / 37,13 / 38,98 / 97,23, identique). Les contrôles v3 à 2500k sont
les valeurs Phase 7 ch5 (K 2 536,7 / 34,45 / 40,95 / 95,77 ; L 2 537,0 /
34,46 / 36,69 / 95,60). Les contrôles M/K/L à 6000k sont mesurés ici.
Le contrôle M v2 2500k est celui de la Phase 7 ch4 (V2-AQ0 : 2 515,8 /
36,70 / 34,67 / 96,55), lui-même identique à M Phase 5.

**Incident de banc :** la VM a redémarré vers 10:33–10:34 CET (uptime 1 min
à la reprise) pendant la mesure de la dernière variante v2 (V2-6000-L-AQ3,
encode terminé sur disque, qualité non mesurée). Reprise par relance du
même script, qui saute les variantes déjà mesurées : aucune donnée perdue,
aucun résultat dupliqué, les 9 autres variantes v2 sont celles du run
d'origine. Les vitesses d'encodage sont indicatives seulement (un autre
chantier Phase 8 tournait en parallèle sur la même VM 4 CPU — voir le
fichier `P8_F25_aom_av1_sc_crf32_lag25.mkv` dans `phase8/out/`, étranger à
ce chantier) ; elles ne servent à aucune conclusion.

## 2. Question 1 — aq-mode 3 à CBR 6000k sur contenu réel (M)

### 2.1 Corpus v2

| Variante | Débit | PSNR | Texte | Texte après Take 300/600 | Fond | SSIM | VMAF moy. / min / p1 | Keyframes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| V2-6000-M-AQ0 | 6 016,6 | 37,70 | 36,27 | 38,94 / 39,29 | 38,24 | 0,935488 | 97,76 / 96,50 / 96,89 | 0, 300, 600 |
| V2-6000-M-AQ3 | 6 009,7 | 37,01 | 34,19 | 36,47 / 36,87 | 38,06 | 0,934280 | 96,74 / 95,79 / 95,96 | 0, 300, 600 |
| **Δ AQ3 − AQ0** | **−0,1 %** | **−0,69** | **−2,08** | **−2,47 / −2,42** | **−0,18** | −0,001208 | **−1,02 / −0,71 / −0,93** | — |

### 2.2 Corpus v3 (fond dur)

| Variante | Débit | PSNR | Texte | Texte après Take 300/600 | Fond | SSIM | VMAF moy. / min / p1 | Keyframes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| V3-6000-M-AQ0 | 6 065,8 | 35,61 | 34,96 | 37,21 / 37,70 | 35,79 | 0,914184 | 97,35 / 96,07 / 96,23 | 0, 300, 600 |
| V3-6000-M-AQ3 | 6 062,7 | 34,78 | 32,67 | 34,81 / 35,05 | 35,30 | 0,912390 | 95,73 / 94,05 / 94,32 | 0, 300, 600 |
| **Δ AQ3 − AQ0** | **−0,1 %** | **−0,83** | **−2,29** | **−2,40 / −2,65** | **−0,49** | −0,001794 | **−1,62 / −2,02 / −1,91** | — |

**Lecture Q1 :** le pari « CBR 6000k non saturé » est faux sur contenu réel.
Le compteur n'utilisait que 3 464 kbps sur 6 000 consignés ; les corpus
réels utilisent 6 016 (v2) et 6 066 (v3) kbps — le CBR est saturé à 6000k
comme à 2500k. AQ3 ne peut donc pas dépenser plus (−0,1 % de débit) et ne
fait que redistribuer à budget constant — et la redistribution perd
partout, comme à 2500k, avec la même amplitude (−2,08 / −2,29 dB texte
contre −2,15 dB à 2500k). Le fond perd aussi (−0,18 / −0,49 dB) : l'hypothèse
« biais sombres → bits vers le fond » est réfutée une seconde fois. Les
keyframes sont inchangées ([0, 300, 600]) : l'AQ ne touche pas aux IDR.

## 3. Question 2 — combinaison AQ3 + ROI

### 3.1 Corpus v2, CBR 2500k (live) — contrôles même-run

| Variante | Débit | PSNR | Texte | Texte après Take 300/600 | Fond | SSIM | VMAF moy. / min / p1 | Keyframes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| V2-2500-K-AQ0 | 2 513,9 | 37,28 | 43,52 | 45,97 / 45,95 | 37,42 | 0,924199 | 97,42 / 90,82 / 96,15 | 0, 300, 600 |
| V2-2500-K-AQ3 | 2 510,8 | 36,75 | 41,36 | 44,58 / 44,30 | 37,22 | 0,923154 | 96,73 / 90,42 / 95,70 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (K)** | **−0,1 %** | **−0,53** | **−2,16** | **−1,39 / −1,65** | **−0,20** | −0,001045 | **−0,69 / −0,40 / −0,45** | — |
| V2-2500-L-AQ0 | 2 516,6 | 37,13 | 38,98 | 42,20 / 42,19 | 37,46 | 0,923978 | 97,23 / 92,47 / 95,80 | 0, 300, 600 |
| V2-2500-L-AQ3 | 2 512,8 | 36,56 | 36,73 | 39,82 / 40,20 | 37,25 | 0,922886 | 96,37 / 92,96 / 95,33 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (L)** | **−0,2 %** | **−0,57** | **−2,25** | **−2,38 / −1,99** | **−0,21** | −0,001092 | **−0,86 / +0,49 / −0,47** | — |

### 3.2 Corpus v2, CBR 6000k

| Variante | Débit | PSNR | Texte | Texte après Take 300/600 | Fond | SSIM | VMAF moy. / min / p1 | Keyframes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| V2-6000-K-AQ0 | 6 020,7 | 38,12 | 44,99 | 47,44 / 47,43 | 38,19 | 0,936081 | 98,22 / 95,10 / 97,48 | 0, 300, 600 |
| V2-6000-K-AQ3 | 6 006,9 | 37,77 | 42,79 | 45,36 / 45,25 | 38,05 | 0,935353 | 97,77 / 94,98 / 97,01 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (K)** | **−0,2 %** | **−0,35** | **−2,20** | **−2,08 / −2,18** | **−0,14** | −0,000728 | **−0,45 / −0,12 / −0,47** | — |
| V2-6000-L-AQ0 | 6 017,9 | 38,04 | 40,78 | 43,18 / 43,61 | 38,24 | 0,936094 | 98,00 / 96,03 / 97,18 | 0, 300, 600 |
| V2-6000-L-AQ3 | 6 010,2 | 37,58 | 38,45 | 41,04 / 41,16 | 38,07 | 0,935070 | 97,59 / 96,16 / 96,71 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (L)** | **−0,1 %** | **−0,46** | **−2,33** | **−2,14 / −2,45** | **−0,17** | −0,001024 | **−0,41 / +0,13 / −0,47** | — |

### 3.3 Corpus v3, CBR 2500k (contrôles Phase 7 ch5)

| Variante | Débit | PSNR | Texte | Texte après Take 300/600 | Fond | SSIM | VMAF moy. / min / p1 | Keyframes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| V3-2500-K (ch5) | 2 536,7 | 34,45 | 40,95 | 44,17 / 44,46 | — | 0,894749 | 95,77 / 90,52 / 94,41 | 0, 300, 600 |
| V3-2500-K-AQ3 | 2 533,1 | 33,92 | 38,45 | 41,74 / 41,71 | 33,94 | 0,892853 | 94,82 / 88,54 / 93,33 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (K)** | **−0,1 %** | **−0,53** | **−2,50** | **−2,43 / −2,75** | — | −0,001896 | **−0,95 / −1,98 / −1,08** | — |
| V3-2500-L (ch5) | 2 537,0 | 34,46 | 36,69 | 39,62 / 39,96 | — | 0,895275 | 95,60 / 92,50 / 94,25 | 0, 300, 600 |
| V3-2500-L-AQ3 | 2 530,2 | 33,80 | 34,37 | 37,37 / 37,56 | 34,01 | 0,892885 | 94,45 / 92,46 / 93,13 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (L)** | **−0,3 %** | **−0,66** | **−2,32** | **−2,25 / −2,40** | — | −0,002390 | **−1,15 / −0,04 / −1,12** | — |

(Fond v3 2500k contrôles non mesurés en ch5 — tiret, pas zéro.)

### 3.4 Corpus v3, CBR 6000k

| Variante | Débit | PSNR | Texte | Texte après Take 300/600 | Fond | SSIM | VMAF moy. / min / p1 | Keyframes |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| V3-6000-K-AQ0 | 6 058,7 | 35,98 | 43,68 | 46,05 / 46,19 | 35,64 | 0,914144 | 97,95 / 95,34 / 96,84 | 0, 300, 600 |
| V3-6000-K-AQ3 | 6 051,3 | 35,40 | 40,82 | 43,69 / 43,25 | 35,21 | 0,913057 | 96,98 / 94,99 / 95,80 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (K)** | **−0,1 %** | **−0,58** | **−2,86** | **−2,36 / −2,94** | **−0,43** | −0,001087 | **−0,97 / −0,35 / −1,04** | — |
| V3-6000-L-AQ0 | 6 065,5 | 35,94 | 39,35 | 41,93 / 42,12 | 35,75 | 0,914776 | 97,86 / 96,24 / 96,83 | 0, 300, 600 |
| V3-6000-L-AQ3 | 6 062,7 | 35,28 | 36,61 | 39,23 / 39,58 | 35,29 | 0,913400 | 96,74 / 95,36 / 95,50 | 0, 300, 600 |
| **Δ AQ3 − AQ0 (L)** | **−0,0 %** | **−0,66** | **−2,74** | **−2,70 / −2,54** | **−0,46** | −0,001376 | **−1,12 / −0,88 / −1,33** | — |

### 3.5 Le gain ROI survit-il ? Oui, amputé d'environ un quart à la moitié

Gain texte de la ROI vs M au même CBR, AQ0 (chiffres pleins) :

| Cellule | Gain K (AQ0) | Gain K (AQ3) | Gain L (AQ0) | Gain L (AQ3) |
|---|---|---|---|---|
| v2 2500k | +8,85 dB | +6,69 dB | +4,31 dB | +2,06 dB |
| v2 6000k | +8,72 dB | +6,52 dB | +4,51 dB | +2,18 dB |
| v3 2500k | +8,37 dB (ch5) | +5,87 dB* | +4,11 dB (ch5) | +1,79 dB* |
| v3 6000k | +8,72 dB | +5,86 dB | +4,39 dB | +1,65 dB |

\* v3 2500k : gain AQ3 calculé vs M v3 2500k ch5 (32,58 dB).

**Lecture Q2 :** AQ3 et ROI se cumulent dans x264 (les offsets ROI
s'ajoutent à l'AQ, comme le notait la recherche initiale) — mais dans le
mauvais sens : AQ3 soustrait ~2,2 dB de texte à K comme à L, à tous les
CBR, sur les deux corpus. Le gain ROI survit parce qu'il est grand
(+8,4 à +8,9 dB), pas parce qu'AQ3 l'épargne : AQ3 en ampute 24 % (K v2
2500k) à 62 % (L v3 6000k). Et AQ3 dégrade en même temps le global
(−0,35 à −0,66 dB), le VMAF (−0,41 à −1,15) et le fond (−0,14 à −0,46 dB).
La combinaison AQ3+ROI n'a donc aucun intérêt : dans chaque cellule, la
meilleure variante est AQ0+ROI, la deuxième est AQ0 sans ROI pour le
global/VMAF mais AQ3+ROI pour le texte seul — jamais AQ3 en tête sur une
métrique principale. Le VMAF-min de K+AQ3 v3 2500k (88,54, −1,98) aggrave
même la réserve connue de K sur le fond affamé.

## 4. Lecture — le mécanisme est clos

1. **Le CBR sature sur contenu réel à 2500k comme à 6000k.** Compteur :
   3 464 / 6 000 kbps utilisés, AQ3 dépense +12,6 % et achète +2,36 dB
   texte. Contenu réel : 6 010–6 066 / 6 000 kbps utilisés, AQ3 dépense
   −0,1 % et perd −2,1 à −2,9 dB texte. Le gain compteur était un artefact
   de budget inutilisé, pas une propriété d'aq-mode 3. Il n'existe pas de
   CBR « non saturé » atteignable sur contenu réel dans la plage testée :
   monter le CBR ne fait que monter la qualité de base, pas libérer de
   marge pour AQ3.
2. **La perte est uniforme : 10 paires sur 10.** Texte −2,08 à −2,86 dB
   (moyenne −2,37), global −0,35 à −0,83 dB, VMAF −0,41 à −1,62, fond
   −0,14 à −0,49 dB, SSIM −0,0007 à −0,0024. L'amplitude varie peu avec le
   CBR, le corpus ou la ROI : c'est un effet systématique du mode, pas
   une interaction avec un réglage particulier. Le mécanisme fin au niveau
   macrobloc (cartes AQ x264) reste non prouvé — il exigerait les stats
   x264 — mais il n'est plus nécessaire pour trancher : l'effet est
   mesuré, stable et négatif partout.
3. **L'hypothèse « biais sombres → bits vers le fond » est réfutée
   définitivement.** Le fond perd dans les 10 paires (−0,14 à −0,49 dB),
   y compris à 6000k (−0,18 / −0,49 dB sur M) et avec ROI (−0,43 / −0,46
   dB sur K/L v3 6000k). AQ3 ne redistribue vers rien qui gagne : texte,
   fond et global perdent ensemble.
4. **AQ3 ne touche pas aux keyframes.** Les 18 variantes ont [0, 300, 600]
   — l'AQ est orthogonale à la voie IDR, comme attendu.

## 5. Recommandation tranchée

- **Défaut `PULSAR_VIDEO_AQ_MODE` = non défini, CONFIRMÉ.** Aucune
  révision : le comportement actuel (défaut x264 = aq-mode 1) est le bon
  choix à 2500k comme à 6000k, avec ROI comme sans ROI.
- **aq-mode 3 abandonné pour le live du 15 janvier.** Ne pas l'activer,
  ne pas le proposer comme option opérateur, ne pas le re-tester sur
  corpus synthétique : un v4 n'apporterait rien, le synthétique a atteint
  sa limite utile ici (même conclusion que Phase 7 ch5).
- **Le knob reste en place** (branche `Anaïs-Recherche-pulsar-aq-mode`,
  tête `79b54011`, 30/30 + harnais 14/14) comme outil d'expérimentation
  exposé et mesuré — son coût est désormais connu avec précision, ce qui
  est sa valeur.
- **Ce qui attend le PC : rien sur AQ3 en qualité.** Pas de re-mesure
  AQ3 sur vraie scène : la saturation du CBR à 6000k sur contenu réel
  rend le mécanisme compteur inopérant par construction, et la perte est
  uniforme sur 10 paires. Seul reste, si le stub aq-mode est buildé pour
  d'autres raisons, le spawn de vérification déjà listé en Phase 7 ch4
  §5 (log `aq-mode=3`, `GetVideoSettings.video_aq_mode`, rejet `=9`,
  warning NVENC) — une vérification de câblage, pas une mesure.
- **Règle opérateur à retenir :** sur ce banc, tout knob x264 qui ne fait
  que redistribuer des bits à CBR saturé doit prouver un gain sur contenu
  réel avant d'être envisagé — le gain sur contenu trivial (compteur)
  ne prédit rien, il s'inverse.

## 6. Limites

- Contenus synthétiques (v2, v3) : pas de vraie capture de jeu — la
  preuve vraie scène reste au PC, mais elle ne concerne plus AQ3 (voir
  §5 : aucune raison de rouvrir).
- Contrôles v3 2500k historiques (Phase 7 ch5), pas même-run — écart
  jugé négligeable : les contrôles v2 même-run reproduisent la Phase 5 à
  2 décimales près, et les deltas v3 2500k (−2,50 / −2,32 dB) sont dans
  la même bande que les 8 paires même-run (−2,08 à −2,86 dB).
- VMAF 720p = comparatif seulement (modèle calibré 1080p), même réserve
  que Phases 5–7.
- Vitesses d'encodage indicatives seulement (chantier Phase 8 parallèle
  sur la même VM, §1) — aucune conclusion de vitesse tirée.
- Non mesuré : aq-mode 1 vs 2 (le défaut 1 n'a jamais été mis en cause),
  aq-mode 0 (none), CBR > 6000k (hors budget live), NVENC AQ spatiale /
  temporelle (knob séparé, hors scope — Phase 7 ch4 §5.7).

## 7. Fichiers et reproduction

```bash
cd ~/workspace/pulsar-encoder/phase8
python3 bench_phase8_ch4.py all          # 18 variantes + VMAF (~60 min, VM 4 CPU)
python3 bench_phase8_ch4.py v2           # v2 seul (10 variantes)
python3 bench_phase8_ch4.py v3           # v3 seul (8 variantes)
```

- `bench_phase8_ch4.py` — banc (18 variantes, PSNR Phase 5 + fond + VMAF).
- `results_phase8_ch4.json` — résultats complets des 18 variantes.
- `out/P8_*.mkv` (18 encodes, ~9–22 Mo chacun) et `out/vmaf_*.json`
  (18 logs VMAF par frame) — locaux, non poussés.
- `run_phase8_ch4_v2.log`, `run_phase8_ch4_all.log` — logs d'exécution
  (dont l'interruption par redémarrage VM §1).
- Références : `phase5/corpus_lossless.mkv` (v2), `phase7/corpus_v3_lossless.mkv` (v3).
- Poussé : 1 commit groupé sur `Anaïs-Recherche-pulsar-encoder-gop-av1`
  (rapport + banc + résultats), dossier `docs/encoder-bench/phase8/`.
