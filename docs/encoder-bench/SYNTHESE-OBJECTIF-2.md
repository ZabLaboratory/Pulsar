# Pulsar objectif 2 — Synthèse finale : GOP piloté par le Take et AV1

**Date :** 2026-12-09 (bandeau d'état 2026-12-12)
**Objectif :** Innovation encodeur Pulsar — GOP piloté par le Take et AV1 (goal_f3e446cf5368)
**Statut : code rebasé, testé Linux et MERGÉ dans main (`ef2f3a08`) —
preuves PC toujours en attente.** GOP Take, ROI, dispatcher IDR défaut
`off`, CTest Linux 14/14, build fork 34/34 patches (0066 IDR, 0067 ROI
QSV), banc x264 corpus 30 s reproduit (+8,84 dB texte ROI combinée),
RTMP local GOP 10 s exact. Détail : `REBASE-LINUX-2026-12-11.md`.
Reste PC : MSVC, reconfigure NVENC, 100 Takes, VMAF, Twitch GOP 10.
Le corps ci-dessous est la synthèse du 2026-12-09 (chiffres inchangés).
**Document autonome :** consolide les phases 0 à 5 sans réinventer aucun chiffre. Tous les
chiffres ci-dessous sont copiés des rapports sources ; toute divergence entre rapports est
signalée au §9, pas lissée.
**Contraintes respectées :** document seulement, aucun code, aucun push GitHub. Main Pulsar
`66bff3f3` inchangée, zéro run CI Lumencast, Blue / Grid non touchés, NVENC AV1 long terme
non touché. Note Pulsar : **16/20 au 2026-12-12** (14,5/20 à la rédaction) — code
mergé, rien déployé/activé par défaut.

## 0. Verdict en trente secondes

- **Ce qui est fait sans PC est fait.** Recherche, bancs Linux, 10 branches de recherche,
  vérificateurs statiques, pack de validation PC, document go-live. Il ne reste rien
  d'autre à prouver sans GPU Windows — sauf la liste ouverte du §8, explicitement
  distinguée de la liste fermée du PC (§7).
- **Ce qui change le live du 15 janvier 2027, si le PC le confirme : la ROI, pas le
  Take-aware.** Sur le corpus réel 30 s (Phase 5, v2), la ROI combinée gagne **+8,84 dB
  texte à débit −0,1 %** et la ROI texte seule **+4,31 dB à débit +0,03 %**. Le gain
  débit du Take-aware s'est évaporé (**−0,84 %** contre −6,3 % sur le corpus compteur) et
  le scenecut suffit désormais à aligner les IDR sur les vraies coupes — l'IDR forcée ne
  reste qu'une garantie.
- **Ce qui est abandonné : la réserve VBV 4000k** (aucun effet sur contenu réel) et le
  preset medium comme levier de débit (gain évaporé, 13,8 ips sur la VM).
- **Ce qui attend le PC ce soir (liste fermée, §7) :** builds MSVC (avec application
  préalable des patchs des 3 branches à stub = main), 100 Takes par voie IDR (3 modes
  du dispatcher unifié), round-trips ROI Solar puis Prism, VMAF, ingest Twitch ≥ 10 min,
  zéro-copie en mesure seulement. QSV exige une machine Intel, pas ce PC.
- **NVENC AV1 est impossible sur la RTX 3070** (Ampere, H.264/HEVC seulement) — projet
  compatibilité matériel long terme, décision Mathias 2026-12-09, hors live.

## 1. État exact de l'objectif

| Rubrique | État |
|---|---|
| Recherche initiale (Phase 0, 2026-12-08) | Livrée. GOP Take-aware −6,3 %, AV1 screen-content −61/−66 % sur 1 s de vraies frames, ROI texte +3,7 dB — **bornes supérieures**, corpus compteur quasi statique. |
| Phase 1 (2026-12-09) | Livrée, tête `3380083e`. ROI : cap présent dans le fork ; IDR : aucune API ; NVENC AV1 impossible RTX 3070 ; VBV 4000k referme le creux IDR sur compteur ; medium meilleur qualité/débit mais 23,6 ips. |
| Phase 2 (2026-12-09) | Livrée, tête `1b5583c3`. GOP 10 s −9,1 % débit mais keyframes `[0]` seulement ; ROI préparée et poussée ; IDR : 3 voies prêtes, rien appliqué ; check-list PC finale. |
| Phase 3 (2026-12-09, 6 chantiers) | Livrée, 6/6 poussés. Patch 62, reconfigure NVENC, ROI Solar, ROI Prism, GOP 10 (correctif du piège), cap QSV v1. |
| Phase 4 (2026-12-09) | Livrée, tête d'intégration `d4c762c8`. GOP 10 + reconfigure + ROI intégrés, patch 62 exclu ; pack PC prêt ; cross-compilation prouvée impossible ici ; `/tmp` nettoyé 162 → 13 Mo. |
| Phase 5 (2026-12-09, 6 chantiers) | Livrée. Dispatcher IDR unifié, QSV v1 appliqué (0066), émetteur Solar écrit + câblé, émetteur Prism étendu (textRegions + interlock), **corpus 30 s + VMAF**, document go-live. |
| Preuves Windows | **Aucune.** Aucun build MSVC, aucun spawn Pulsar patché, aucun Take mesuré sur le PC, aucun round-trip ROI, aucun VMAF Windows, aucun ingest Twitch. |
| Critère de sortie de l'objectif | Preuves PC du §7 jouées et verdicts écrits. Tant qu'elles n'existent pas, l'objectif n'est pas terminé. |

Rappel de périmètre : Pulsar reste un outil à part — capture et rediffusion du rendu
Vision uniquement, aucun LSDP ni Blue dedans. Live cible : vendredi 15 janvier 2027,
3 000 spectateurs, charge vidéo sur Twitch, ingest H.264 CBR. PC live : Desktop-6DJBJGG,
RTX 3070, Ryzen 7 3800X, sans iGPU Intel (donc sans QSV).

## 2. Ce qui est prouvé, ce qui ne l'est pas

| Affirmation | Statut |
|---|---|
| Le cap ROI existe dans le fork libobs (`OBS_ENCODER_CAP_ROI`, `obs_encoder_add_roi`) ; x264 et NVENC le déclarent ; le stub Pulsar ne l'appelle jamais (0 occurrence) | Prouvé (vérificateur 11/11, Phase 1) |
| Aucune API d'IDR forcée dans le fork (`obs_encoder_request_keyframe` absente ; NVENC `forceIDR` seulement dans le reconfigure) | Prouvé (grep exhaustif, Phase 1 ; confirmé amont 32.2.2, Phase 2) |
| NVENC AV1 impossible sur RTX 3070 ; NVENC AV1 non sélectionnable par env (`resolveEncoderId` ignore `jim_av1_nvenc`) | Prouvé (Phase 1) |
| ROI combinée / texte seule : gains texte massifs à débit quasi inchangé sur contenu réel | Mesuré Linux, corpus 30 s v2 (Phase 5) — **à confirmer sur vraie scène + NVENC** |
| GOP 10 s + scenecut 40 aligne les IDR sur les coupes franches | Mesuré Linux, corpus 30 s v2 (Phase 5) — **à confirmer sur vraie scène** |
| IDR forcée au Take (patch 62 ou reconfigure) : 0–1 frame après le Take | Estimé par lecture du code libobs, **jamais mesuré** |
| Preset medium, réserve VBV, Take-aware : gains débit | **Évaporés sur contenu réel** (Phase 5) — ne plus les vendre |
| AV1 logiciel −61/−66 % débit, +2 à +11 dB | Mesuré sur **1 s** de vraies frames, fond quasi statique — borne supérieure, non re-tourné sur 30 s |
| NVENC H.264/HEVC, QSV, zéro-copie D3D11, latence Take avec voies activées, VMAF Windows, ingest Twitch GOP 10 s | **Non mesuré** — PC ce soir |
| Zéro-copie D3D11 | Explicitement non implémenté ; mesure seulement, gate futur −10 ms p95 (sonde #253) |

Référence latence (sonde #253, RTX 3070, 1080p60, 100 + 100 Takes) : premier repère
décodé **p95 73–78 ms en logiciel**, 153–163 ms en NVDEC (le décodeur matériel est plus
lent ici) ; le vidage NVENC prêt ne donne que +1,7 ms sur l'arrivée du paquet, sans gain
bout-en-bout démontré. Critère retenu partout : Take p95 ≤ 78 ms, gain < 10 ms = bruit.

## 3. Chiffres consolidés — deux colonnes

**Lire avant de comparer.** Les deux colonnes ne mesurent pas la même chose :
- **Colonne 1 — corpus compteur, phases 0–2 (borne supérieure).** Contenu quasi
  statique : 2,5 % de pixels changés en moyenne entre frames, ~2 % aux Takes, bande
  texte 560×120. Deux sous-régimes à ne pas mélanger : recherche initiale à **CBR
  6000k** (consigne, ~3 455 kbps réels) avec PSNR **agrégé MSE**, et phases 1–2 à
  **CBR 2500k** (~1 273 kbps réels) avec PSNR **moyenne par frame**. La même variante A
  vaut 56,27 dB en agrégat et 61,08 dB en moyenne par frame — c'est la méthode, pas
  le contenu (voir §9, D1).
- **Colonne 2 — corpus réel 30 s, Phase 5 v2.** 1280×720 @30 fps, 900 frames, 2 Takes
  (frames 300 et 600), mouvement moyen **5,18 %** de pixels changés, **88,7 % / 88,8 %
  aux Takes**. Fond « jeu » synthétique, caméra PiP 320×180 synthétique (stand-in),
  **overlay compteur Vision RÉEL** (bande 750×125 extraite des 60 vraies frames
  `frames-60`), titres/ticker synthétiques. Toutes les variantes : x264 CBR 2500k.
  PSNR 36,7–37,3 dB, SSIM 0,923 — le contenu réel est ~20 dB plus dur que le compteur.
  VMAF mesuré (modèle vmaf_v0.6.1, comparatif entre variantes seulement, modèle
  calibré 1080p appliqué à du 720p).

### 3.1 Par levier

| Levier | Corpus compteur, phases 0–2 (borne supérieure) | Corpus réel 30 s, Phase 5 v2 |
|---|---|---|
| **GOP Take-aware (B vs A)** : IDR forcées aux Takes, GOP 10 s | **−6,3 % débit** (1 192 vs 1 273 kbps, CBR 2500k, Phase 1) ; PSNR 61,26 vs 61,08 ; texte 56,27 vs 56,12 ; keyframes 0, 75, 150, 225. Mais PSNR après Take **inférieur** à A (58,2 / 61,5 / 62,7 vs 60,0 / 63,6 / 64,4) : IDR affamée sous CBR. À CBR 6000k (recherche) : −0,2 % seulement (3 449,2 vs 3 455,5 kbps). | **−0,84 % débit** (2 515,8 vs 2 537,2 kbps) ; PSNR 36,70 vs 36,89 (−0,19 dB) ; texte 34,67 vs 35,53 ; VMAF 96,55 vs 96,85 (−0,30). Reste : keyframes exactement sur les Takes (seek, segmentation) + qualité après Take légèrement meilleure (PSNR +0,17 / +0,35 dB, VMAF +0,25 / +0,42). Le CBR 2500k est saturé ici : le débit n'est plus la métrique discriminante. |
| **GOP 10 s + scenecut 40, sans forçage (M)** | **−9,1 % débit** (1 157,3 vs 1 273 kbps, Phase 2) ; PSNR 61,29 / texte 56,46 ; keyframes **[0] seulement** — scenecut muet sur les Takes Vision-like (1,85 % / 16,32 % / 1,82 % de pixels changés, sous le critère x264). M = O (scenecut 0) octet pour octet. M bat B après les Takes (+4,2 / +1,7 / +0,6 dB). Variante N (M + VBV 4000k) : 1 163,1 kbps, abandonnée. Variante Q (piège GOP 2 s simulé) : 1 284,6 kbps, **+11,0 % vs M**. | **M = B, à 2 décimales près** (débit, PSNR, SSIM, texte, après-Take, VMAF identiques) ; keyframes **0, 300, 600 — exactement comme l'IDR forcée**. Sur des coupes franches, le scenecut aligne les IDR tout seul. L'IDR forcée ne reste utile que comme garantie (coupe sans changement de pixels, fondu, scène identique) ou pour le seek exact. |
| **Réserve VBV 4000k (H = B + maxrate/bufsize 4000k)** | **Referme le creux IDR** (Phase 1) : après-Take +3,0 / +2,1 / +1,0 dB vs B (61,2 / 63,6 / 63,6), texte +1,02 dB (57,29 vs 56,27), global +0,84 dB. **Coût : le gain débit de B disparaît** (1 275,4 vs 1 192 kbps, retour au niveau de A). Variante I (5000k) ≈ H (1 273,4 kbps, 62,15 dB) : 4000k suffit. | **Aucun effet** : après-Take −0,04 / −0,01 dB vs B, texte −0,01 dB, VMAF −0,07 (96,48 vs 96,55), débit −0,5 %. L'IDR n'est plus affamée sur contenu réel. **Recommandation Phase 5 : abandonner la réserve VBV 4000k.** À re-mesurer seulement si une IDR affamée se mesure sur le PC. |
| **Preset medium (J)** | **Meilleur qualité/débit du banc compteur** (Phase 1, H + medium) : 1 068,3 kbps (**−16 % vs A**), PSNR 63,49, texte 58,53, après-Take 62,7 / 65,4 / 65,6 — mais **23,6 ips** sur la VM, sous 30 ips. Recherche initiale (CBR 6000k) : −32,1 % (2 347,1 kbps), texte +1,50 dB, 50,5 / 49,8 ips. | **Gain évaporé** : 2 503,9 kbps (**−1,3 % vs A**), PSNR 37,00 (+0,11 dB), texte 35,04 (**−0,49 dB vs A**), VMAF 97,11 (+0,26) — et **13,8 ips** sur la VM, sous le temps réel 30 fps. Ne justifie plus à lui seul un preset plus lent. Candidat record/VOD seulement, sauf ips ≥ 60 mesurés sur le PC. |
| **ROI texte seule (L)** | 1 380,1 kbps, PSNR 62,86, texte **60,14 (+3,87 dB vs B)**, après-Take 58,8 / 62,2 / 64,6, 31,3 ips (Phase 1, CBR 2500k). Recherche initiale : +3,7 dB texte à CRF 23 (+39,9 % bits), +2,97 dB à CBR 6000k (+14,8 % bits). | 2 516,6 kbps (**débit +0,03 % vs B**), PSNR 37,13, texte **38,98 (+4,31 dB vs B)**, VMAF 97,23 (+0,68 vs B), 41,9 ips. **Quasi gratuite.** |
| **ROI combinée texte + fond (K)** | 1 379,9 kbps (**+15,7 % vs B**), PSNR 60,07, texte **61,04 (+4,77 dB vs B**, +0,90 dB vs L au prix d'un global −2,79 dB), après-Take 56,3 / 58,5 / 61,6, 41,1 ips (Phase 1). Les deux ROI sont honorées dans ce build (ffmpeg 8.1.2 / libx264) — la conclusion « seule la première honorée » de la recherche initiale ne se reproduit pas. Redistribution, pas économie. | 2 513,3 kbps (**débit −0,1 % vs B**), PSNR 37,28, texte **43,51 (+8,84 dB vs B, +7,98 vs A)**, texte après Take +8,5 dB, VMAF **97,43, meilleure de toutes** (+0,88 vs B, +0,58 vs A), 19,9 ips. **Gagnant net du corpus réel, et gratuit en bits.** Réserve : VMAF min le plus bas (90,82, fond affamé ; p1 96,13, meilleur). À surveiller si le fond porte du jeu lisible. |
| **ROI fond seul (Prism v1, recherche initiale)** | Plein cadre +0,1 : **−28,9 % de bits** pour −2,58 dB texte à CRF 23 (N7) ; −2,6 dB texte mesuré en CRF sur corpus compteur (GO-LIVE). | Non re-mesuré sur le corpus 30 s. À re-mesurer sur vraie scène avant toute activation (le fond y porte du jeu lisible). |
| **AV1 logiciel (SVT-AV1 / libaom screen-content)** | Vraies frames Vision **1 s**, 720p60, 60 frames : x264 CBR 2500k 1 640 kbps, 51,66 dB ; **SVT-AV1 preset 8 CRF 32 : 558 kbps (−66 %), 53,80 dB (+2,1)** ; **libaom screen-content CRF 32 : 632 kbps (−61 %), 63,05 dB (+11,4)**. Contenu synthétique 10 s : SVT 252 kbps / 58,53 dB, libaom 225 kbps / 54,94 dB. Vitesses 3–6 fps sur 4 CPU : **hors live en logiciel**. | **Non re-tourné sur 30 s** (3–6 fps, hors live). Les −61/−66 % restent une borne supérieure sur 1 s de fond quasi statique. Re-mesure éventuelle en VOD seulement, pas pour le live du 15 janvier. |
| **AQ auto-variance (`aq-mode 3`, x264)** | +2,31 dB texte (56,84 vs 54,53) pour +12,6 % bits à CBR 6000k (F, recherche initiale). Knob non exposé dans Pulsar aujourd'hui. | Non re-mesuré sur 30 s. Jamais implémenté ni exposé (voir §8). |
| **x265 (référence hors scope Twitch)** | CRF 28 : 171 kbps, 47,25 dB, 9,5 fps ; keyframes forcées non propagées par ce build ffmpeg (seule la frame 0 est clé). À bitrate comparable : +0,67 dB vs x264 CRF 23. | Non re-tourné. Hors scope (Twitch = H.264). |
| **CRF 23 vs CBR (enregistrement/VOD)** | −69,7 % de bits (1 047,3 kbps) à SSIM 0,999 (recherche initiale). Inutilisable pour l'ingest Twitch (CBR exigé). | Non re-tourné. |

### 3.2 Tables complètes (pour référence, chiffres copiés)

**Corpus compteur, CBR 2500k, 10 s 720p30, Takes 75/150/225 (Phases 1–2) :**

| Variante | Débit | PSNR | Texte | Après-Take | Keyframes | Vitesse |
|---|---|---|---|---|---|---|
| A stock | 1 273 kbps | 61,08 | 56,12 | 60,0 / 63,6 / 64,4 | 0, 60, 120, 180, 240 | 52,9 ips |
| B Take-aware | 1 192 kbps | 61,26 | 56,27 | 58,2 / 61,5 / 62,7 | 0, 75, 150, 225 | 50,5 ips |
| H Take + VBV 4000k | 1 275,4 | 62,10 | 57,29 | 61,2 / 63,6 / 63,6 | 0, 75, 150, 225 | 39,1 ips |
| I Take + VBV 5000k | 1 273,4 | 62,15 | 57,24 | 61,7 / 64,0 / 63,8 | 0, 75, 150, 225 | 39,4 ips |
| J H + medium | 1 068,3 | 63,49 | 58,53 | 62,7 / 65,4 / 65,6 | 0, 75, 150, 225 | 23,6 ips |
| K ROI combinée | 1 379,9 | 60,07 | 61,04 | 56,3 / 58,5 / 61,6 | 0, 75, 150, 225 | 41,1 ips |
| L ROI texte seule | 1 380,1 | 62,86 | 60,14 | 58,8 / 62,2 / 64,6 | 0, 75, 150, 225 | 31,3 ips |
| M GOP 10 s + sc40 | 1 157,3 | 61,29 | 56,46 | 62,4 / 63,3 / 63,3 | [0] | — |
| N M + VBV 4000k | 1 163,1 | 61,23 | 56,38 | 62,4 / 63,2 / 63,2 | [0] | — |
| O GOP 10 s + sc0 | 1 157,3 | 61,29 | 56,46 | identique à M | [0] | — |
| Q GOP 2 s + sc40 (piège) | 1 284,6 | — | — | — | 0, 60, 120, 180, 240 | — |

**Corpus réel 30 s v2, CBR 2500k, 720p30, Takes 300/600 (Phase 5) :**

| Variante | Débit | PSNR | SSIM | Texte | Après-Take | VMAF | VMAF min / p1 | Keyframes | Vitesse |
|---|---|---|---|---|---|---|---|---|---|
| A stock | 2 537,2 | 36,89 | 0,92341 | 35,53 | 37,14 / 37,07 | 96,85 | 92,36 / 95,90 | toutes les 60 | 39,7 ips |
| B Take-aware | 2 515,8 | 36,70 | 0,92335 | 34,67 | 37,31 / 37,42 | 96,55 | 92,36 / 95,51 | 0, 300, 600 | 41,7 ips |
| M GOP10 sc40 | 2 515,8 | 36,70 | 0,92335 | 34,67 | 37,31 / 37,42 | 96,55 | 92,36 / 95,51 | 0, 300, 600 | 41,9 ips |
| H Take+VBV4k | 2 503,1 | 36,70 | 0,92333 | 34,66 | 37,27 / 37,41 | 96,48 | 92,36 / 95,45 | 0, 300, 600 | 34,4 ips |
| J medium | 2 503,9 | 37,00 | 0,92503 | 35,04 | 37,44 / 37,70 | 97,11 | 91,54 / 95,67 | 0, 300, 600 | 13,8 ips |
| K ROI combinée | 2 513,3 | 37,28 | 0,92418 | 43,51 | 37,61 / 37,63 | 97,43 | 90,82 / 96,13 | 0, 300, 600 | 19,9 ips |
| L ROI texte seul | 2 516,6 | 37,13 | 0,92398 | 38,98 | 37,52 / 37,57 | 97,23 | 92,47 / 95,80 | 0, 300, 600 | 41,9 ips |

VMAF après Take 300/600 : A 97,57 / 97,09 ; B 97,82 / 97,51 ; M 97,82 / 97,51 ;
H 97,77 / 97,46 ; J 97,87 / 97,83 ; K 98,05 / 97,82 ; L 98,13 / 97,86.
Texte après Take 300/600 : A 37,48 / 37,59 ; B 37,49 / 37,93 ; M 37,49 / 37,93 ;
H 37,51 / 37,84 ; J 38,06 / 38,44 ; K 45,96 / 45,95 ; L 42,20 / 42,19.
Le classement VMAF confirme le classement PSNR (K > L > J > A > B = M > H), avec une
nuance : B/M/H sont en dessous de A en VMAF global (−0,30/−0,37) malgré un débit égal
— le GOP long propage l'erreur plus longtemps sur contenu bruité — mais au-dessus de A
juste après les Takes (+0,25/+0,42).

## 4. Corrections majeures (ce que les phases suivantes ont renversé)

1. **« Encodeur figé x264 » — faux.** L'ADR 004 est implémentée dans le stub actuel :
   `PULSAR_VIDEO_ENCODER` (x264/nvenc/qsv/amf/auto), `PULSAR_VIDEO_RATE_CONTROL`
   (CBR/VBR/CQP), `PULSAR_VIDEO_PROFILE`, `PULSAR_VIDEO_KEYINT_SEC` (0–20), presets
   par famille (NVENC p1–p7 défaut **p5**, QSV TU1–TU7, AMF speed/balanced/quality),
   repli x264 byte-identique. Seule la famille AV1 manque dans `resolveEncoderId`.
2. **« Forcer IDR via l'API libobs » — faux pour ce fork.** `obs_encoder_request_keyframe`
   n'existe ni dans le fork ni en amont OBS 32.2.2 (un callback du même nom a existé en
   2014 puis été retiré). Le patch 62 est une API nouvelle propre à Pulsar, pas un backport.
3. **« Le scenecut n'alignera jamais les IDR sur les Takes » — artefact du corpus
   compteur.** Phase 2 : keyframes `[0]` seulement, Takes ~2 % de pixels changés, aucun
   seuil (10, 0, sans zerolatency) ne les aligne. Phase 5 : sur des coupes franches
   (88,7 % / 88,8 % de pixels changés), M = B, keyframes 0, 300, 600. **GOP 10 s +
   scenecut 40 suffit sur un live réel ; l'IDR forcée devient une garantie, pas la voie
   principale.** Réserve : une coupe subtile (changement de titre seul) ne déclenchera
   pas le scenecut — à mesurer sur une vraie scène Vision.
4. **« Seule la première ROI est honorée » — non reproduit.** Recherche initiale (CLI
   ffmpeg, deux `addroi` chaînés) : N1/N3/N4 se comportent comme une seule ROI. Phase 1 :
   K ≠ L (texte +0,90 dB, global −2,79 dB) — le second `addroi` est honoré dans ce build.
   Phase 5 : K ≠ L confirmée (+8,84 vs +4,31 dB). La carte combinée est mesurée, plus
   extrapolée.
5. **ROI : de redistribution coûteuse à gagnant net gratuit.** Phase 1 : K +4,77 dB texte
   pour +15,7 % de bits. Phase 5 : K +8,84 dB pour −0,1 % de bits, L +4,31 dB pour
   +0,03 %. Sur contenu réel, le fond est déjà cher : on ne fait que réallouer.
6. **Réserve VBV 4000k : du remède au rien.** Phase 1 : +2–3 dB après-Take sur compteur.
   Phase 5 : −0,04/−0,01 dB sur contenu réel. **Abandonnée.** Le creux post-Take des
   phases 0–1 venait du contenu trivial (IDR énorme vs P-frames minuscules).
7. **Preset medium : du meilleur levier au non-levier.** −32 % (CBR 6000k) → −16 %
   (CBR 2500k compteur) → −1,3 % (corpus 30 s réel), texte −0,49 dB vs A, 13,8 ips.
8. **« ROI QSV impossible, refus gracieux attendu » — faux sur le chemin principal.**
   Les 6 infos QSV v2 (H.264, AV1, HEVC, tex + soft) déclarent **déjà**
   `OBS_ENCODER_CAP_ROI` au pin `bd73b922` ; le stub essaie `obs_qsv11_v2` d'abord.
   **La ROI QSV fonctionne déjà aujourd'hui via v2, sans aucun changement au fork.**
   Seules les 2 infos v1 dépréciées ne le déclarent pas (patch 2 lignes, 0066).
9. **Pièges NVENC corrigés (Phase 2) :** `PULSAR_NVENC_LOW_LATENCY=1` force tune
   **`ull`**, pas `ll` ; `=0` = profil qualité ; non défini = activé (ull). Preset
   NVENC par défaut **p5, pas p7**. Le spawn de validation est p5/ull (défaut réel).
10. **Numérotation des patches — levée (Phase 5) :** le patch IDR est le fichier
    `0065` (62e patch), le patch QSV v1 est le fichier `0066` (63e patch). L'ambiguïté
    « n° 62 / 63 » des rapports phases 2–3 est close.
11. **DRAFT Phase 1 ne compile pas** (Phase 2) : il appelait `videoEncoder_` dans
    `OnDualLaneCutCommitted`, or ce membre appartient à `PulsarRuntimeTelemetry`, pas à
    `PulsarFrontendAPI`. Corrigé dans le patch Phase 2. De plus, `videoEncoder_` est null
    sans traçage (`initialize()` retourne tôt si `PULSAR_TRACE_*` est absent, avant
    l'assignation) — le patch retient l'encodeur dans le chemin early-return.
12. **Hypothèse d'appariement Solar — fausse (Phase 5) :** `ownerPath` ne porte jamais
    de segments LSML, aucun reçu Vision ne porte d'identifiant LSML. Les rects viennent
    du document LSML, la projection ne fait que borner. `resolveChangedRects` est écrite
    sur cette base corrigée.

## 5. Les voies — état par voie

### 5.1 Voie 0 — GOP 10 s + scenecut (filet)

- **Principe :** `PULSAR_VIDEO_KEYINT_SEC=10` (600 frames @60 ips), scenecut x264 seuil
  40 (implicite, sans knob), aucun forçage. `KEYINT_SEC=0` = GOP 250 frames, pas infini.
- **Piège réel et corrigé :** `applyX264Defaults` code `keyint_sec=2` en dur **et** le
  parse de `PULSAR_VIDEO_KEYINT_SEC` vit à l'intérieur du `if (!encoderFallback)`,
  donc jamais exécuté en repli. Correctif 3 hunks (+13/−9 annoncés Phase 3, **+22/−11
  mesurés à l'intégration Phase 4** — voir §9, D13) : parse remonté avant le `if`,
  repli passe `keyintSec` et loggue `x264 fallback: keyint_sec=%d`. Env absente →
  repli byte-identique. Simulation du piège (variante Q) : +11,0 % de débit vs M.
- **État :** code en branche `pulsar-gop10`, patch document non appliqué au stub dans
  la branche (stub octet-identique à main — **à appliquer sur le PC avant tout build**).
  Rollback = retirer l'env + respawn. Risque principal : **ingest Twitch** — GOP 10 s
  hors recommandation 2 s, jamais testé en réel.

### 5.2 Voie 1 — Patch libobs n° 62, IDR exacte au Take (solution de fond)

- **Principe :** nouvelle API publique `obs_encoder_request_keyframe()` + callback
  `request_keyframe` ajouté en fin de `struct obs_encoder_info` (append-only, ABI
  prouvée : `REGISTER_OBS_DEF` copie au plus `size` octets, modules stock sûrs).
  Câblage x264 (`pic.b_keyframe = 1`, consommation unique, pas au flush) et NVENC
  (`NV_ENC_PIC_FLAG_FORCEIDR` dans `nvenc_encode_base`, unique funnel des 3 chemins,
  6/6 infos). Pas de nouveau bit de cap, pas de `resetEncoder`, pas de reconfigure.
- **Fichier :** `0065-feat-libobs-encoder-request-keyframe.patch` (86 insertions,
  6 fichiers) — fichier `0065`, pas `0062` (`patches/0062-*` existe déjà, audio NVIDIA).
- **Vérifié :** `git apply --check` / `git apply` / `git am` OK au pin `bd73b922` ;
  `check_patch62.py` 30/30 arbre patché, 32/32 pristine ; harnais C11 11/11
  (consommation unique, flush, coalescence, dispatch NULL, 200 000 set/consume
  concurrents, 0 crash).
- **Risque de build ouvert :** `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans les
  en-têtes du SDK NVENC vendu (absents du repo) — sinon échec sur `nvenc.c`.
- **Exclu de l'intégration Phase 4** (conflit d'ancre précis : hook stub `@@ -6030`,
  bloc reconfigure à cet emplacement sur l'intégré :6403–6407 ; redondance IDR avec
  la voie 3 ; hook incompilable contre libobs stock). **Conflit résolu en Phase 5**
  par le dispatcher unifié (§5.4). Ne doit pas retarder le live : la voie 0 tient le
  15 janvier sans lui. Maintenance : ~30 min/rebase sans conflit, 2–4 h avec conflit.

### 5.3 Voie 2 — Recréation d'encodeur au Take — REJETÉE pour le live

- **Verrou libobs prouvé :** `obs_output_set_video_encoder2` refuse si la sortie est
  active (`obs-output.c:1024-1030`) — swap à chaud impossible, il faut arrêter les
  3 sorties. Latence : secondes de blackout, RTMP reconnect, split record, replay
  vidé. Réservée au démarrage / entre deux lives.

### 5.4 Voie 3 — Reconfigure NVENC, IDR 0–1 frame (tactique, sans patch libobs)

- **Principe :** au Take commité, `obs_encoder_update()` avec settings vides → libobs
  défère (`reconfigure_requested`, `obs-encoder.c:561`) → consommé au début du prochain
  `do_encode()` (`:1406-1409`) → `nvenc_update()` reconfigure avec `resetEncoder=1` +
  `forceIDR=1` (fork `nvenc.c:109-110`). **IDR 0–1 frame après le Take (0–17 ms @60
  fps)**, sans patch libobs, sans arrêter les sorties, encode-once/fan-out préservé.
- **Implémentation :** stub seul +94/−1 lignes, opt-in défaut off
  (`PULSAR_TAKE_IDR_RECONFIGURE=1`, boot-fixed), 3 `std::atomic<bool>` (famille +
  rate-control capturés au setup, CQP ne fuit jamais), fail-open (désarmé, encodeur
  null, non-NVENC, CQP → no-op + log). Non-couverture délibérée : changements de
  scène same-lane ne sont pas des Takes → pas d'IDR.
- **Vérifié :** harnais g++ (`-Wall -Wextra`, 0 warning) ALL CHECKS PASSED ;
  `check_reconfigure.py` 16/16 patché, 4/16 main pristine (contrôle négatif attendu).
- **Risques E1–E5** (références/frames en vol, VBV réinitialisé ⇒ IDR affamée possible,
  resets répétés, course ⇒ glissement d'une frame, échec silencieux driver) —
  inexistants quand désarmé. Dette : dépend d'un comportement NVENC non documenté
  comme API — si NVIDIA le change, le détour meurt silencieusement (le live continue
  sur GOP + scenecut). **10 critères PC, un seul échec = abandon, retour voie 0.**

### 5.5 Dispatcher IDR unifié (Phase 5) — le conflit patch 62 × reconfigure est résolu

- **Branche** `Anaïs-Recherche-pulsar-idr-unified`, tête `c2a26c17`. Dispatcher unique
  dans `OnDualLaneCutCommitted` : un seul site d'appel, sélection par
  `PULSAR_TAKE_IDR_MODE=patch62|reconfigure|off`, **défaut `off`** (comportement
  identique à main sans la variable). Alias historique `PULSAR_TAKE_IDR_RECONFIGURE=1`
  → `reconfigure` quand MODE est absente (compatibilité pack PC phase 4) ; MODE gagne
  sinon. **Une seule IDR par Take, par construction** : garde-fou atomique
  `takeIdrServedFrameId.exchange(frameId)` (double dispatch = no-op), une tentative
  refusée ne déclenche jamais l'autre mécanisme.
- **Patch 0065 v2 (+6 lignes) :** `#define OBS_ENCODER_REQUEST_KEYFRAME 1` dans
  `libobs/obs.h` — lève le blocage « hook incompilable contre libobs stock » : le stub
  compile contre stock dans tous les modes (warning au boot si `mode=patch62` sans
  fork reconstruit). Stub +224/−1 vs main. ROI et GOP 10 non touchés.
- **Vérifié :** `check_idr_unified.py` 30/30 unifié, 30/30 main pristine ; harnais C++
  g++ `-Wall -Wextra -Werror`, 0 warning : 28/28 (variante fork), 27/27 (variante
  stock) ; `git apply --check` + application réelle octet-identique, `git am` OK v2.
  Replays documentés (deltas voulus) : `check_reconfigure.py` 14/16, `check_patch62.py`
  26/28 (fork P01–P17 18/18).
- **Non couvert :** fusion GOP 10 × dispatcher (travail d'intégration ultérieur, voir
  §8) ; choix du mode par défaut pour le live (décision opérateur après preuves PC).

### 5.6 ROI Solar — voie principale

- **Côté Pulsar (commun Solar/Prism, octet-identique) :** vendor `pulsar:SetSceneHints`
  (fail-open), pont proc `pulsar_scene_hints_set`, `obs_encoder_add_roi()` /
  `clear_roi()` dans `PulsarRuntimeTelemetry`, hook `refreshEncoderRoiOnTake` dans
  `OnDualLaneCutCommitted`, `clear_roi()` inconditionnel à chaque Take. Règles : max
  16 régions, `|priorité| ≤ 0,3` (rejet entier si dépassé au contrat ; clamp à ±0,3
  côté stub dans `(0,3 ; 0,5]`, rejet au-delà de 0,5), côtés ≥ 16 px, `frame_id`
  monotone, TTL 500 ms, hint absent/malformé/périmé → encodeur inchangé. `cut`
  informatif seulement ; `complexity` stockée, inutilisée (M4/M5). Carte par défaut :
  qoffset texte −0,1 / fond +0,1 = priorités libobs texte **+0,1** / fond **−0,1**
  (signe opposé, piège documenté), opt-in `PULSAR_SCENE_HINTS_DEFAULT_MAP=1` (défaut off).
- **Côté Solar (Phase 5, tête `6cc11ca0`) :** `resolveChangedRects` **écrite**
  (`src/engine/scene-hints-resolver.ts`) — marche de mise en page LSML
  (frame/stack/repeat + bindings géométrie), appariement ops → nœuds, classification
  texte (nœud texte ou bbox texte dominante > 50 %, sinon background), déduplication
  et bornage au viewport, fail-open strict. **Émetteur câblé** dans
  `NativeLsdpRuntime` (chemins scalaire + complet, `cut: isSceneCut(rendering)`), gate
  opt-in via `MountOptions.sceneHints`, fail-open conservé. Correctif : `emitChange`
  avec `frameId: -3` émettait un hint au lieu de `null`. Monotonie garantie après
  resync (séquence LSDP peut repartir de zéro, l'émetteur garantit
  `max(séquence, dernierÉmis + 1)`).
- **Mesuré (Phase 5, Node 24, toolchain présente) :** tests ciblés 126/126 (émetteur
  28, résolveur 36, runtime 41, composition 21) ; **suite complète 610/611**, seul
  échec = flake connu `native-state` (timeout même à 30 s, fichier jamais touché,
  26/26 isolé) ; baseline main 537/537. Couverture mes fichiers 100/100/100 ;
  **globale 80,85 % lignes — seuil 100 % non atteint mais pré-existant** (baseline
  main `c71eab93` à 79,65 %). Typecheck exit 0 ; lint mes 10 fichiers exit 0 ;
  `npm run lint` complet échoue sur 1 erreur pré-existante (`bench.mjs:49`, reproduite
  sur main pristine, hors périmètre).
- **Reste :** round-trip Solar → Pulsar (`accepted: true` / `applied_regions`), PSNR
  bande texte pour valider l'hypothèse A1 (repeat-dans-stack), latence Take p95 ≤ 78 ms.
  Décisions ouvertes : qui fournit URL + mot de passe obs-websocket à Solar ; rects
  sans projection native (géométrie LSML dans `native-document.ts`, ne pas inventer) ;
  classification texte vs autre ; lanes A/B — émetteur sur la lane Program seulement.
  Point délicat : une ROI mal placée flouterait le texte au mauvais endroit — à prouver
  sur vraie scène avant tout opt-in. Sans câblage, ce chantier ne change rien au live
  (le câblage est fait en Phase 5, la preuve vraie scène reste à jouer).

### 5.7 ROI Prism — filet activable

- **Côté Prism (Phase 5, tête `5b5d9e40`) :** `PulsarSceneHintsEmitter` — émet
  `SetSceneHints` après chaque Take vérifié, `frame_id` exact du `TakeCommitted`,
  `cut: true`, viewport lu sur `pulsar:GetVideoSettings` et mis en cache par
  `runtimeInstanceId`, validation miroir du contrat, fail-open strict, gate
  `PRISM_SCENE_HINTS_EMIT=1` défaut off. Câblage `antenna-arm.ts` (appel après le
  journal `sent` dans `send()`, chemin Take non modifié).
- **Extension Phase 5 :** régions texte **déclarées et bornées** — env
  `PRISM_SCENE_HINTS_TEXT_REGIONS` (JSON `[{top,bottom,left,right}]`, parsée au boot,
  15 max, côtés ≥ 16 px, classe forcée `text`, priorité forcée **+0,1**, entrée invalide
  droppée seule, JSON malformé = fond seul). Fond plein cadre (−0,1) + textes (+0,1),
  triés fond-d'abord, clampés au viewport, plafond 16 régions. Voie future : plan
  Solar /3 via le même `textRegionsProvider`, sans changement de contrat Pulsar.
  **Interlock un-seul-émetteur :** `PRISM_SCENE_HINTS_SOLAR_ACTIVE=1` → zéro appel
  obs-ws, raison `solar emitter active`. Sources texte vérifiées dans le code : plan
  Solar /1-/2 = capture/solarBand/group uniquement, sans classe texte ; document de
  scène Prism = modèle d'authoring rendu par Vision (« all layout geometry remains
  owned by Vision ») ; Orion = process manager sans géométrie texte.
- **Mesuré :** harnais Node **18/18** (9 v1 + 9 nouveaux) ; `tsc --noEmit` strict
  TS 5.9.3 **0 erreur** dans les fichiers touchés (13 erreurs pré-existantes dans
  2 fichiers frères non touchés, prouvées identiques par contrôle négatif) ; Prettier
  propre. Une vraie erreur de type (`applied_regions` possiblement `undefined`) trouvée
  par tsc et corrigée (Phase 3).
- **Règle v1, sans exception : un seul émetteur actif à la fois.** Solar OU Prism,
  jamais les deux. Le pack PC teste Solar d'abord, puis Prism après arrêt complet de
  l'émetteur Solar. **Ne pas vendre la variante Prism comme le gain +3,7 dB : ce gain
  exige l'émetteur Solar.** Les régions déclarées sont statiques — une région mal
  placée boosterait la mauvaise zone : preuve A/B fond + texte sur vraie scène (x264
  + NVENC H.264, VMAF) avant toute activation live.

### 5.8 Cap ROI QSV — fermé, rien à faire pour le live

- **Fait (Phase 5) :** patch appliqué comme fichier fork
  `0066-fix-obs-qsv11-roi-cap-v1.patch` (**63e fichier**, hunks octet-identiques au
  patch Phase 3 — exactement 2 lignes changées, infos v1 `:1299` et `:1323`).
  Entrée `LIBOBS-CHANGES-0066-entry.md` prête à coller (compteurs 62 → 63). Le patch
  n'entre dans `patches/` du fork qu'au build Windows — le fork obs-studio n'a pas été
  touché depuis ici.
- **Preuve (rejouée au pin `bd73b922`, fichiers re-téléchargés) :**
  `check_roi_qsv.py --expect pristine` 8/8, `--expect patched` 8/8 (8/8 infos déclarent
  ROI) ; `patch --dry-run` OK, application réelle OK, `git apply` indépendant →
  octet-identique (sha256 `16704e87…`) ; `patch -R` → retour pristine octet-identique ;
  contrôle négatif 6/8, exit 1 (voir §9, D14). Backend partagé v1/v2 : même
  `obs_qsv_create_h264` / `obs_qsv_create_tex`, même `obs_qsv_setup_rois`, même backend
  `MFX_EXTBUFF_ENCODER_ROI` / `MFX_ROI_MODE_QP_DELTA`.
- **Bloqué :** machine Intel avec iGPU requise — **le PC RTX 3070 n'a pas de QSV**.
  Risques pré-existants hors scope : delta `-51` aussi appliqué à AV1 (ToDo amont) ;
  rejet MFX hypothétique = frame échouée, jamais observé, déjà possible sur v2.

### 5.9 AV1 — état

- **Logiciel (mesuré, borne 1 s) :** §3.1. Hors live (3–6 fps). Cible VOD éventuelle :
  SVT-AV1 preset 6–8, CRF 30–32 ; libaom screen-content (`enable-intrabc`,
  `enable-palette` ; SVT `--scm`, attention `--scd` détecte mais n'insère pas de
  keyframes).
- **NVENC AV1 (matériel) : impossible sur RTX 3070.** Exige Ada RTX 40 (NVENC 8e gén.)
  ou Blackwell RTX 50. Aucun pilote ne peut l'ajouter. Cible long terme : NVENC AV1
  preset p7, tune hq, `-cq 30`, 10-bit, repli H.264 obligatoire (Twitch ingest AV1 en
  déploiement progressif) ; alternative QSV AV1 (Arc / Core Ultra). **Aucune commande
  NVENC AV1 dans aucun pack PC** — seule la preuve d'absence (§7, phase Prereqs).
- **VVC / AV2 : veille seulement.** VVC 5–15 % devant AV1 mais zéro navigateur, encodeurs
  logiciels un ordre plus lents ; AV2 spec 1.0.0 du 28 mai 2026, ~30 % devant AV1
  annoncés, YouTube début 2027, aucun décodeur matériel grand public. Réévaluer fin 2027.

### 5.10 Zéro-copie D3D11, SVC, divers

- **Zéro-copie :** non implémenté, aucun knob, mesure seulement (télémétrie patch 0016,
  CPU par delta, nvidia-smi, gate futur −10 ms p95). Le chemin NVENC est déjà alimenté
  en textures D3D11, mais supprimer la copie sans protocole de durée de vie serait
  incorrect (texture empruntée réutilisable par le producteur). Surfaces possédées /
  fences = travail distinct, sans gain mesuré. Aucune décision le soir du test PC.
- **SVC / couches temporelles :** SVT-AV1 `hierarchical-levels=3` coûte ~2 dB à débit
  égal (56,57 vs 58,53 dB) — la scalabilité n'est pas gratuite. Ne pas poursuivre la
  SVC spatiale AV1 pour le live Twitch (support lecteur faible) ; garder les couches
  temporelles comme option d'enregistrement. Piste réaliste : ladder NVENC
  multi-sessions (coût GPU marginal).
- **Échelle multi-renditions x264 CRF 23 :** 720p + 480p = 11,1 s CPU pour 2 renditions,
  505 Ko au total (recherche initiale).

## 6. Branches et têtes — état final

Main Pulsar `66bff3f3` inchangée (vérifiée à chaque phase). Main Solar `c71eab93`,
main Prism `e00c8533` inchangées. Pin libobs `bd73b922` (OBS 32.1.2, 61 patches).

| Branche | Tête | Contenu |
|---|---|---|
| `Anaïs-Recherche-pulsar-encoder-gop-av1` (Pulsar) | `d16b974f` (ex-`1b5583c3` Phase 2, ex-`3380083e` Phase 1) | Recherche + bancs Phases 1–2 + corpus 30 s / VMAF Phase 5 (8 fichiers, 1 commit groupé) |
| `Anaïs-Recherche-pulsar-idr-patch62` (Pulsar) | `2e854151` (8 fichiers, 8 commits) | Patch fork 0065 v1 + hook stub (stub = main dans cette branche — patch document à appliquer) |
| `Anaïs-Recherche-pulsar-idr-reconfigure` (Pulsar) | `76a5b88c` (6 fichiers, 6 commits) | Stub patché, voie 3, opt-in `PULSAR_TAKE_IDR_RECONFIGURE=1` |
| `Anaïs-Recherche-pulsar-idr-unified` (Pulsar) | `c2a26c17` (2 commits : code `62e3be72`, docs `c2a26c17`) | **Dispatcher unique patch62/reconfigure/off + patch 0065 v2** — résout le conflit Phase 4 |
| `Anaïs-Recherche-pulsar-roi-solar` (Pulsar) | `ad18b4b7` (9 commits) | Vendor + add_roi/clear_roi + header (code Pulsar commun, octet-identique Prism) |
| `Anaïs-Recherche-pulsar-roi-solar` (Solar) | `6cc11ca0` (ex-`f0b93b9d` Phase 3 ; +11 commits Phase 5) | Émetteur + `resolveChangedRects` + câblage `NativeLsdpRuntime` |
| `Anaïs-Recherche-pulsar-roi-prism` (Pulsar) | `dc6483d7` (8 commits) | Vendor + add_roi/clear_roi (port Phase 2) |
| `Anaïs-Recherche-pulsar-roi-prism` (Prism) | `5b5d9e40` (ex-`3ed6d9aa` Phase 3 ; +4 commits Phase 5) | Émetteur + textRegions déclarées + interlock + câblage `antenna-arm.ts` |
| `Anaïs-Recherche-pulsar-gop10` (Pulsar) | `31f63b67` (8 fichiers, 8 commits) | Correctif `applyX264Defaults` (patch document, stub = main — à appliquer) |
| `Anaïs-Recherche-pulsar-roi-qsv` (Pulsar) | `ece1fc2f` (ex-`cfd72892` Phase 3 ; tête de contenu `db4a7348`) | Patch fork 0066 appliqué comme fichier (2 lignes, v1 dépréciée) |
| `Anaïs-Recherche-pulsar-encoder-validation` (Pulsar) | `d4c762c8` (2 commits : `76f5f1ee` intégration, `d4c762c8` pack PC) | Intégration GOP 10 + reconfigure + ROI + pack PC complet (patch 62 exclu) |

**Attention — 3 branches ont un stub octet-identique à main** (md5 `76737d4942…`,
blob `a80a4c5b`) : `idr-patch62`, `gop10`, `roi-qsv`. Leurs patchs existent comme
**documents non appliqués** ; **étape 1 sur le PC = appliquer ces patchs avant tout
build**, sinon le build MSVC compilera du code main. Branches `idr-reconfigure`,
`roi-solar`/`roi-prism` et `idr-unified` contiennent bien le code patché.
La branche d'intégration `d4c762c8` **ne contient pas** le dispatcher unifié Phase 5
(fusion GOP 10 × dispatcher non faite — voir §8).

Vérificateurs rejoués sur l'intégré Phase 4 : `check_gop10_fix.py` 12/12,
`check_reconfigure.py` 16/16, `check_roi_phase2.py` 11/11 (dont P2-10),
`check_roi_libobs.py` **9/11** (ROI-6 + IDR-3 FAIL = effets voulus de l'intégration),
`check_patch62.py` **25/28** (18/18 fork PASS, 3 échecs = hook stub exclu).

## 7. Ce qui attend le PC ce soir — LISTE FERMÉE

PC : Desktop-6DJBJGG, RTX 3070, test Vision (`e35be22`) **avant** le pack. Durée pack :
~1 h 15–1 h 30 (bench après le test Vision). Point d'entrée unique :
`docs/encoder-bench/phase4-validation/pc-pack/run-pc-validation.ps1` (502 lignes,
phases Prereqs / Av1Proof / Matrix / Builds / Gop10 / IdrReconfigure / IdrPatch62 /
RoiSolar / RoiPrism / Latency / Report / All ; logs + `verdicts.json`), avec
`probe_keyframes.ps1`, `measure_quality.ps1` (copie octet-identique du script Phase 2),
`RESULTS-TEMPLATE.md`, `source_lossless.mkv` (10 s, 720p30, Takes 75/150/225 — local,
non poussé, régénérable). Prérequis exacts : Windows 10/11, PowerShell 5.1+, Git,
`C:\bench\pulsar`, pilote NVIDIA + `nvidia-smi`, ffmpeg full + ffprobe (Gyan full,
`libvmaf` + modèles, sinon VMAF = ABSENT), MSVC VS 2022 + CMake + Qt + dépendances OBS
32.1.2, Node.js 24 + npm, chaîne Electron Prism, checkouts Pulsar main `66bff3f3` /
Solar `c71eab93` / Prism `e00c8533`, scène live réelle (jeu + caméra + overlay texte,
2 Takes min). **Les scripts n'ont jamais été exécutés** (pas de PowerShell dans la VM) ;
accolades 95/95, crochets 41/41 vérifiés ; à lancer une fois sur la variante A avant le
batch. Le script refuse de mesurer la latence sans la commande exacte de la sonde #253
(lue dans le checkout, rien inventé).

Rien d'autre ne doit rester faisable ici pour ces items : ils exigent tous le PC
(MSVC, GPU, scène réelle) ou une machine Intel pour QSV.

### 7.1 Builds MSVC

1. **Appliquer d'abord les patchs des 3 branches à stub = main** (patch 62 : fichier
   0065 dans `patches/` + `stub-take-hook.patch` — ou, de préférence, la **v2** du
   0065 depuis la branche unifiée ; GOP 10 : `pulsar-frontend-stub-gop10-fallback.patch` ;
   QSV : non applicable sur ce PC), sinon le build compilera du code main.
2. Build du stub intégré (GOP 10 + reconfigure + ROI, branche `d4c762c8`) **et** du stub
   unifié (dispatcher, branche `c2a26c17`, 3 modes) ; build Prism ; `npm test` /
   `typecheck` / `lint` Solar (le lint complet échouera sur l'erreur pré-existante
   `bench.mjs:49` — attendue).
3. Risque n° 1 (STOP explicite dans le pack) : `NV_ENC_PIC_FLAG_FORCEIDR` doit
   résoudre dans les en-têtes du SDK NVENC vendu — si le build échoue là-dessus, noter
   l'erreur exacte, prévenir le coordinateur, pas de contournement dans le patch.
4. Ordre recommandé : gop10 → reconfigure → patch62 → ROI Solar puis Prism, un seul
   émetteur actif.

### 7.2 100 Takes par voie IDR

- **Voie 3 reconfigure — 10 critères, tous obligatoires sauf 8/9 si non applicables :**
  (1) build MSVC OK ; (2) log boot `[pulsar-take-idr] reconfigure detour ARMED
  (family=nvenc rate_control=CBR ...)` ; (3) **100 Takes : keyframes aux `frameId`
  des Takes, tolérance ±1 (idéal ±0)** ; (4) **0 frame perdue / Take** ; (5) durée
  reconfigure < 5 ms (estimée) ; (6) PSNR 10 frames après Take ≥ variante H, débit
  instantané à l'IDR ≤ maxrate ; (7) Takes rapprochés (toutes les 2 s) : PSNR global
  vs GOP 10 s sans reconfigure, pas de dégradation > 0,5 dB ; (8) CQP : no-op vérifié
  (aucune keyframe forcée, log `skipped (CQP)`) ; (9) x264 : no-op vérifié (log
  `skipped (encoder is not NVENC)`) ; (10) **latence Take p95 ≤ 78 ms**. **Un seul
  critère en échec = détour abandonné, retour voie 0.**
- **Voie 1 patch 62 :** 100 Takes **par encodeur** (x264, NVENC H.264, NVENC HEVC),
  keyframes vs `frameId` ±1, idéal ±0 ; QSV → `false` + log sans crash (non applicable
  sur ce PC) ; débit/PSNR vs variante B ; latence Take p95 ≤ 78 ms, 1080p60 ; test ABI
  (module stock face à la libobs patchée → enregistrement normal, `request_keyframe`
  NULL). Si build ou mesures échouent : abandon pour le live, retour voie 0.
- **Dispatcher unifié (Phase 5) :** 100 Takes **par mode** (`patch62`, `reconfigure`,
  `off`), fork rebuildé avec la **v2** du patch 0065 (pas la v1) ; build stock dans les
  3 modes (patch62-stock = warning + no-op sans crash) ; cas limites (Takes rapprochés,
  double commit, rollback, CQP/x264 no-op) ; keyframes ±1, p95 ≤ 78 ms, 0 frame perdue.
- **Voie 0 GOP 10 :** spawn x264 `KEYINT_SEC=10` → log `keyint: 600` (@60 ips) /
  `keyint: 300` (@30 ips) ; si `keyint: 120` → env non pris → NO-GO, investiguer.
  Keyframes sur vraie scène : `[0]` seul sur contenu Vision-like (scenecut muet =
  **résultat attendu, pas un échec**) ; IDR sur coupe massive = OUI attendu. Preuve du
  correctif repli : spawn famille GPU indisponible + `KEYINT_SEC=10` → log
  `x264 fallback: keyint_sec=10` ET `keyint: 600` (au lieu de 120 sans correctif).
  Débit ≈ −9 % vs GOP 2 s sur même scène (Linux : 1 157 vs 1 273 kbps). Latence Take
  p95 ≤ 78 ms.

### 7.3 Round-trips ROI + preuve vraie scène

- **ROI Solar :** préalables `npm test` + `typecheck` + `lint` verts (branche Solar
  `6cc11ca0`) ; round-trip : hint nominal → `{"accepted": true, "applied_regions": 2,
  "reason": "ok"}`, log `[pulsar-scene-hints] applied=2/2 frame_id=...`, snapshot
  `valid=true, applied_regions=2`. Rejets fail-open 2a–2k : `accepted=false`,
  `applied_regions=0`, encodeur strictement inchangé, puis renvoi nominal accepté.
  TTL 500 ms : hint expiré après 600 ms sans envoi → `expired=1`, Take n'applique rien.
  **Preuve A/B vraie scène (x264 ET NVENC H.264, 30 s min, mêmes Takes) : attendu PSNR
  texte +3 à +5 dB, débit +10 à +16 %, global pas plus de −3 dB** — chiffres Phase 3,
  à remplacer par la mesure (Phase 5 Linux : K +8,84 dB à débit −0,1 %, L +4,31 dB à
  +0,03 %). `clear_roi` à chaque Take (PSNR fond après Take identique au sans-hint
  ±0,2 dB). Carte par défaut (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`) : à tester
  séparément ; noter si la bande par défaut correspond à la scène réelle. Latence Take
  p95 ≤ 78 ms avec l'émetteur actif.
- **ROI Prism :** préalables build Prism, `npm run typecheck`, `vitest run
  src/main/runtime/pulsar/_test/pulsar-scene-hints.test.ts` verts. Gate off : 2 Takes,
  **aucun** appel `SetSceneHints`, p95 inchangé (73–78 ms). Gate on
  (`PRISM_SCENE_HINTS_EMIT=1`) : journal `prism.antenna` « Hints de scène émis »,
  `accepted=true, appliedRegions=1, reason=ok, frameId` = frame du TakeCommitted
  (ou `2` avec texte déclaré), log Pulsar `[pulsar-scene-hints] applied=1/1`
  (resp. 2/2), snapshot `valid=true, applied_regions=1` (resp. 2) ; un seul
  `GetVideoSettings` par runtime (cache viewport). **Preuve A/B fond seul (x264 ET
  NVENC H.264, 2500k CBR, 60 s, 2 Takes min) : débit en baisse attendue, PSNR texte en
  légère baisse** (−2,6 dB en CRF sur corpus compteur — sur vraie scène, noter si
  visible ou négligeable). Respawn Pulsar (nouveau `runtimeInstanceId`) : nouveau
  `GetVideoSettings`, puis `SetSceneHints` accepté. Latence Take p95 ≤ 78 ms.
- **Un seul émetteur actif à la fois** (interlock Prism `PRISM_SCENE_HINTS_SOLAR_ACTIVE=1`
  → zéro appel obs-ws). Arrêt explicite de l'émetteur Solar entre les deux round-trips.

### 7.4 VMAF (Windows)

- Installer build full via winget (`Gyan.FFmpeg`) ou gyan.dev full, modèles
  `vmaf_v0.6.1` dans `C:\bench\pulsar\models\` (le `.json` suffit ; `.pkl` +
  `.pkl.model` en sécurité pour les builds anciens), vérifier
  `ffmpeg -filters | Select-String "libvmaf"`, sinon VMAF = ABSENT (dire, PSNR/SSIM
  seulement).
- **Vérifier `model_path=` vs `model=path=` dans `measure_quality.ps1` avant la
  matrice** : ffmpeg 7.0.2 Linux rejette `model_path=` (`Option not found`) ; l'option
  valide sur ce build est `model=path=…`. Si le ffmpeg Windows le rejette, basculer
  sur `model=path=`.
- VMAF 720p = comparatif entre variantes seulement (modèle calibré 1080p). Critère :
  confirmation seulement — GO si aucun candidat ne perd > 1 point vs A à débit égal ;
  ne pas décider sur VMAF seul. Référence Linux : K 97,43 > L 97,23 > J 97,11 >
  A 96,85 > B = M 96,55 > H 96,48.
- Matrice ffmpeg (13 encodes, tous à 2500k CBR pour être comparables) : A stock,
  **B Take-aware CBR**, H VBV 4000k, I VBV 5000k (optionnel), J medium, L ROI texte,
  K ROI combinée, NVENC H.264 p5 ll (défaut réel), p7 ll, p7 hq, HEVC p7 ll,
  p7 ll 6000k (diagnostic optionnel). Critères par variante dans GO-LIVE §3.6
  (B : keyframes EXACTEMENT 0, 75, 150, 225 sinon NO-GO ; J : ips ≥ 60 à 720p30 sinon
  NO-GO live ; NVENC vs x264 H : < 1 dB texte sous H → GO NVENC, > 2 dB → rester x264).

### 7.5 Ingest Twitch ≥ 10 min (GOP 10 s)

- GOP 10 s hors recommandation Twitch (2 s), jamais testé en réel. Critère :
  **0 warning / 0 drop côté ingest pendant ≥ 10 min, sinon NO-GO live — rester GOP 2 s.**
  Le gain est de −9,1 % de débit, pas de qualité : il ne vaut pas un risque d'ingest.

### 7.6 Zéro-copie D3D11 — mesure seulement

- Télémétrie patch 0016, CPU par delta, nvidia-smi, gate futur −10 ms p95. Aucun knob,
  aucune décision ce soir.

### 7.7 QSV — pas ce PC, machine Intel requise

- Build fork au pin + 0066, preuve `add_roi` accepté sur v1, 0 `warn("encode failed")`
  / `MFX_ERR_UNSUPPORTED`. Hors live (v2 déjà OK, PC sans QSV) — fermeture propre
  après le live.

### 7.8 Ordre d'activation le soir du live (GO-LIVE §5, inchangé)

Base (NVENC H.264 CBR p5, GOP 2 s, aucun hint, aucun détour — filet, vérifier ingest
stable, 0 frame perdue, p95 ≤ 78 ms) → voie 0 (si ingest prouvé) → voie 3 (si 10/10)
→ ROI Solar (si round-trip + A/B passés) → Prism en filet si Solar indisponible →
voie 1 en réserve (pas pour le 15 janvier sauf décision explicite de Mathias ; si
activée, la voie 3 se désactive — redondance IDR). **Jamais deux nouveautés à la fois.**
Si le temps manque le soir du test PC : priorité spawns stock / GOP 10 / NVENC, puis
voie 3, puis ROI Solar. Rollback d'urgence : tuer le spawn, relancer la configuration
de référence main `66bff3f3` (GOP 2 s, `keyint: 120`, aucun hint, aucun détour),
vérifier avant de reprendre l'antenne.

## 8. Ce qui reste faisable sans PC — LISTE OUVERTE (non faite ici)

La liste du §7 est fermée pour le PC. Celle-ci ne l'est pas : ces travaux sont
faisables sans GPU Windows et n'ont pas été faits dans cette synthèse (contrainte :
document seulement, aucun code, aucun push). Ne pas prétendre qu'il ne reste rien
d'autre.

| # | Travail faisable sans PC | Pourquoi il reste faisable | Statut |
|---|---|---|---|
| 1 | **Mettre à jour `GO-LIVE-15-JANVIER.md`** — il est périmé sur au moins 5 points Phase 5 (voir §9, D11) : scenecut « NON aligné », VBV « à re-considérer », ROI Solar « +3 à +5 dB attendus, resolveChangedRects non écrite, câblage non appliqué », ROI Prism « fond seul », QSV tête `cfd72892`, patch 62 sans dispatcher unifié | Document seulement | Non fait |
| 2 | **Mettre à jour `GOAL.md`** (goal_f3e446cf5368) — arrêté à la Phase 4, les Phases 5–6 n'y figurent pas | Document seulement | Non fait |
| 3 | **Fusion GOP 10 × dispatcher unifié** (intégration ultérieure, signalée Phase 5 §1 « non couvert ») : intégrer le correctif GOP 10 dans la branche unifiée, rejouer `check_gop10_fix.py` / `check_reconfigure.py` / `check_roi_phase2.py` / `check_idr_unified.py` | Code + vérificateurs statiques, compilables nulle part ici mais vérifiables statiquement comme les Phases 3–5 | Non fait |
| 4 | **AV1 logiciel re-tourné sur le corpus 30 s** (SVT-AV1 / libaom, VOD seulement) : remplacer la borne 1 s par une mesure 30 s | Lent (3–6 fps → ~3–5 min d'encodage par variante sur cette VM, plus VMAF) mais faisable ; ne change rien au live | Non fait |
| 5 | **Exposer `aq-mode 3` comme knob Pulsar** (`PULSAR_VIDEO_AQ_MODE`, même pattern que les knobs existants) + vérification statique | Code stub seul, gain mesuré +2,31 dB texte / +12,6 % bits à CBR 6000k, jamais implémenté ni exposé | Non fait |
| 6 | **Corriger `model_path=` → `model=path=` dans `measure_quality.ps1`** (et `run-pc-validation.ps1` si concerné), après vérification de l'option sur le ffmpeg Linux 7.0.2 | Édition de script, non testable sous Windows ici — à valider sur le PC avant la matrice (§7.4) | Non fait |
| 7 | **Corpus v3 à fond réel** : remplacer le fond « jeu » synthétique par une capture réelle longue (ex. `testsrc2` longue durée ou capture existante), en gardant l'overlay Vision réel | Génération locale possible ; une vraie capture de jeu exige le PC | Non fait (partiel) |
| 8 | **Choisir le mode IDR par défaut pour le live** (`off` / `reconfigure` / `patch62`) — décision opérateur après preuves PC, mais le tableau de décision peut être préparé | Document de décision | Non fait |

Ce qui n'est **pas** faisable sans PC et n'apparaît donc pas ci-dessus : toute mesure
NVENC/QSV, zéro-copie, latence Take sur GPU, VMAF Windows, ingest Twitch, compilation
MSVC du stub, `vitest run` / `typecheck` complets Prism (chaîne Electron non installable
ici). La cross-compilation Linux → Windows est prouvée impossible ici (mingw OK mais
pas de SDK OBS/Qt ; seul MSVC sur le PC peut compiler) et la simulation Windows complète
aussi (pas de `/dev/kvm`, pas de GPU, ni QEMU ni Wine).

## 9. Divergences entre rapports — signalées, non lissées

| # | Divergence | Explication (source) |
|---|---|---|
| D1 | Variante A : PSNR 56,27 dB (recherche initiale) vs 61,08 dB (Phase 1) | **Méthode différente, pas contradiction** : recherche = agrégat MSE sur toutes les frames ; Phase 1 = moyenne par frame. Les comparaisons **dans** chaque phase sont homogènes ; ne jamais comparer les PSNR entre les deux méthodes. |
| D2 | GOP 10 s : −0,2 % débit (recherche, CBR 6000k) vs −9,1 % (Phase 2, CBR 2500k) | Régimes CBR différents : à 6000k le contenu trivial n'utilise que 3 455 kbps réels (budget largement inutilisé) ; à 2500k la consigne sature (1 273 kbps). Le gain dépend du point de fonctionnement, pas d'une erreur. |
| D3 | Scenecut : « aucun seuil n'alignera les IDR » (Phase 2, GO-LIVE) vs M = B, keyframes 0, 300, 600 (Phase 5) | **Artefact du corpus compteur** (Takes ~2 % de pixels changés, sous le critère x264). Sur coupes franches (88,7 % / 88,8 %), le scenecut aligne. La conclusion Phase 2 est renversée, pas nuancée. |
| D4 | VBV 4000k : +2–3 dB après-Take (Phase 1) vs −0,04/−0,01 dB (Phase 5) | Contenu trivial (IDR énorme vs P-frames minuscules) vs contenu réel saturé (IDR non affamée). Recommandation renversée : abandon. |
| D5 | Medium : −32 % (recherche, 6000k) / −16 % (Phase 1, 2500k compteur) / −1,3 % (Phase 5, 30 s réel) | Même cause que D2 + contenu réel plus dur. La hiérarchie s'effondre avec le réalisme du corpus. |
| D6 | ROI combinée : +4,77 dB / +15,7 % bits (Phase 1) vs +8,84 dB / −0,1 % bits (Phase 5) | Contenu réel : le fond est déjà cher, la redistribution ne coûte plus de bits. Les deux mesures sont vraies sur leur corpus. |
| D7 | ROI multiples : « seule la première honorée » (recherche §5.4) vs K ≠ L (Phases 1 et 5) | Limite du chemin CLI ffmpeg (`addroi` chaînés), pas du concept : le chemin libobs (`obs_encoder_add_roi`, liste native) honore les deux. Corrigée dès la Phase 1. |
| D8 | QSV : « `add_roi` refuse, refus gracieux attendu » (Phases 1–2) vs « v2 déclare déjà le cap, ROI fonctionnelle » (Phase 3) | Phase 2 n'avait lu que la v1 dépréciée (`:1299`). Correction majeure Phase 3, vérifiée au pin. |
| D9 | Patch IDR : « n° 62 » (Phases 2–3) vs fichier `0065` ; QSV « 62e ou 63e » (GO-LIVE déc. 10) | Résolu Phase 5 : IDR = fichier `0065` (62e patch), QSV = fichier `0066` (63e patch). Gaps de numérotation dans `patches/`. |
| D10 | NVENC : preset défaut p7, tune `ll` (supposés Phase 1) vs p5, tune `ull` (Phase 2, stub relu) | Correction Phase 2 (`PULSAR_NVENC_LOW_LATENCY=1` force `ull`, pas `ll`). Le spawn de validation est p5/ull. |
| D11 | **GO-LIVE périmé sur 5 points Phase 5** : (a) scenecut « alignement NON » ; (b) VBV « à re-considérer si IDR activée » ; (c) ROI Solar « +3 à +5 dB attendus, resolveChangedRects non écrite, câblage non appliqué » ; (d) ROI Prism « fond seul » ; (e) QSV tête `cfd72892`, patch 62 sans dispatcher unifié, ROI Solar tête `f0b93b9d` | GO-LIVE rédigé avant la Phase 5. Valeurs à jour : §3, §5.6, §5.7, §6. À mettre à jour (voir §8, #1). Les critères go/no-go du GO-LIVE restent valables. |
| D12 | `check_patch62.py` sur stub intégré : 25/28 (Phase 4) vs 26/28 (Phase 5, unifié) | Stubs différents (intégré Phase 4 sans hook patch 62 ; unifié Phase 5 avec dispatcher). Pas une régression. |
| D13 | Correctif GOP 10 : +13/−9 (Phase 3) vs +22/−11 (Phase 4, intégration) | Le rapport Phase 3 était inexact (noté Phase 4). Valeur retenue : +22/−11. |
| D14 | Contrôle négatif QSV : 5/8 (Phase 3) vs 6/8 (Phase 5) | GNU patch 2.7.6 `--batch` auto-détecte un patch déjà appliqué et suppose `-R` (rc 0) : QSV-7 passe. Discrimination intacte (exit 1, les 2 checks d'état en FAIL). Vérificateur repris tel quel, non modifié. |
| D15 | `check_roi_libobs.py` sur l'intégré : 9/11 (Phase 4) vs 11/11 (Phase 1) | Effets voulus de l'intégration (ROI-6 + IDR-3 FAIL), pas des régressions. |
| D16 | VMAF : « absent du ffmpeg Linux » (Phases 1–4, GO-LIVE) vs « installé et mesuré » (Phase 5) | Installé **localement** (ffmpeg statique 7.0.2 johnvansickle.com + modèle `vmaf_v0.6.1.json` embarqué) ; le ffmpeg système 8.1.2 n'a toujours que `vmafmotion`. Le PC doit toujours installer son build full. |
| D17 | Solar : « tests vitest non exécutés, câblage non appliqué » (Phases 2–3, GO-LIVE) vs « 610/611, câblage fait » (Phase 5) | Phase 5 a exécuté la suite (Node 24, toolchain présente) et appliqué le câblage. Le lint complet échoue toujours sur l'erreur pré-existante `bench.mjs:49`. |
| D18 | GOAL.md Phase 1 : ROI combinée « +4,77 dB vs B » vs Phase 5 « +8,84 dB vs B » | Deux corpus différents (compteur vs 30 s réel). Les deux chiffres sont repris tels quels au §3 ; GOAL.md s'arrête à la Phase 4. |
| D19 | Innovation §4.1 : « forcer IDR via l'API libobs (`obs_encoder_request_keyframe`) » ; §1 : « encodeur figé x264 » | Corrigés Phase 1 (voir §4, #1–2). Le §4.1 du rapport innovation qui recommandait la réserve VBV est corrigé pour le live réel (Phase 5). |
| D20 | Phase 4 : « patch 62 exclu de l'intégration » vs Phase 5 : dispatcher unifié | Le conflit d'ancre est résolu par le dispatcher (Phase 5), mais la fusion GOP 10 × dispatcher n'est pas faite et l'intégration `d4c762c8` ne contient pas l'unifié. Deux branches distinctes, pas une contradiction. |

## 10. Décisions restantes pour Mathias (12, GO-LIVE §6 — statuts mis à jour Phase 5)

| # | Décision | Contexte | Recommandation / statut |
|---|---|---|---|
| 1 | Patch libobs 62 : go / no-go | Solution de fond, seule voie propre ; exige build fork + 100 Takes par encodeur ; conflit d'ancre résolu par le dispatcher unifié | GO comme solution de fond **après** le live si la voie 3 tient le 15 janvier ; GO avant le live seulement si build + 100 Takes passent sans retarder la préparation |
| 2 | Voie 3 comme tactique avant le 15 janvier | Zéro patch libobs, mesurable dès le test PC ; dépend d'un comportement NVENC non documenté comme API | Autoriser la mesure ; activer en live seulement si les 10 critères passent, un seul échec = abandon |
| 3 | Émetteur des hints : Solar vs Prism | Solar = voie principale (rects texte, gain mesuré +4,31/+8,84 dB Linux) ; Prism = filet (fond + textes déclarés depuis Phase 5) | Solar comme voie principale, Prism comme filet ; **un seul actif à la fois en v1** |
| 4 | Carte ROI par défaut pour le 15 janvier | `PULSAR_SCENE_HINTS_DEFAULT_MAP=1`, opt-in, bande du banc Phase 1 — correspond-elle à la scène réelle ? | Ne l'activer qu'après test séparé sur vraie scène (§7.3) ; par défaut : off |
| 5 | Qui fournit URL + mot de passe obs-websocket à Solar | L'émetteur Solar a besoin des identifiants obs-websocket de Pulsar ; non tranché | À fournir avant la preuve vraie scène, sinon l'émetteur ne peut pas se connecter |
| 6 | Rects sans projection native (`currentProjection == null`) | Géométrie LSML à lire dans `native-document.ts`, ne pas inventer | Phase 5 : les rects viennent du document, la projection ne fait que borner — reste à valider l'hypothèse A1 (repeat-dans-stack) sur vraie scène |
| 7 | Classification texte vs autre ; lanes A/B | Émetteur sur la lane Program seulement (décision Phase 3) — à confirmer | Confirmer : Program seulement en v1 |
| 8 | GOP 10 s vs GOP 2 s si l'ingest Twitch échoue | GOP 10 s hors recommandation Twitch 2 s, non testé en réel | Rester à GOP 2 s (le gain −9,1 % ne vaut pas un risque d'ingest) |
| 9 | Réserve VBV 4000k si une voie IDR est activée | Referme le creux post-Take sur compteur mais annule le gain débit | **Phase 5 : abandon** (aucun effet sur contenu réel) — à re-mesurer seulement si l'IDR affamée se mesure sur le PC ; sinon non |
| 10 | Numérotation des patches (62e vs 63e) | Fichier IDR = `0065` (gaps dans `patches/`) ; QSV = 63e si on compte les patches | **Résolu de facto Phase 5** : 0065 = 62e, 0066 = 63e — à confirmer formellement |
| 11 | Cap ROI QSV v1 : appliquer ou non | Patch 2 lignes prêt (0066), v2 déjà OK, PC sans QSV | Fermeture propre après le live, sur machine Intel — pas un prérequis |
| 12 | 3e domaine de preuve / langue des docs | Hors chantier, rappelé pour mémoire (décisions Blue en attente) | — |

## 11. Sources

- Phase 0 (recherche initiale) : `~/workspace/pulsar-encoder/PULSAR-ENCODER-INNOVATION.md`,
  `~/workspace/vision-144fps/pulsar-encoder-research.md`
- Phase 1 : `~/workspace/pulsar-encoder/PHASE1-AVANCEMENT-2026-12-09.md`
- Phase 2 : `~/workspace/pulsar-encoder/PHASE2-AVANCEMENT-2026-12-09.md`,
  `~/workspace/pulsar-encoder/PHASE2-GOP-SCENECUT-2026-12-09.md`
- Phase 3 : `~/workspace/pulsar-encoder/PHASE3-TOUTES-SOLUTIONS-2026-12-09.md`
- Phase 4 : `~/workspace/pulsar-encoder/PHASE4-VALIDATION-2026-12-09.md`,
  `~/workspace/pulsar-encoder/CROSSCOMPILE-2026-12-09.md`,
  pack PC `~/workspace/pulsar-encoder/pc-pack/`
- Phase 5 : `~/workspace/pulsar-encoder/PHASE5-CONTINUATION-2026-12-09.md`,
  `~/workspace/pulsar-encoder/phase5/corpus-vmaf.md`,
  `~/workspace/pulsar-encoder/phase5/idr-unified.md`,
  `~/workspace/pulsar-encoder/phase5/qsv-v1.md`,
  `~/workspace/pulsar-encoder/phase5/solar-emitter.md`,
  `~/workspace/pulsar-encoder/phase5/prism-emitter.md`,
  `~/workspace/pulsar-encoder/phase5/go-live.md`
- Go-live : `~/workspace/pulsar-encoder/GO-LIVE-15-JANVIER.md`
- Objectif : `~/workspace/goals/innovation-encodeur-pulsar-gop-pilot-par-le-take-et-av1/GOAL.md`
  (arrêté à la Phase 4 — voir §8, #2)

## 12. En une phrase

Tout ce qui pouvait être prouvé sans GPU Windows l'a été ; le verdict final tient à
une soirée sur le PC — builds MSVC, 100 Takes par voie, round-trips ROI, VMAF, ingest
Twitch — et le levier qui vaut le plus, si le PC le confirme, est la ROI, pas le GOP.
