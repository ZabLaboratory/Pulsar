# Phase 7, chantier 5 — Corpus v3 à fond réel

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. NVENC AV1 non touché (projet long terme, décision
Mathias 2026-12-09).
**Fichiers :** `~/workspace/pulsar-encoder/phase7/` — `bench_phase7_corpus_v3.py`,
`measure_vmaf_v3.py`, `results_phase7_corpus_v3.json`, `results_vmaf_v3.json`,
`corpus_v3_stats.json`, `corpus_v3_manifest.json` (sha256 de la référence et des
encodes), `corpus_v3_lossless.mkv` (483 Mo, **non poussé**),
`out/P7V3_*.mkv` (~9 Mo chacun, **non poussés**),
`sample_v3_frame_0000/0300/0600.png`.
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1` (tête avant push :
`fb0eebf4`), dossier `docs/encoder-bench/phase7/`.

## 0. Verdict — les gains ROI et l'alignement scenecut tiennent sur fond dur

| Question (SYNTHESE-OBJECTIF-2.md §8, item 7) | Réponse sur v3 |
|---|---|
| ROI combinée K : +8,84 dB texte sur v2 | **+8,37 dB vs B** (40,95 vs 32,58) ; texte après Take **+9,1 dB** ; VMAF +0,90 ; débit −0,01 %. **Tient.** |
| ROI texte seule L : +4,31 dB sur v2 | **+4,11 dB vs B** (36,69 vs 32,58) ; texte après Take +4,6 dB ; VMAF +0,73 ; débit +0,00 %. **Tient.** |
| Scenecut M = B, keyframes 0, 300, 600 | **M = B à 2 décimales près sur toutes les métriques**, keyframes **[0, 300, 600]**. **Tient.** |
| Take-aware B : gain débit −0,84 % sur v2 | **−0,00 %** (2 536,9 vs 2 537,0 kbps) ; PSNR −0,10 dB, VMAF −0,17 vs A. Le gain débit, déjà évaporé en v2, est nul en v3. |
| Fond v3 plus dur que v2 ? | **Oui, nettement** : 22,37 % de pixels changés (v2 : 5,18 %, ×4,3) ; 4 432 kbps à CRF 23 3 s (v2 : 1 294, ×3,4) ; PSNR A 34,15 dB (v2 : 36,89, −2,74 dB) ; SSIM 0,894 (v2 : 0,923). |

La hiérarchie VMAF est la même sur v2 et v3 (K > L > A > B = M). La seule
réserve qui se confirme est celle de la Phase 5 : K a le VMAF min le plus bas
(90,52 ; v2 : 90,82) — le fond affamé par la ROI +0,1 dégrade le pire frame ;
son p1 reste le meilleur (94,41). L, elle, a le meilleur VMAF min de toutes
les variantes v3 (92,50).

## 1. Corpus v3 — construction et sources étiquetées

**Format :** 1280×720 @30 fps, 900 frames, 30 s, 2 Takes (frames 300 et 600,
soit 10 s et 20 s). Référence lossless `corpus_v3_lossless.mkv` (libx264 CRF 0
ultrafast, yuv420p, 482 760 628 o, sha256 `e2157c4f…`, voir
`corpus_v3_manifest.json`). Générateur déterministe
`bench_phase7_corpus_v3.py` (seed fixe ; reconstruction :
`python3 bench_phase7_corpus_v3.py`, ~10 min de génération + ~15 min
d'encodes + qualité + ~6 min de VMAF sur cette VM, avec le chantier 3 AV1 en
parallèle — voir §5 pour la contention CPU).

**Couches — chaque source est étiquetée RÉEL ou SYNTHÉTIQUE, aucune frame
synthétique n'est présentée comme réelle :**

| Couche | Source | Détail |
|---|---|---|
| Fond testsrc2 | **RÉEL — signal de test broadcast standard** | Source lavfi ffmpeg `testsrc2`, 30 s continues (mires couleur, cercle mobile, damier haute fréquence, ligne diagonale balayante, timecode). Aux Takes : miroir horizontal + canaux BGR (S1), miroir vertical + R↔G (S2) |
| Grain + unités + bandes | **SYNTHÉTIQUE** | Grain σ=8 (v2 : σ=4), 12 unités mobiles, bandes sinusoïdales animées — repris de v2 |
| Caméra PiP 320×180 | **SYNTHÉTIQUE (stand-in, pas une vraie webcam)** | Identique v2, bas-droite (S0/S2), bas-gauche (S1) |
| Overlay compteur Vision | **RÉEL — vraies frames Solar/Vision** | Bande 750×125 (x=60, y=255) extraite telle quelle des 60 vraies frames `frames-60` du goal (`~/workspace/goals/banc-de-test-isol-solar-vision-zabrender/files/bench/linux-port/frames/frames-60/0001..0060.png` — md5 identique au chemin v2). Une vraie frame par 15 frames de corpus (compteur +2/s, cycle complet 0001→0060 sur les 30 s, sans rupture de boucle). Vérifié visuellement (`sample_v3_frame_0300.png` : `0021/0512`, zéros de tête intacts) |
| Titres + ticker | **SYNTHÉTIQUE** | PIL / DejaVu Sans Bold ; titres MAP 1/2/3, ticker `SCORE 12 — 9` défilant, identiques v2 |

**Segments :** S0 frames 0–299 (testsrc2 tel quel, caméra bas-droite) ;
S1 300–599 (miroir H + BGR, caméra bas-gauche, titre `TAKE 1`) ;
S2 600–899 (miroir V + R↔G, caméra bas-droite, titre `TAKE 2`).
**Takes francs :** fond miroir/permuté + coin caméra + titre.

**Mouvement mesuré (pixels changés entre frames consécutives, |Δ|>12) :**
moyenne **22,37 %**, médiane 22,11 % (seuil 30 : 6,42 %) ; par segment 21,87 /
22,32 / 22,91 % ; **aux Takes : 88,63 % / 88,70 %**. Contre 5,18 % sur v2
(88,72 % / 88,79 % aux Takes) : **×4,3 de mouvement en régime**, coupes
aussi franches. Dureté spatiale (échantillons frames 0/300/600) : gradient
moyen 6,19 / 6,04 / 6,63 (v2 : 5,31 sur la frame 0000), laplacien moyen
20,79 / 19,95 / 21,94 (v2 : 17,47).

**Dureté en bits (même sonde partout : 3 s, veryfast CRF 23) :**

| Contenu sondé | Débit CRF 23 3 s |
|---|---|
| Corpus v2 (3 premières s) | 1 294 kbps |
| testsrc2 seul | 2 691 kbps (×2,1 vs v2) |
| **Corpus v3 (3 premières s)** | **4 432 kbps (×3,4 vs v2, ×1,6 vs testsrc2 seul)** |

**Choix du fond — ce qui a été sondé et écarté :** aucune capture de jeu
réelle n'existe dans le workspace (cherché : seuls des clips avatar et
l'assemblage `VIDEO-SOLAR-VISION-20-20.mp4`, 8,5 s à 12 ips — inutilisable
comme fond 30 s) ; une vraie capture de jeu exige le PC, ce n'est pas
faisable ici. `testsrc2` seul (2 691 kbps) est plus dur que v2 en bits mais
presque plat spatialement (gradient moyen 1,10, laplacien 3,82 — des barres
de couleur pleines) et à peine plus mobile (5,98 % de pixels changés) :
**seul, il n'aurait pas été « nettement moins trivial » sur tous les axes.**
`mandelbrot` (3 447 kbps, 10,98 %, gradient 6,31) est un zoom fractal sans
rapport avec un live. `life` (37 715 kbps, gradient 30,38) est du bruit
quasi aléatoire — un contenu irréaliste, tout serait de la bouillie à
CBR 2500k. Le composite retenu — testsrc2 comme couche de base réelle +
grain σ=8 + unités + bandes — est plus dur que v2 sur **chaque** axe mesuré
(mouvement ×4,3, bits ×3,4, gradient et laplacien supérieurs) tout en
restant un contenu structuré, pas du bruit.

## 2. Banc — 5 variantes, 30 s

Toutes : x264 CBR 2500k, profile high, yuv420p, 30 fps, 900 frames,
**options EXACTES de la Phase 5** (même `BASE`, même `GOP_TAKE`, même
géométrie ROI `crop=750:125:60:255`, ROI x=60 y=255 w=750 h=125).
A stock : veryfast, zerolatency, GOP 2 s (g60), scenecut 40, maxrate/bufsize
2500k. B Take-aware : veryfast, GOP 10 s (g300), scenecut 0, IDR forcées
n=300,600. M GOP10 sc40 : veryfast, g300, scenecut 40, sans forçage. K ROI
combinée : B + `addroi` texte −0,1 + `addroi` plein écran +0,1. L ROI texte
seul : B + `addroi` texte −0,1. H (VBV 4000k) et J (medium) **non repris** :
abandonnés en Phase 5 (gains évaporés). Métriques : débit (taille/30 s),
PSNR global + bande texte (moyenne par frame), SSIM, vitesse d'encodage,
keyframes (ffprobe), PSNR des 10 frames après chaque Take, VMAF (§4).

| Variante | Débit | PSNR | SSIM | PSNR texte | PSNR après Take 300/600 | Texte après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|
| A stock | 2537,0 | 34,15 | 0,89437 | 33,29 | 35,10 / 34,01 | 35,03 / 35,23 | 12,9 fps* | 0,60,…,840 (×15) |
| B Take-aware | 2536,9 | 34,05 | 0,89430 | 32,58 | 35,13 / 34,61 | 35,08 / 35,30 | 24,6 fps* | **0, 300, 600** |
| M GOP10 sc40 | 2536,9 | 34,05 | 0,89430 | 32,58 | 35,13 / 34,61 | 35,08 / 35,30 | 24,8 fps* | **0, 300, 600** |
| K ROI combinée | 2536,7 | 34,45 | 0,89475 | **40,95** | 35,37 / 34,82 | **44,17 / 44,46** | 26,4 fps* | **0, 300, 600** |
| L ROI texte seul | 2537,0 | 34,46 | 0,89528 | 36,69 | 35,38 / 34,84 | 39,62 / 39,96 | 25,9 fps* | **0, 300, 600** |

Débits en kbps, PSNR en dB. Fichiers bruts : `results_phase7_corpus_v3.json`.
\* Vitesses indicatives seulement : le chantier 3 (AV1 logiciel, libaom)
tournait en parallèle sur la même VM 4 CPU (charge moyenne ~10 pendant le
banc) ; A (12,9 fps) a subi la pire contention, les suivantes ~25 fps.
Ne pas comparer ces vitesses à celles de la Phase 5 (39,7 fps pour A,
sans contention) — le contenu v3 est aussi intrinsèquement plus lent à
encoder (×4,3 de pixels changés), les deux effets sont mélangés.

## 3. Lecture — ce qui tient, ce qui tombe

1. **M = B : le scenecut aligne encore les IDR sur les coupes franches.**
   M et B sont identiques à 2 décimales près (débit, PSNR, SSIM, texte,
   après-Take, VMAF) et partagent les keyframes `[0, 300, 600]` — comme en
   v2, malgré un fond ×4,3 plus mobile. La conclusion Phase 5 tient sur
   fond dur. L'IDR forcée reste une garantie (coupe sans changement de
   pixels, fondu), pas la voie principale.
2. **La ROI combinée tient : K +8,37 dB texte vs B** (40,95 vs 32,58),
   contre +8,84 dB en v2 — soit −0,47 dB de gain sur un fond beaucoup plus
   dur. Texte après Take +9,09 / +9,16 dB (v2 : +8,47 / +8,02) : le gain
   après Take a même **grandi**. PSNR global +0,40 dB, VMAF +0,90 vs B
   (v2 : +0,88), débit −0,01 %. Toujours gratuit en bits.
3. **La ROI texte seule tient : L +4,11 dB vs B** (36,69 vs 32,58),
   contre +4,31 dB en v2 (−0,20 dB). Texte après Take +4,54 / +4,66 dB
   (v2 : +4,71 / +4,26). VMAF +0,73 vs B (v2 : +0,68), débit +0,00 %.
   Quasi gratuite, comme en v2.
4. **Le Take-aware ne gagne plus rien en débit : B vs A −0,00 %**
   (2 536,9 vs 2 537,0 kbps), contre −0,84 % en v2 et −6,3 % sur le
   corpus compteur. PSNR −0,10 dB, VMAF −0,17 vs A (v2 : −0,19 dB,
   −0,30). Ce qui reste, comme en v2 : keyframes exactement sur les Takes
   (seek, segmentation) + qualité après Take légèrement meilleure (PSNR
   +0,03 / +0,60 dB, VMAF +0,24 / +0,25).
5. **Le contenu v3 est ~2,7 dB plus dur que v2** (PSNR A 34,15 vs 36,89 ;
   SSIM 0,894 vs 0,923 ; texte A 33,29 vs 35,53). Le CBR 2500k est saturé
   sur les deux corpus (2 537 kbps mesurés ≈ consigne) : la comparaison
   v2/v3 se fait à budget égal, donc à qualité — c'est exactement le
   régime du live.
6. **Réserve K sur le fond affamé, confirmée :** K a le VMAF min le plus
   bas (90,52 ; v2 : 90,82) et le VMAF p1 le meilleur (94,41). Sur fond
   dur, voler des bits au fond coûte un peu plus au pire frame — mais le
   p1 de K vs A passe de +0,23 (v2) à **+1,74** (v3) : la redistribution
   aide davantage les frames faibles. L a le meilleur VMAF min de toutes
   les variantes v3 (92,50, devant A/B/M à 92,26).

## 4. VMAF — installé : OUI (localement, ici)

**Statut : VMAF mesuré sur les 5 variantes, modèle vmaf_v0.6.1, 900 frames
chacune.** Même installation que la Phase 5 (ffmpeg statique 7.0.2
johnvansickle.com, `phase5/ffmpeg-7.0.2-amd64-static/`, option
`model=path=`). Vitesse VMAF ici : ~11–12 fps (75–82 s par variante,
`n_threads=4`, avec contention du chantier 3). Script :
`measure_vmaf_v3.py`. Logs par frame : `out/vmaf_P7V3_<variante>.json`.

| Variante | VMAF moy. | VMAF min | VMAF p1 | VMAF après Take 300/600 |
|---|---|---|---|---|
| A stock | 95,04 | 92,26 | 92,67 | 97,08 / 96,79 |
| B Take-aware | 94,87 | 92,26 | 93,50 | 97,32 / 97,04 |
| M GOP10 sc40 | 94,87 | 92,26 | 93,50 | 97,32 / 97,04 |
| K ROI combinée | **95,77** | 90,52 | **94,41** | 97,12 / **97,65** |
| L ROI texte seul | 95,60 | **92,50** | 94,25 | 97,08 / 97,52 |

**Lecture VMAF :** scores 94,9–95,8 (v2 : 96,5–97,4) — l'échelle entière
descend de ~1,7 point parce que le contenu est plus dur ; le modèle est
calibré 1080p HDTV 3H, appliqué à du 720p : **indication comparative
entre variantes, pas note absolue**. Le classement confirme le classement
PSNR (K > L > A > B = M). Nuance vs v2 : B/M/H sont en dessous de A en
VMAF global (−0,17, v2 : −0,30) mais au-dessus juste après les Takes
(+0,24/+0,25, v2 : +0,25/+0,42) — même arbitrage. Autre nuance : K n'est
plus au-dessus de B après le Take 300 en VMAF (97,12 vs 97,32, −0,20)
alors qu'elle l'était en v2 (+0,23) ; elle reste au-dessus après le Take
600 (+0,61). Le gain VMAF global de K (+0,90) vient du reste de la
séquence, pas des 10 frames après Take.

## 5. Comparaison v2 vs v3 — tableau consolidé

| Métrique | v2 (Phase 5) | v3 (ce chantier) | Δ |
|---|---|---|---|
| Fond | « jeu » synthétique (dégradé + bandes + 12 unités + grain σ=4) | testsrc2 réel 30 s + grain σ=8 + 12 unités + bandes | — |
| Pixels changés thr12, moyenne | 5,18 % | **22,37 %** | ×4,3 |
| Pixels changés thr30, moyenne | 2,26 % | **6,42 %** | ×2,8 |
| Pixels changés aux Takes | 88,72 % / 88,79 % | 88,63 % / 88,70 % | ≈ |
| Dureté CRF 23 3 s | 1 294 kbps | **4 432 kbps** | ×3,4 |
| Gradient / laplacien (frame 0000) | 5,31 / 17,47 | 6,19 / 20,79 (frame 0000) | +17 % / +19 % |
| PSNR A / SSIM A | 36,89 dB / 0,92341 | 34,15 dB / 0,89437 | −2,74 dB / −0,029 |
| Texte A | 35,53 dB | 33,29 dB | −2,24 dB |
| VMAF A | 96,85 | 95,04 | −1,81 |
| K texte vs B | +8,84 dB | **+8,37 dB** | −0,47 dB |
| K texte après Take vs B | +8,47 / +8,02 dB | **+9,09 / +9,16 dB** | +0,62 / +1,14 dB |
| K VMAF vs B / débit vs B | +0,88 / −0,1 % | **+0,90 / −0,0 %** | ≈ |
| K VMAF min / p1 | 90,82 / 96,13 | 90,52 / 94,41 | −0,30 / −1,72 (échelle −1,7) |
| L texte vs B | +4,31 dB | **+4,11 dB** | −0,20 dB |
| L VMAF vs B / débit vs B | +0,68 / +0,03 % | **+0,73 / +0,00 %** | ≈ |
| M vs B | identiques, kf [0, 300, 600] | identiques, kf [0, 300, 600] | = |
| B débit vs A | −0,84 % | **−0,00 %** | gain nul |

## 6. Bloqué / non fait

- **Pas de mesure NVENC / QSV / zéro-copie / latence Take** : pas de GPU
  sur cette VM. PC ce soir (check-list phase 2/4, 11 encodes NVENC H.264
  p5 ll + VMAF + latence Take p95).
- **Pas de vraie capture de jeu** : le fond v3 reste un signal de test +
  durcissement synthétique, pas un enregistrement de partie. Une vraie
  capture exigerait le PC. Le corpus v3 est le fond le plus dur
  constructible ici — mais il ne prouve pas le comportement sur une
  vraie scène de jeu (textures 3D, caméra 3D, HUD dense). La preuve
  vraie scène reste au PC (§7 de la synthèse).
- **Vitesses d'encodage non comparables à la Phase 5** : contention CPU
  avec le chantier 3 AV1 en parallèle (charge ~10 sur 4 CPU) ; les fps
  v3 sont des bornes basses, pas des mesures propres.
- **AV1 logiciel non re-tourné sur v3** : c'est le chantier 3, sur v2.
- **VMAF 720p = comparatif seulement** (modèle calibré 1080p).
- **Référence lossless 483 Mo + 5 encodes non poussés** (trop lourds,
  limite GitHub 100 Mo/fichier) : reproductibles localement via
  `bench_phase7_corpus_v3.py` ; sha256 dans `corpus_v3_manifest.json`.

## 7. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase7
python3 bench_phase7_corpus_v3.py   # corpus + 5 variantes + PSNR/SSIM
python3 measure_vmaf_v3.py          # VMAF des 5 variantes
python3 bench_phase7_corpus_v3.py P7V3_K_roi_combined   # une variante seule
```

## 8. Décisions pour Mathias

1. **La ROI tient sur fond dur — c'est le levier le plus robuste du
   banc.** K +8,4 dB et L +4,1 dB texte à débit inchangé sur un fond ×4,3
   plus mobile : la recommandation Phase 5 (priorité d'implémentation à
   la ROI texte) est confirmée, pas affaiblie. Reste la preuve vraie scène
   + NVENC au PC, et la réserve VMAF min de K (fond affamé) à surveiller
   si le fond porte du jeu lisible.
2. **GOP 10 s + scenecut 40 suffit, même sur fond dur** — l'IDR forcée
   reste une garantie, pas la voie principale.
3. **Le Take-aware seul ne se justifie plus par le débit sur aucun
   corpus réel** (−0,84 % en v2, −0,00 % en v3) : il se justifie par le
   seek / la segmentation / la qualité juste après la coupe.
4. **Prochaine étape de durcissement si besoin : une vraie capture de
   jeu** (PC uniquement) — le corpus synthétique a atteint sa limite
   utile ici ; un v4 sans capture réelle n'apporterait plus que du bruit.
