# Phase 7, chantier 3 — AV1 logiciel re-tourné sur le corpus 30 s v2

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — AV1 logiciel hors live,
rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase7/` — `bench_phase7_av1.py`,
`results_phase7_av1.json`, `run_phase7_av1.log`, `out/P7_E_svtav1_p8_crf32.mkv`
(1,6 Mo), `out/P7_F_aom_av1_sc_crf32.mkv` (15,5 Mo), `out/vmaf_P7_*.json`,
ce rapport `ch3-av1-30s.md`. Encodes **non poussés** (reproductibles via le
script). Logs PSNR/SSIM : `bench/out/psnr_phase1_P7_*_{full,text}.log`
(900 lignes chacun, vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1` (tête avant push :
`fb0eebf4`), dossier `docs/encoder-bench/phase7/`.

## 0. Question — la borne 1 s tient-elle sur 30 s ?

Rappel (SYNTHESE-OBJECTIF-2.md §3.1, phases 0–1) : sur **1 s de vraies
frames Vision** (60 frames, fond quasi statique), x264 CBR 2500k livrait
1 640 kbps / 51,66 dB ; **SVT-AV1 preset 8 CRF 32 : 558 kbps (−66 %),
53,80 dB (+2,1)** ; **libaom screen-content CRF 32 : 632 kbps (−61 %),
63,05 dB (+11,4)**. Borne supérieure explicite, jamais re-tournée sur
30 s. Ce chantier la re-tourne sur le **corpus 30 s v2 Phase 5**
(1280×720 @30 fps, 900 frames, Takes 300/600, overlay Vision réel,
`corpus_lossless.mkv` vérifié 900 frames par `ffprobe -count_frames`),
mêmes métriques que les 7 variantes x264 Phase 5 (débit, PSNR global +
bande texte `crop=750:125:60:255`, SSIM, vitesse, keyframes, PSNR/VMAF
des 10 frames après chaque Take, VMAF vmaf_v0.6.1).

**Réponse courte : SVT-AV1 oui — et mieux qu'annoncé sur le débit
(−83 %) ; libaom non — la borne s'effondre sur le débit (+63 %
vs x264, soit 9,6× SVT pour +0,8 dB).** Les deux restent hors live
(8,5 fps et 0,6 fps sur cette VM).

## 1. Banc — 2 variantes, options exactes des phases 0–1

Encodage : ffmpeg système **8.1.2** (`libsvtav1` + `libaom-av1` présents ;
VMAF absent de ce build — voir §4). Options reprises **octet pour octet**
de `bench/bench.py` lignes 121–125, `-g 300` inclus, sans forçage
d'IDR (comme en phases 0–1) :

| Variante | Commande |
|---|---|
| E SVT-AV1 | `libsvtav1 -preset 8 -crf 32 -g 300 -pix_fmt yuv420p` |
| F libaom screen-content | `libaom-av1 -cpu-used 5 -crf 32 -b:v 0 -g 300 -lag-in-frames 0 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |

Références x264 sur le même corpus (Phase 5, non ré-encodées) :
A stock (veryfast, GOP 2 s, 2 537,2 kbps, 36,89 dB, VMAF 96,85),
B Take-aware (veryfast, GOP 10 s + IDR forcées, 2 515,8 kbps, 36,70 dB,
VMAF 96,55), K ROI combinée (meilleure x264 : 2 513,3 kbps, 37,28 dB,
texte 43,51 dB, VMAF 97,43).

## 2. Résultats — tableau complet

Débits en kbps, PSNR en dB, VMAF modèle vmaf_v0.6.1 (comparatif 720p,
voir §4). « Après Take » = moyenne des 10 frames suivant la coupe.

| Variante | Débit | PSNR | SSIM | PSNR texte | PSNR après Take 300/600 | Texte après Take | VMAF moy. | VMAF min / p1 | VMAF après Take | Enc. | Keyframes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A x264 stock | 2 537,2 | 36,89 | 0,92341 | 35,53 | 37,14 / 37,07 | 37,48 / 37,59 | 96,85 | 92,36 / 95,90 | 97,57 / 97,09 | 39,7 fps | toutes les 60 |
| B x264 Take-aware | 2 515,8 | 36,70 | 0,92335 | 34,67 | 37,31 / 37,42 | 37,49 / 37,93 | 96,55 | 92,36 / 95,51 | 97,82 / 97,51 | 41,7 fps | 0, 300, 600 |
| K x264 ROI combinée | 2 513,3 | 37,28 | 0,92418 | 43,51 | 37,61 / 37,63 | 45,96 / 45,95 | 97,43 | 90,82 / 96,13 | 98,05 / 97,82 | 19,9 fps | 0, 300, 600 |
| **E SVT-AV1 p8 CRF 32** | **430,0** | **38,94** | **0,92706** | **51,80** | **38,77 / 38,99** | **53,87 / 52,33** | **99,68** | **96,47 / 99,04** | **99,40 / 99,80** | **8,5 fps** | **0, 300, 600** |
| **F libaom sc CRF 32** | **4 145,5** | **39,74** | **0,93849** | **52,40** | **40,13 / 40,27** | **54,52 / 54,69** | **99,92** | **97,16 / 99,39** | **99,95 / 100,0** | **0,6 fps** | **0, 300, 600** |

Deltas (arrondis, calculés sur les valeurs brutes) :

| Comparaison | Débit | PSNR | SSIM | Texte | Après Take | VMAF |
|---|---|---|---|---|---|---|
| E vs A | **−83,1 %** | +2,05 | +0,0037 | **+16,27** | +1,63 / +1,92 | +2,83 |
| E vs B | −82,9 % | +2,24 | +0,0037 | +17,13 | +1,46 / +1,57 | +3,13 |
| E vs K (meilleure x264) | −82,9 % | +1,66 | +0,0029 | +8,29 | +1,16 / +1,36 | +2,25 |
| F vs A | **+63,4 %** | +2,85 | +0,0151 | +16,87 | +2,99 / +3,20 | +3,07 |
| F vs B | +64,8 % | +3,04 | +0,0152 | +17,73 | +2,82 / +2,85 | +3,37 |
| F vs K | +64,9 % | +2,46 | +0,0143 | +8,89 | +2,52 / +2,64 | +2,49 |
| F vs E | **×9,64** | +0,80 | +0,0114 | +0,60 | +1,36 / +1,28 | +0,24 |

Durées d'encodage (VM 4 CPU) : E 106 s pour 30 s de vidéo (**3,5× le
temps réel**) ; F 1 571 s = **26,2 min (52× le temps réel)**. VMAF :
~99 s (E) et ~61 s (F) par variante, ffmpeg statique 7.0.2, ~9–15 fps.
Durée totale du chantier : ~33 min (encodes + PSNR/SSIM + VMAF).

## 3. Lecture — ce qui tient, ce qui tombe

1. **SVT-AV1 : la borne 1 s tient — et le gain débit est plus grand
   sur 30 s que sur 1 s.** −83 % vs A (430 vs 2 537 kbps) contre −66 %
   sur 1 s (558 vs 1 640 kbps). L'écart vient des deux côtés : sur 1 s,
   le contenu quasi statique laissait x264 CBR sous sa consigne
   (1 640 kbps) ; sur 30 s, x264 sature le CBR (2 537 kbps) pendant que
   SVT CRF 32 dépense moins (430 vs 558 kbps) **et** gagne en qualité
   (+2,05 dB global, +16,27 dB texte, VMAF +2,83). Même contre K, la
   meilleure x264 avec ROI, SVT gagne partout : −82,9 % de débit,
   +1,66 dB global, **+8,29 dB texte** (51,80 vs 43,51 — la ROI x264
   est battue par AV1 sans ROI), VMAF +2,25. Le texte est le grand
   gagnant : l'overlay Vision réel, qui plafonne à 35,5 dB en x264
   CBR, passe à 51,8 dB en AV1 à 6× moins de bits.
2. **libaom screen-content : la borne 1 s s'effondre sur le débit.**
   632 kbps (−61 %) sur 1 s → **4 145,5 kbps (+63 % vs A)** sur 30 s,
   soit ×6,56. La qualité reste la meilleure du banc (39,74 dB,
   SSIM 0,9385, VMAF 99,92, texte 52,40 dB) mais au prix de 1,6× les
   bits de x264 CBR et **9,6× ceux de SVT pour +0,8 dB** : le pire
   rapport gain/coût mesuré dans tout l'objectif 2. Le −61 % était un
   artefact du corpus 1 s quasi statique, où intraBC/palette
   encodaient du texte immobile presque gratuitement.
3. **Cause probable de l'explosion libaom (hypothèse, non prouvée par
   un run de contrôle) : `lag-in-frames 0`.** Sans lookahead ni
   alt-ref frames, libaom perd ses deux outils d'efficacité temporelle
   majeurs ; sur 60 frames quasi identiques ça ne coûte rien, sur un
   contenu animé et bruité (bandes sinusoïdales, 12 unités mobiles,
   grain σ=4, caméra animée) ça coûte tout. S'y ajoutent : CRF 32
   sans plafond (`-b:v 0`, l'échelle CRF libaom n'est pas celle de
   x264) et des outils screen-content (intraBC, palette) calibrés
   pour du texte statique, pas pour un fond animé. **Suivi proposé
   (non fait ici) :** re-tourner F avec `lag-in-frames 25` (alt-refs
   par défaut) pour vérifier que le débit retombe — si oui, la
   conclusion devient « libaom sc exige le lag, donc interdit en
   low-latency », et le mode lag 0 est disqualifié en VOD comme en
   live.
4. **Keyframes : les deux AV1 alignent les IDR sur les Takes sans
   forçage.** E et F sortent `[0, 300, 600]` — exactement comme B/M
   (Phase 5). SVT-AV1 (`scd` activé par défaut) et libaom détectent
   les coupes franches d'eux-mêmes avec `-g 300`. Même conclusion
   qu'en Phase 5 pour x264 scenecut : sur des coupes franches,
   l'IDR forcée n'est pas nécessaire à l'alignement ; elle ne reste
   utile que comme garantie (fondu, scène identique) ou pour le seek
   exact.
5. **Vitesses : hors live, confirmé — avec une nuance.** SVT est
   plus rapide qu'attendu : 8,5 fps ici contre 3–6 fps en phases 0–1
   (preset 8, contenu 720p30) — mais 3,5× plus lent que le temps
   réel, donc toujours hors live en logiciel. libaom s'effondre à
   0,6 fps (contre 3,3 fps sur 1 s) : 26 min pour 30 s de vidéo, le
   contenu animé coûte aussi en temps de calcul. Sur le PC (CPU
   beaucoup plus rapide) ces chiffres monteront, sans changer la
   hiérarchie ni le verdict live : **AV1 logiciel = VOD / archive
   seulement**.
6. **VMAF saturé en haut d'échelle.** 99,68 (E) et 99,92 (F) touchent
   le plafond 100 du modèle vmaf_v0.6.1 (calibré 1080p, appliqué à du
   720p — comparatif seulement, cf. Phase 5 §4). Les écarts VMAF
   (+2,8/+3,1) sont compressés : PSNR/SSIM discriminent mieux ici.
   Le VMAF **min** reste informatif : 96,47 (E) / 97,16 (F) contre
   92,36 (A/B) — la pire frame AV1 vaut mieux que la pire frame x264
   de ~4–5 points. F atteint 100,0 après le Take 600 (plafond).

## 4. VMAF — outil

VMAF **disponible** : ffmpeg statique 7.0.2 (johnvansickle.com,
`phase5/ffmpeg-7.0.2-amd64-static/`, `--enable-libvmaf`, modèle
`vmaf_v0.6.1.json` fourni dans le bundle) — le même que Phase 5.
Le ffmpeg système 8.1.2 n'a que `vmafmotion` (pas de libvmaf) :
encodage sur le système, VMAF sur le statique. Le statique décode
l'AV1 via libdav1d (vérifié : décodeur présent). Option validée en
Phase 5 : `model=path=…` (et non `model_path=`). Logs par frame :
`out/vmaf_P7_E_svtav1_p8_crf32.json`, `out/vmaf_P7_F_aom_av1_sc_crf32.json`
(900 frames chacun).

## 5. Conclusion

| Affirmation 1 s (borne supérieure) | Sur le corpus 30 s v2 |
|---|---|
| SVT-AV1 p8 CRF 32 : −66 % débit, +2,1 dB | **Tient et s'amplifie : −83 % débit, +2,05 dB global, +16,27 dB texte, VMAF 99,68** — meilleur rapport qualité/débit du banc, ROI x264 battue sans ROI |
| libaom sc CRF 32 : −61 % débit, +11,4 dB | **Ne tient pas sur le débit : +63 % vs x264 (4 145 kbps), 9,6× SVT pour +0,8 dB** — meilleure qualité absolue (39,74 dB, VMAF 99,92) au pire coût ; le −61 % était un artefact du fond quasi statique, probablement aggravé par `lag-in-frames 0` |
| AV1 logiciel 3–6 fps, hors live | **Confirmé : 8,5 fps (SVT) et 0,6 fps (libaom)** — VOD seulement, rien pour le 15 janvier |

**Décisions pour Mathias :**
1. **SVT-AV1 preset 8 CRF 32 est la voie VOD/archivage** : −83 % de
   débit à qualité supérieure, texte +16 dB, IDR alignées sur les
   Takes sans forçage. Candidat pour les rediffusions / archives du
   live, pas pour le direct.
2. **libaom screen-content en `lag 0` est disqualifié** sur contenu
   réel animé : +63 % de débit, 0,6 fps. Ne pas l'utiliser tel quel ;
   le run de contrôle `lag-in-frames 25` dira si le lag le sauve
   (VOD avec lookahead) ou si la voie est abandonnée au profit de SVT.
3. **Rien ne change pour le live du 15 janvier** : x264 CBR + ROI
   texte reste la voie directe (Phase 5), NVENC H.264 à valider sur
   le PC ce soir ; NVENC AV1 reste le projet long terme (RTX 40+).

## 6. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase7
python3 bench_phase7_av1.py            # 2 encodes + PSNR/SSIM + VMAF (~33 min ici)
python3 bench_phase7_av1.py P7_E_svtav1_p8_crf32   # une variante seule
```

Corpus : `../phase5/corpus_lossless.mkv` (402 Mo, non poussé, sha256
`c6d51001…` — voir `../phase5/corpus_manifest.json`). Encodes :
`P7_E_svtav1_p8_crf32.mkv` 1 612 394 o, sha256
`0966c6d09dfd99a282951fecf2ba0f473986476ad4a0318b0d96cf54faac8802` ;
`P7_F_aom_av1_sc_crf32.mkv` 15 545 460 o, sha256
`3d8339e835bc5fe218fddcf14fe5845dd7680ee16c1587332c406d3f8a843041`.

## 7. Non fait / limites

- Run de contrôle libaom `lag-in-frames 25` : proposé, non exécuté
  (~30–45 min estimés à 0,6 fps ou moins, hors scope des 2 variantes
  demandées).
- Pas de CRF inférieur pour SVT (p. ex. CRF 28) : la courbe
  débit/qualité AV1 sur ce corpus n'a qu'un point par encodeur.
- Corpus encore partiellement synthétique (fond jeu + caméra modèles,
  overlay Vision réel) — cf. Phase 5 §5.
- VMAF 720p = comparatif seulement (modèle calibré 1080p, saturé
  près de 100 pour AV1).
- Encodes non poussés (reproductibles localement) ; seuls scripts,
  résultats JSON et rapport sont poussables sur la branche.
