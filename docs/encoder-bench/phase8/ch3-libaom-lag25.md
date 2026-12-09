# Phase 8, chantier 3/5 — Run de contrôle libaom lag-in-frames 25

**Date :** 2026-12-09
**Statut :** livré, mesures Linux VM (4 CPU, sans GPU). Recherche pure, rien
dans Pulsar, `main` intacte. **VOD seulement — libaom 1,1 fps, hors live,
rien pour le live du 15 janvier.**
**Fichiers :** `~/workspace/pulsar-encoder/phase8/` — `bench_phase8_lag25.py`,
`results_phase8_lag25.json`, `run_phase8_lag25.log`, `run_phase8_lag10.log`,
`out/P8_F25_aom_av1_sc_crf32_lag25.mkv` (746 121 o),
`out/P8_F10_aom_av1_sc_crf32_lag10.mkv` (657 922 o),
`out/vmaf_P8_*.json`, ce rapport `ch3-libaom-lag25.md`. Encodes **non
poussés** (reproductibles via le script). Logs PSNR/SSIM :
`bench/out/psnr_phase1_P8_F{25,10}_*_{full,text}.log` (900 lignes chacun,
vérifié).
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`, dossier
`docs/encoder-bench/phase8/`.

## 0. Question — le lag 0 expliquait-il l'effondrement libaom ?

Rappel (Phase 7, ch. 3) : sur le corpus 30 s v2, libaom screen-content
CRF 32 en `lag-in-frames 0` donnait **4 145,5 kbps (+63 % vs x264 A)**,
39,74 dB, VMAF 99,92, 0,6 fps — la borne 1 s (−61 %) effondrée sur le
débit, 9,6× SVT-AV1 pour +0,8 dB. Hypothèse : `lag-in-frames 0` — sans
lookahead ni alt-refs, fatal sur contenu animé/bruité. Ce chantier
re-tourne la variante F avec `lag-in-frames 25` (alt-refs par défaut)
et une variante intermédiaire `lag 10`, toutes autres options EXACTES
de F.

**Réponse courte : hypothèse CONFIRMÉE, spectaculairement — et la voie
libaom screen-content est sauvée en VOD : lag 25 tombe à 199,0 kbps
(−95,2 % vs lag 0, −53,7 % vs SVT-AV1) à qualité égale ou meilleure,
texte 53,23 dB (meilleur du banc). Lag 10 descend encore à 175,4 kbps
mais perd 7,26 dB de texte en régime établi : le coude est entre 10 et
25, lag 25 est le réglage recommandé.**

## 1. Banc — 2 variantes, options exactes de F Phase 7

Encodage : ffmpeg système **8.1.2**. Seule variable changée :
`-lag-in-frames`. Corpus : `phase5/corpus_lossless.mkv` (402 Mo, sha256
`c6d51001…af7df` vérifié avant chaque run), 1280×720 @30, 900 frames,
Takes 300/600, overlay Vision réel. Mêmes métriques que Phase 7
(débit, PSNR global + bande texte `crop=750:125:60:255`, SSIM, vitesse,
keyframes, PSNR/VMAF des 10 frames après chaque Take), VMAF
vmaf_v0.6.1 sur ffmpeg statique 7.0.2 (`model=path=`).

| Variante | Commande (delta vs F) |
|---|---|
| F25 libaom sc CRF 32 lag 25 | `libaom-av1 -cpu-used 5 -crf 32 -b:v 0 -g 300 -lag-in-frames 25 -row-mt 1 -enable-intrabc 1 -enable-palette 1 -pix_fmt yuv420p` |
| F10 libaom sc CRF 32 lag 10 | idem, `-lag-in-frames 10` |
| F libaom sc CRF 32 lag 0 (Phase 7, réf.) | idem, `-lag-in-frames 0` |

Références sur le même corpus (non ré-encodées) : A x264 stock
(2 537,2 kbps, 36,89 dB, VMAF 96,85), B Take-aware (2 515,8 kbps,
36,70 dB, VMAF 96,55), K ROI combinée (2 513,3 kbps, 37,28 dB, texte
43,51 dB, VMAF 97,43), E SVT-AV1 p8 CRF 32 (430,0 kbps, 38,94 dB,
texte 51,80 dB, VMAF 99,68).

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
| **F25 libaom sc CRF 32 lag 25** | **199,0** | **38,96** | **0,92691** | **53,23** | **38,84 / 39,04** | **57,84 / 59,20** | **99,58** | **96,60 / 98,79** | **99,50 / 99,80** | **1,1 fps** | **0, 300, 600** |
| **F10 libaom sc CRF 32 lag 10** | **175,4** | **38,70** | **0,92555** | **45,97** | **38,82 / 39,03** | **57,70 / 58,58** | **99,07** | **96,67 / 97,95** | **99,44 / 99,74** | **1,2 fps** | **0, 300, 600** |

Deltas (calculés sur les valeurs brutes) :

| Comparaison | Débit | PSNR | SSIM | Texte | Après Take | VMAF |
|---|---|---|---|---|---|---|
| F25 vs F (lag 0) | **−95,2 % (÷20,8)** | −0,78 | −0,0116 | **+0,83** | −1,29 / −1,23 | −0,34 |
| F10 vs F (lag 0) | **−95,8 % (÷23,6)** | −1,04 | −0,0129 | −6,43 | −1,31 / −1,24 | −0,85 |
| F25 vs E (SVT) | **−53,7 %** | +0,02 | −0,0001 | **+1,43** | +0,07 / +0,05 | −0,10 |
| F10 vs E (SVT) | **−59,2 %** | −0,24 | −0,0015 | −5,83 | +0,05 / +0,04 | −0,61 |
| F25 vs A (x264) | **−92,2 %** | +2,07 | +0,0035 | **+17,70** | +1,70 / +1,97 | +2,73 |
| F25 vs K (meilleure x264) | **−92,1 %** | +1,68 | +0,0027 | **+9,72** | +1,23 / +1,41 | +2,15 |
| F10 vs F25 | −11,9 % | −0,26 | −0,0014 | **−7,26** | −0,02 / −0,01 | −0,51 |

Durées d'encodage (VM 4 CPU) : F25 841 s (14,0 min, 1,1 fps) ;
F10 726 s (12,1 min, 1,2 fps) ; F lag 0 : 1 571 s (26,2 min, 0,6 fps).
VMAF : ~69 s (F25) et ~81 s (F10) par variante, ffmpeg statique 7.0.2.
Durée totale du chantier : ~50 min d'encodes + mesures (dont un
redémarrage VM, cf. §5).

## 3. Lecture — ce qui est tranché

1. **Hypothèse lag 0 CONFIRMÉE — et l'ampleur dépasse l'attendu.**
   Passer de lag 0 à lag 25 divise le débit par **20,8** (4 145,5 →
   199,0 kbps) pour −0,78 dB global seulement, et le texte GAGNE
   +0,83 dB. Le lag 0 n'était pas un facteur parmi d'autres : il
   était la cause quasi totale de l'effondrement. Sans lookahead ni
   alt-refs, libaom re-codait chaque frame animée presque en intra ;
   avec, les alt-refs absorbent le fond animé et le texte statique.
   Le −61 % de la borne 1 s n'était donc pas seulement un artefact
   du fond quasi statique : c'était aussi le masquage du handicap
   lag 0 par 60 frames quasi identiques.
2. **La voie libaom screen-content est SAUVÉE en VOD — et elle bat
   SVT-AV1.** Lag 25 : 199,0 kbps contre 430,0 pour SVT (−53,7 %),
   PSNR global égal (+0,02 dB), texte supérieur (+1,43 dB, 53,23 dB
   = meilleur PSNR texte de tout le banc, devant F lag 0), VMAF
   −0,10 (dans la saturation du modèle), VMAF min supérieur (+0,13).
   Contre la meilleure x264 (K, ROI combinée) : −92,1 % de débit,
   +1,68 dB global, **+9,72 dB texte** — AV1 avec lookahead bat la
   ROI x264 sans ROI. Nouveau meilleur rapport qualité/débit du
   banc, toutes variantes confondues.
3. **Lag 10 : le débit descend encore, le texte décroche.** 175,4
   kbps (−59,2 % vs SVT, −11,9 % vs lag 25) mais texte 45,97 dB,
   soit −7,26 dB vs lag 25 et −5,83 dB vs SVT. Le décrochage est
   systématique, pas un accident de quelques frames : vérifié sur
   les logs PSNR texte par segment — S0 46,20 / S1 45,91 / S2 45,80
   dB (lag 25 : 53,36 / 53,12 / 53,19), aucune frame sous 42,66 dB,
   pires frames 42,7 dB. En revanche le texte APRÈS Take tient
   (57,70 / 58,58 vs 57,84 / 59,20) et le PSNR global ne perd que
   −0,26 dB : lag 10 sacrifie le texte en régime établi (frames
   statiques entre Takes) pour économiser des bits, pas le texte
   juste après une coupe. Le coude qualité/débit est entre 10 et 25.
   **Lag 25 est le réglage recommandé ; lag 10 reste utilisable si
   le débit seul prime, au prix d'un texte nettement moins bon.**
4. **Le lookahead accélère aussi l'encodage.** F25 : 841 s contre
   1 571 s en lag 0 (×1,87 plus rapide) ; F10 : 726 s (×2,16). Moins
   de résidus à coder = moins de travail, malgré le tampon de 25
   frames. Reste hors live : 1,1–1,2 fps, soit ~25–27× le temps
   réel. Rien ne change pour le 15 janvier : AV1 logiciel = VOD /
   archive seulement. Réserve : les vitesses sont indicatives — les
   deux runs ont tourné en parallèle d'autres chantiers Phase 8 sur
   la même VM (charge jusqu'à ~8,9), comme en Phase 7 ch. 5.
5. **Keyframes : l'alignement sur les Takes tient avec lookahead.**
   F25 et F10 sortent `[0, 300, 600]` — comme E, F, B et M. Le
   lookahead ne retarde ni ne déplace les IDR de scenecut ; la
   détection de coupe franche survit au tampon. Même conclusion
   qu'en Phase 7 : sur des coupes franches, l'IDR forcée n'est pas
   nécessaire à l'alignement.
6. **VMAF toujours saturé, PSNR/SSIM discriminent.** 99,58 (F25) et
   99,07 (F10) touchent le plafond 100 ; l'écart F25–F10 (−0,51) est
   compressé alors que le PSNR texte les sépare de 7,26 dB. Le VMAF
   min reste informatif : 96,60 / 96,67, au-dessus de SVT (96,47) et
   très au-dessus de x264 (92,36).

## 4. Verdict tranché

| Question | Réponse |
|---|---|
| Hypothèse lag 0 confirmée ? | **OUI, confirmée** : ÷20,8 sur le débit (lag 25), ÷23,6 (lag 10) |
| Voie libaom screen-content sauvée en VOD ? | **OUI, sauvée** : lag 25 bat SVT-AV1 (−53,7 % débit, texte +1,43 dB) et devient la voie VOD/archivage recommandée, devant SVT |
| Réglage recommandé | **`lag-in-frames 25`** (défaut libaom) ; lag 10 seulement si le débit prime sur le texte ; **lag 0 disqualifié** en VOD comme en live |
| SVT-AV1 ? | Relégué en seconde voie VOD : 2,16× plus de bits que libaom lag 25 à qualité égale, mais 7,7× plus rapide (8,5 vs 1,1 fps) — reste le choix si le temps d'encodage prime |
| Live du 15 janvier ? | **Rien ne change** : x264 CBR + ROI texte reste la voie directe ; AV1 logiciel 1,1 fps, VOD seulement |

**Décisions pour Mathias :**
1. **libaom screen-content `lag-in-frames 25`, CRF 32, cpu-used 5,
   intraBC + palette est la voie VOD/archivage** : 199 kbps à 720p30
   avec 38,96 dB / texte 53,23 dB / VMAF 99,58 — le meilleur
   rapport qualité/débit mesuré dans tout l'objectif 2. Candidat
   pour les rediffusions / archives du live, pas pour le direct.
2. **Ne plus jamais utiliser `lag-in-frames 0`** sur du contenu
   animé : c'est le réglage qui a faussé la borne 1 s et disqualifié
   libaom à tort en Phase 7. Le mode lag 0 reste interdit en VOD
   comme en live.
3. **Prochain point de mesure (optionnel, sans PC)** : courbe
   débit/qualité libaom lag 25 à CRF 28 et 36 — un seul point CRF 32
   existe par encodeur AV1 sur ce corpus ; et lag 25 sur le corpus
   v3 (fond ×4,3 plus dur) pour vérifier que l'avantage tient hors
   v2.

## 5. Incidents et limites

- **Redémarrage VM pendant le run lag 10** (~10:34 CET, uptime 1 min
  après reprise) : le premier run lag 10 a été tué en cours
  d'encodage (fichier partiel 262 144 o, log vide, aucune entrée
  F10 dans les résultats). Re-run complet depuis zéro, sans
  troncature : 726 s, EXIT=0, logs PSNR 900 lignes. F25, terminé
  avant le redémarrage, non affecté. Aucun résultat ne provient du
  run interrompu.
- **Charge parallèle** : d'autres chantiers Phase 8 tournaient en
  parallèle sur la même VM 4 CPU (charge observée jusqu'à ~8,9) —
  les vitesses d'encodage (1,1 / 1,2 fps) sont indicatives, comme en
  Phase 7 ch. 5. Les débits et qualités ne dépendent pas de la
  charge (encodage déterministe à options fixes).
- **Fichier étranger dans `phase8/out/`** : `V2-6000-M-AQ0.mkv`
  (chantier aq-mode parallèle, CBR 6000k) — non touché, non mesuré
  ici.
- Corpus encore partiellement synthétique (fond jeu + caméra
  modèles, overlay Vision réel) — cf. Phase 5 §5. VMAF 720p =
  comparatif seulement (modèle calibré 1080p, saturé près de 100
  pour AV1).
- Encodes non poussés (reproductibles localement) ; seuls scripts,
  résultats JSON, logs et rapport sont poussés sur la branche.

## 6. Reproduction

```bash
cd ~/workspace/pulsar-encoder/phase8
python3 bench_phase8_lag25.py P8_F25_aom_av1_sc_crf32_lag25  # ~15 min
python3 bench_phase8_lag25.py P8_F10_aom_av1_sc_crf32_lag10  # ~13 min
```

Corpus : `../phase5/corpus_lossless.mkv` (402 Mo, non poussé, sha256
`c6d51001…` — voir `../phase5/corpus_manifest.json`). Encodes :
`P8_F25_aom_av1_sc_crf32_lag25.mkv` 746 121 o, sha256
`8e97157aeb2280030195e8c744784e19d0462e676c0686e27db72e7cbf61bd8e` ;
`P8_F10_aom_av1_sc_crf32_lag10.mkv` 657 922 o, sha256
`4a3b06d60592ba5307f2b4b8a53719b24ffa51f03ffba144826c9c59c136234f`.

## 7. Non fait / limites

- Pas de CRF 28/36 pour libaom lag 25 : la courbe débit/qualité AV1
  sur ce corpus n'a qu'un point par encodeur (cf. §4.3).
- Pas de re-tour lag 25 sur le corpus v3 (fond dur) : proposé, non
  exécuté.
- Pas de lag intermédiaire 15/20 : le coude est localisé entre 10 et
  25, non affiné.
