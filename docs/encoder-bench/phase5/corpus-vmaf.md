# Phase 5, chantier 5 — Corpus vraie scène + VMAF

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. NVENC AV1 non touché (projet long terme, décision
Mathias 2026-12-09).
**Fichiers :** `~/workspace/pulsar-encoder/phase5/` — `bench_phase5.py`,
`measure_vmaf.py`, `results_phase5.json`, `results_vmaf.json`,
`corpus_stats.json`, `corpus_manifest.json` (sha256 de la référence et des
encodes), `corpus_lossless.mkv` (402 Mo, **non poussé**),
`out/P5_*.mkv` (~9 Mo chacun, **non poussés**),
`sample_frame_0000/0300/0600.png`.
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1` (tête avant push :
`1b5583c3`, phase 2), dossier `docs/encoder-bench/phase5/`.

## 0. Résumé — ce qui change par rapport aux phases 0–4

| Affirmation (phases 0–4, borne supérieure) | Sur le corpus 30 s (ce chantier) |
|---|---|
| GOP Take-aware : −6,3 % de débit à qualité égale | **−0,8 %** seulement ; PSNR −0,19 dB, VMAF −0,30 vs stock. Le gain débit s'évapore presque sur contenu réel |
| GOP 10 + scenecut : keyframes `[0]` seulement, « aucun seuil n'alignera les IDR » | **Keyframes `[0, 300, 600]` — exactement comme l'IDR forcée**, métriques identiques à B à 2 décimales. La conclusion phase 2 était un artefact du corpus quasi statique |
| Réserve VBV 4000k : +2–3 dB après Take | **Aucun effet** : −0,04/−0,01 dB vs B, VMAF −0,07. L'IDR n'est plus affamée sur contenu réel |
| Preset medium : −16 % débit, +2,4 dB texte | **−1,3 % vs A, +0,11 dB global**, texte −0,49 dB vs A ; VMAF +0,26. Gain presque entièrement évaporé ; 13,8 fps sur cette VM (sous le temps réel) |
| ROI combinée : texte +4,77 dB pour +15,7 % de bits | **Texte +8,84 dB vs B (+7,98 vs A) à débit −0,1 %** ; meilleure VMAF de toutes (97,43). La ROI est le gagnant net du corpus réel |
| PSNR 56–63 dB, SSIM 0,9997 | **PSNR 36,7–37,3 dB, SSIM 0,923** — le contenu réel est ~20 dB plus dur ; les PSNR des phases 0–2 étaient saturés |
| Pas de VMAF | **VMAF installé et mesuré sur les 7 variantes** (modèle vmaf_v0.6.1, §4) |

## 1. Corpus 30 s type live — construction et sources étiquetées

**Format :** 1280×720 @30 fps, 900 frames, 30 s, 2 Takes (frames 300 et 600,
soit 10 s et 20 s). Référence lossless `corpus_lossless.mkv` (libx264 CRF 0
ultrafast, yuv420p, 402 670 705 o, sha256 `c6d51001…`, voir
`corpus_manifest.json`). Générateur déterministe `bench_phase5.py`
(seed fixe ; reconstruction : `python3 bench_phase5.py`, ~130 s de génération
+ ~10 min d'encodes + qualité sur cette VM).

**Couches — chaque source est étiquetée RÉEL ou SYNTHÉTIQUE, aucune frame
synthétique n'est présentée comme réelle :**

| Couche | Source | Détail |
|---|---|---|
| Fond « jeu » | **SYNTHÉTIQUE** | Dégradé par segment + bandes sinusoïdales animées + 12 unités mobiles (cercles + carrés) + grain σ=4 (numpy, seed fixe) |
| Caméra PiP 320×180 | **SYNTHÉTIQUE (stand-in, pas une vraie webcam)** | Dégradé animé + blob mobile + grain ; bas-droite (segments 0/2), bas-gauche (segment 1) |
| Overlay compteur Vision | **RÉEL — vraies frames Solar/Vision** | Bande 750×125 (x=60, y=255) extraite telle quelle de `~/workspace/linux-port-work/linux-port/frames-60/0001..0060.png` (rendu lavapipe, scène `native-burst`, compteur `0001/0512`…`0060/0512`). Une vraie frame par 15 frames de corpus (compteur +2/s, cycle complet 0001→0060 sur les 30 s, sans rupture de boucle). Fond sombre conservé = panneau overlay, pixels réels intacts |
| Titres + ticker | **SYNTHÉTIQUE** | PIL / DejaVu Sans Bold ; titres MAP 1/2/3, ticker `SCORE 12 — 9` défilant |

**Segments :** S0 frames 0–299 (palette bleu/teal, caméra bas-droite) ;
S1 300–599 (palette orange, caméra bas-gauche, titre `TAKE 1`) ;
S2 600–899 (palette verte, caméra bas-droite, titre `TAKE 2`).
**Takes francs :** changement de palette + de coin caméra + de titre + sens
du mouvement inversé.

**Mouvement mesuré (pixels changés entre frames consécutives, |Δ|>12) :**
moyenne **5,18 %**, médiane 4,87 % (seuil 30 : 2,26 %) ; par segment 5,01 /
5,28 / 5,25 % ; **aux Takes : 88,7 % / 88,8 %**. Contre ~2,5 % sur le corpus
compteur des phases 0–2 (et ~2 % aux Takes) : ~2× plus de mouvement en
régime, ~40× plus aux coupes. C'est ce qui renverse les conclusions sur le
scenecut (§3).

**Correction en cours de chantier (v1 → v2) :** la v1 du corpus reprenait la
bbox des pixels qui changent (560×120, x=248) des bancs précédents et
**tronquait les deux zéros fixes de tête du compteur** (panneau affichant
`21/0512` au lieu de `0021/0512`). La v2 utilise le compteur complet
(750×125, x=60 ; texte blanc mesuré x 65..776, y 260..378 sur la frame 0001),
vérifié visuellement (`sample_frame_0300.png` : `0021/0512`). **Tous les
chiffres de ce rapport sont v2** ; la v1 a été jetée (corpus, encodes et VMAF
refaits). La bande texte mesurée et la ROI suivent la même géométrie :
`crop=750:125:60:255`, ROI x=60 y=255 w=750 h=125.

## 2. Banc — 7 variantes, 30 s

Toutes : x264 CBR 2500k, profile high, yuv420p, 30 fps, 900 frames.
A stock : veryfast, zerolatency, GOP 2 s (g60), scenecut 40, maxrate/bufsize
2500k. B Take-aware : veryfast, GOP 10 s (g300), scenecut 0, IDR forcées
n=300,600. M GOP10 sc40 : veryfast, g300, scenecut 40, sans forçage (voie
par défaut exacte, à la réserve VBV près — ici 2500k comme A, alors que la
phase 2 n'en mettait pas). H Take+VBV4k : B + maxrate/bufsize 4000k.
J medium : H en preset medium. K ROI combinée : B + `addroi` texte −0,1 +
`addroi` plein écran +0,1. L ROI texte seul : B + `addroi` texte −0,1.
Métriques : débit (taille/30 s), PSNR global + bande texte (moyenne par
frame), SSIM, vitesse d'encodage, keyframes (ffprobe), PSNR des 10 frames
après chaque Take, VMAF (§4).

| Variante | Débit | PSNR | SSIM | PSNR texte | PSNR après Take 300/600 | Texte après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|
| A stock | 2537,2 | 36,89 | 0,92341 | 35,53 | 37,14 / 37,07 | 37,48 / 37,59 | 39,7 fps | 0,60,…,840 (×15) |
| B Take-aware | 2515,8 | 36,70 | 0,92335 | 34,67 | 37,31 / 37,42 | 37,49 / 37,93 | 41,7 fps | **0, 300, 600** |
| M GOP10 sc40 | 2515,8 | 36,70 | 0,92335 | 34,67 | 37,31 / 37,42 | 37,49 / 37,93 | 41,9 fps | **0, 300, 600** |
| H Take+VBV4k | 2503,1 | 36,70 | 0,92333 | 34,66 | 37,27 / 37,41 | 37,51 / 37,84 | 34,4 fps | **0, 300, 600** |
| J medium | 2503,9 | 37,00 | 0,92503 | 35,04 | 37,44 / 37,70 | 38,06 / 38,44 | 13,8 fps | **0, 300, 600** |
| K ROI combinée | 2513,3 | 37,28 | 0,92418 | **43,51** | 37,61 / 37,63 | **45,96 / 45,95** | 19,9 fps | **0, 300, 600** |
| L ROI texte seul | 2516,6 | 37,13 | 0,92398 | 38,98 | 37,52 / 37,57 | 42,20 / 42,19 | 41,9 fps | **0, 300, 600** |

Débits en kbps, PSNR en dB. Fichiers bruts : `results_phase5.json`.

## 3. Lecture — ce qui tient, ce qui tombe

1. **M = B : le scenecut aligne les IDR sur les vraies coupes.** M et B ont
   des métriques identiques à 2 décimales près (débit, PSNR, SSIM, texte,
   après-Take, VMAF) et les mêmes keyframes `[0, 300, 600]` (fichiers non
   octet-identiques : sha256 différents, le chemin scenecut vs IDR forcée
   produit un bitstream légèrement différent). La conclusion phase 2
   (« aucun seuil n'alignera les IDR ») était un artefact du corpus
   quasi statique (Takes ~2 % de pixels changés, sous le seuil x264).
   **Conséquence : sur un live réel, GOP 10 s + scenecut 40 suffit à
   aligner les IDR sur les Takes — l'IDR forcée (patch libobs n° 62,
   reconfigure NVENC) n'est plus nécessaire pour l'alignement lui-même.**
   Elle ne reste utile que comme garantie (coupe sans changement de pixels,
   p. ex. fondu ou scène identique) ou pour le seek exact. Le piège reste :
   une coupe subtile (changement de titre seul) ne déclenchera pas le
   scenecut — à mesurer sur une vraie scène Vision, pas sur ce modèle.
2. **Le gain débit du Take-aware s'évapore : −0,84 %** (2515,8 vs 2537,2
   kbps), contre −6,3 % sur le corpus compteur. PSNR global −0,19 dB,
   VMAF −0,30 vs A. Ce qui reste : keyframes exactement sur les Takes
   (seek, reprise, segmentation) + qualité après Take légèrement meilleure
   (PSNR +0,17/+0,35 dB, VMAF +0,25/+0,42). Le CBR 2500k est saturé ici
   (2537 kbps mesurés ≈ consigne, contre 1273 kbps sur le contenu trivial)
   : le débit n'est plus la métrique discriminante, la qualité l'est.
3. **La réserve VBV ne sert plus à rien :** H vs B : −0,04/−0,01 dB après
   Take, texte −0,01 dB, VMAF −0,07, débit −0,5 %. Sur contenu réel, l'IDR
   de coupe n'est pas affamée par le VBV à 2500k — le creux post-Take des
   phases 0–1 venait du contenu trivial (IDR énorme vs P-frames minuscules).
   **Recommandation : abandonner la réserve VBV 4000k** (elle ne coûte
   rien mais n'apporte rien ; le §4.1 du rapport innovation qui la
   recommandait est corrigé pour le live réel).
4. **Preset medium : gain presque entièrement évaporé.** J vs A : −1,3 %
   de débit, +0,11 dB global, texte −0,49 dB ; VMAF +0,26. Contre −16 % /
   +2,4 dB en phase 1. Et 13,8 fps sur cette VM (contre 23,6 en phase 1) :
   sous le temps réel 30 fps ici — à valider sur le PC, le CPU y est
   beaucoup plus rapide, mais le gain qualité/débit ne justifie plus à lui
   seul un preset plus lent.
5. **La ROI est le gagnant net — et elle est gratuite ici.** K vs B :
   texte **+8,84 dB** (43,51 vs 34,67), texte après Take +8,5 dB,
   PSNR global +0,58 dB, VMAF **97,43, meilleure de toutes** (+0,88 vs B,
   +0,58 vs A), débit −0,1 %. Contre +4,77 dB pour +15,7 % de bits en
   phase 1 : sur contenu réel, la redistribution ne coûte plus de bits
   (le fond est déjà cher, on ne fait que le réallouer). L vs B : texte
   +4,31 dB, VMAF +0,68, débit +0,03 % — la ROI texte seule est quasi
   gratuite. Réserve : K a le **VMAF min le plus bas (90,82)** — le fond
   affamé dégrade le pire frame ; son p1 (96,13) reste le meilleur. À
   surveiller sur une vraie scène : si le fond porte du jeu lisible, la
   ROI fond +0,1 peut coûter plus qu'ici.
6. **Vitesses (VM 4 CPU, indicatives seulement) :** veryfast 34–42 fps
   (temps réel 30 fps tenu), medium 13,8 fps, K 19,9 fps (le double
   `addroi` coûte cher ici — 41,9 fps pour L texte seul). Sur le PC, ces
   chiffres seront meilleurs ; la hiérarchie (medium et ROI combinée plus
   lents) est à re-mesurer en NVENC, où le coût CPU disparaît.

## 4. VMAF — installé : OUI (localement, ici)

**Statut : VMAF installé et mesuré sur les 7 variantes, modèle
vmaf_v0.6.1, 900 frames chacune.** Le ffmpeg système 8.1.2 (Ubuntu) n'a
que `vmafmotion` ; l'installation locale est un **ffmpeg statique 7.0.2
de johnvansickle.com** (`ffmpeg-release-amd64-static.tar.xz`, 41 Mo
téléchargé, extrait dans `phase5/ffmpeg-7.0.2-amd64-static/`), compilé
`--enable-libvmaf`, avec le **modèle `vmaf_v0.6.1.json` fourni dans le
bundle** (`model/`). Le `.json` embarque le modèle (SVM inline) : **aucun
`.pkl` séparé n'est nécessaire** avec libvmaf ≥ 2.0. Vitesse VMAF ici :
~15 fps (55–61 s par variante de 900 frames, `n_threads=4`).
Script : `measure_vmaf.py`. Logs par frame : `out/vmaf_<variante>.json`.

| Variante | VMAF moy. | VMAF min | VMAF p1 | VMAF après Take 300/600 |
|---|---|---|---|---|
| A stock | 96,85 | 92,36 | 95,90 | 97,57 / 97,09 |
| B Take-aware | 96,55 | 92,36 | 95,51 | 97,82 / 97,51 |
| M GOP10 sc40 | 96,55 | 92,36 | 95,51 | 97,82 / 97,51 |
| H Take+VBV4k | 96,48 | 92,36 | 95,45 | 97,77 / 97,46 |
| J medium | 97,11 | 91,54 | 95,67 | 97,87 / 97,83 |
| K ROI combinée | **97,43** | 90,82 | **96,13** | **98,05 / 97,82** |
| L ROI texte seul | 97,23 | 92,47 | 95,80 | 98,13 / 97,86 |

**Lecture VMAF :** scores élevés partout (96,5–97,4) — le modèle est
calibré 1080p HDTV 3H, appliqué ici à du 720p : **indication comparative
entre variantes, pas note absolue**. Le classement VMAF confirme le
classement PSNR (K > L > J > A > B = M > H) avec une nuance : B/M/H sont
**en dessous de A en VMAF global (−0,30/−0,37)** malgré un débit égal —
le GOP long propage l'erreur plus longtemps sur contenu bruité — mais
**au-dessus de A juste après les Takes** (+0,25/+0,42) : l'IDR propre à
la coupe paie localement, coûte globalement. C'est l'arbitrage exact du
Take-aware sur contenu réel.

**Incident (corrigé) :** première tentative avec `model_path=…` rejetée
par ffmpeg 7.0.2 (`Option not found` sur `filter_complex`). L'option
correcte sur ce build est `model=path=…`. Commande validée ici :
`ffmpeg -i ref -i enc -filter_complex "[0:v][1:v]libvmaf=model=path=<chemin>/vmaf_v0.6.1.json:n_threads=4:log_path=vmaf.json:log_fmt=json" -f null -`.
⚠️ `measure_quality.ps1` (phase 2) utilisait `model_path=` : **corrigé en
Phase 6** — le pack PC utilise désormais `model=path=` (voir
`docs/encoder-bench/phase4-validation/pc-pack/measure_quality.ps1`) ; plus
rien à vérifier sur le PC de ce côté, sauf si le ffmpeg Windows rejette
aussi `model=path=` (alors noter l'erreur exacte, ne pas bricoler).

### Installation Windows exacte (PC, ce soir)

Déjà documentée dans `bench/PC-WINDOWS-CHECKLIST.md` §5.1 — reprise ici
avec la correction d'option ci-dessus :
1. Build full (libvmaf inclus) : `winget install --id Gyan.FFmpeg -e
   --accept-source-agreements --accept-package-agreements`, sinon
   télécharger `ffmpeg-release-full` sur https://www.gyan.dev/ffmpeg/builds/,
   extraire, mettre `bin` dans le PATH, rouvrir PowerShell.
   (Alternative : BtbN `ffmpeg-master-latest-win64-gpl-full.zip`,
   https://github.com/BtbN/FFmpeg-Builds/releases — libvmaf inclus aussi.)
2. Modèles dans `C:\bench\pulsar\models\` (le `.json` suffit ; `.pkl` +
   `.pkl.model` en sécurité pour les builds anciens, dans le même dossier) :
   `Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.json -OutFile models\vmaf_v0.6.1.json`
   (idem `.pkl`, `.pkl.model`).
3. Vérifier : `ffmpeg -hide_banner -filters | Select-String "libvmaf"`
   doit retourner une ligne ; sinon VMAF = ABSENT, le dire, PSNR/SSIM
   seulement.
4. Mesurer : `.\measure_quality.ps1 -Ref $SRC -Enc out\<fichier> -Tag <Tag>
   -VmafModel "C:\bench\pulsar\models\vmaf_v0.6.1.json"` — option VMAF
   `model=path=` depuis la correction Phase 6 (voir ci-dessus).
5. Comparer les variantes **entre elles**, pas à un seuil universel
   (modèle 1080p sur du 720p).

## 5. Bloqué / non fait

- **Pas de mesure NVENC / QSV / zéro-copie / latence Take** : pas de GPU
  sur cette VM. PC ce soir (check-list phase 2/4, 11 encodes NVENC H.264
  p5 ll + VMAF + latence Take p95).
- **Corpus encore partiellement synthétique** : le fond « jeu » et la
  caméra sont des modèles, pas une vraie capture de jeu ni une vraie
  webcam. Les chiffres sont ceux d'un live *modélisé*, pas d'un live
  enregistré. Prochaine étape si besoin : remplacer le fond par une
  capture réelle (jeu ou testsrc2 longue durée) en gardant l'overlay
  Vision réel.
- **AV1 logiciel non re-tourné sur 30 s** : SVT-AV1/libaom à 3–6 fps sur
  cette VM (phases 0–1) sont hors course pour le live ; les −61/−66 %
  restent une borne supérieure sur 1 s de fond quasi statique. Re-mesure
  éventuelle en VOD seulement, pas pour le live du 15 janvier.
- **J medium sous le temps réel sur cette VM** (13,8 fps) ; K ROI
  combinée à 19,9 fps aussi — les deux doivent être re-mesurés sur le PC
  (et en NVENC, où le coût CPU disparaît).
- **VMAF 720p = comparatif seulement** (modèle calibré 1080p).
- **Référence lossless 402 Mo + 7 encodes non poussés** (trop lourds,
  limite GitHub 100 Mo/fichier) : reproductibles localement via
  `bench_phase5.py` ; sha256 dans `corpus_manifest.json`.

## 6. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase5
python3 bench_phase5.py            # corpus + 7 variantes + PSNR/SSIM (~13 min ici)
python3 measure_vmaf.py            # VMAF des 7 variantes (~7 min, ffmpeg statique 7.0.2)
python3 bench_phase5.py P5_K_roi_combined   # une variante seule
```

## 7. Décisions pour Mathias

1. **GOP 10 s + scenecut 40 suffit sur un live réel** — l'IDR forcée
   n'est plus nécessaire pour l'alignement. Garder le patch 62 /
   reconfigure comme garantie, pas comme voie principale.
2. **ROI texte : le meilleur rapport gain/coût mesuré sur contenu réel**
   (+4,3 dB texte, VMAF +0,68, débit +0,03 % pour L ; +8,8 dB / VMAF
   +0,88 pour K). Priorité d'implémentation si une seule chose est faite.
3. **Abandonner la réserve VBV 4000k** (aucun effet sur contenu réel) et
   **ne pas compter sur le preset medium** pour le gain débit (évaporé).
4. Le Take-aware seul ne se justifie plus par le débit : il se justifie
   par le seek / la segmentation / la qualité juste après la coupe.
