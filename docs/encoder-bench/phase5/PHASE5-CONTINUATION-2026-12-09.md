# Pulsar objectif 2 — Phase 5, continuation

**Date :** 2026-12-09
**Statut :** livrée. Tout ce qui restait faisable sans PC Windows est fait.
**Objectif :** Innovation encodeur Pulsar : GOP piloté par le Take et AV1 — goal_f3e446cf5368.
**Contraintes respectées :** jamais main, jamais merge/release, zéro run CI Lumencast,
tests locaux uniquement, Blue / Grid non touchés, NVENC AV1 long terme non touché.
**Note Pulsar : 14,5/20 inchangée** — recherche + bench + code en branche, pas de code livré.

## 0. Résumé

| # | Chantier | Branche | Tête | Verdict |
|---|---|---|---|---|
| 1 | Unification IDR | `Anaïs-Recherche-pulsar-idr-unified` | `c2a26c17` | Conflit patch62 × reconfigure résolu, dispatcher unique, 30/30 |
| 2 | QSV v1 | `Anaïs-Recherche-pulsar-roi-qsv` | `ece1fc2f` | Patch 0066 appliqué, 8/8 pristine et patché |
| 3 | Solar émetteur | `Anaïs-Recherche-pulsar-roi-solar` (Solar) | `6cc11ca0` | resolveChangedRects + câblage, 610/611 tests |
| 4 | Prism émetteur | `Anaïs-Recherche-pulsar-roi-prism` (Prism) | `5b5d9e40` | textRegions déclarées + interlock, 18/18 |
| 5 | Corpus 30 s + VMAF | `Anaïs-Recherche-pulsar-encoder-gop-av1` | `d16b974f` | VMAF installé, ROI gagnant net, M = B |
| 6 | Go-live 15 janvier | — (document) | — | Matrice, go/no-go, rollbacks, ordre d'activation |

Main Pulsar `66bff3f3` inchangée (vérifiée). Main Solar `c71eab93` inchangée.
Main Prism `e00c8533` inchangée. Zéro 403 sur les pushs, zéro run CI.

## 1. Unification IDR — conflit patch62 × reconfigure résolu

**Branche :** `Anaïs-Recherche-pulsar-idr-unified`, tête
`c2a26c17e92b1280e402ecbf54a5c82956366081` (2 commits : code `62e3be72`, docs
`c2a26c17`), depuis main `66bff3f3`. Push groupé unique via API Git Data, zéro 403.
Stub relu via l'API, md5 `a40486ac…` octet-identique au local.

**Fait.** Dispatcher unique dans `OnDualLaneCutCommitted` : un seul site d'appel
(`self->requestTakeIdr(...)`, U18), plus aucun des deux anciens blocs à l'ancre
`@@ -6030`. Sélection par `PULSAR_TAKE_IDR_MODE=patch62|reconfigure|off`,
**défaut `off`** (les deux mécanismes étaient opt-in dans leurs branches sources ;
sans la variable, comportement identique à main). Alias historique
`PULSAR_TAKE_IDR_RECONFIGURE=1` → `reconfigure` quand MODE est absente
(compatibilité pack PC phase 4) ; MODE gagne sinon. **Une seule IDR par Take,
par construction** : garde-fou atomique `takeIdrServedFrameId.exchange(frameId)`
(double dispatch = no-op), et une tentative refusée ne déclenche jamais l'autre
mécanisme. Le patch libobs 0065 passe en **v2 (+6 lignes)** :
`#define OBS_ENCODER_REQUEST_KEYFRAME 1` dans `libobs/obs.h`, ce qui lève le
blocage « hook incompilable contre libobs stock » — le stub compile contre stock
dans tous les modes (warning au boot si `mode=patch62` sans fork reconstruit).
Stub +224/−1 vs main ; helper reconfigure recopié verbatim ; ROI et GOP 10 non
touchés.

**Mesuré.**
- `check_idr_unified.py` : **30/30** sur l'unifié, **30/30** sur main pristine
  (contrôle négatif).
- Harnais C++ g++ `-Wall -Wextra -Werror`, 0 warning, fonctions copiées octet
  pour octet du stub : **28/28** (variante fork) et **27/27** (variante stock
  libobs).
- Replays documentés (deltas voulus, pas des régressions) :
  `check_reconfigure.py` **14/16** (site d'appel et log de boot remplacés par le
  dispatcher / le log de mode) ; `check_patch62.py` **26/28** sur fork v2 + stub
  unifié — P01–P17 fork **18/18**, P18/P18b hors sujet car l'appel vit désormais
  dans la méthode membre `ViaPatch62`.
- Patchs : `git apply --check` + application réelle octet-identique (stub et
  0065 v2), `git am` OK pour la v2. Accolades 1255/1255.

**Bloqué / PC Windows.** Compilation MSVC impossible ici (pas de SDK OBS/Qt,
prouvé phase 4) — le stub n'a jamais été compilé, seul le harnais de logique
pure l'est. Risque patch 62 inchangé (`NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre
dans le SDK NVENC vendu). Preuves à jouer : build stock dans les 3 modes
(patch62-stock = warning + no-op sans crash), fork rebuildé avec la **v2** (pas
la v1), 100 Takes par mode, keyframes ±1, Take p95 ≤ 78 ms, 0 frame perdue, cas
limites (Takes rapprochés, double commit, rollback, CQP/x264 no-op). Check-list
complète dans la branche :
`docs/encoder-bench/phase5/idr-unified/IDR-UNIFIED-PC-CHECKLIST.md`. Non couvert :
fusion GOP 10 × dispatcher (travail d'intégration ultérieur) et choix du mode par
défaut pour le live (décision opérateur après preuves PC).

**Livrables chantier :** `~/workspace/pulsar-encoder/phase5/idr-unified.md` (+
check-list PC à côté) ; branche `docs/encoder-bench/phase5/idr-unified/`
(rapport, check-list, patch stub, `check_idr_unified.py`, harnais),
`patches/0065-...patch` (v2), stub unifié.

## 2. QSV v1 — patch 2 lignes appliqué

**Branche restée `Anaïs-Recherche-pulsar-roi-qsv`** (même chantier que la phase 3).
Tête finale **`ece1fc2f76d9e3186f56fc02d81a278210627d2e`** — tête de contenu
`db4a7348` (4 fichiers, 4 commits), +2 commits de correction de la mention de
tête dans le rapport. Zéro 403, zéro run CI, main intacte.

**Fait.** Patch appliqué comme fichier fork
`0066-fix-obs-qsv11-roi-cap-v1.patch` (**63e fichier** — le patch IDR est le
0065, 62e ; cela lève l'ambiguïté « n° 62/63 » des rapports phase 2/3). Seul
l'en-tête change ; **les hunks sont octet-identiques au patch phase 3**. Entrée
`LIBOBS-CHANGES-0066-entry.md` prête à coller (compteurs 62 → 63). Le patch
n'entre dans `patches/` du fork qu'au build Windows — le fork obs-studio n'a pas
été touché depuis ici. Backend partagé v1/v2 documenté à la ligne : même
`obs_qsv_create_h264` / `obs_qsv_create_tex`, même `obs_qsv_setup_rois` depuis
les deux encodes, même backend `MFX_EXTBUFF_ENCODER_ROI` /
`MFX_ROI_MODE_QP_DELTA` (`QSV_Encoder.cpp:146`, `:152` ;
`QSV_Encoder_Internal.cpp:927`, `:929`, `EncodeFrameAsync(&m_ctrl)` ×2).

**Mesuré** (tout rejoué au pin `bd73b922`, fichiers re-téléchargés, pas réutilisés
de la phase 3).
- `check_roi_qsv.py --expect pristine` : **8/8** ; `--expect patched` : **8/8**
  (8/8 infos déclarent ROI, :1299 et :1323 ajoutées).
- `patch --dry-run -p1` OK ; application réelle OK — **exactement 2 lignes**
  changées ; `git apply` indépendant → résultat **octet-identique** à `patch`
  (sha256 `16704e87…`).
- `patch -R --dry-run` puis réel OK → retour pristine **octet-identique**.
- Contrôle négatif : **6/8, exit 1** (QSV-2/3 en FAIL comme attendu). **Écart vs
  5/8 phase 3 expliqué** : QSV-7 passe ici car GNU patch 2.7.6 `--batch`
  auto-détecte un patch déjà appliqué et suppose `-R` (rc 0) ; la discrimination
  reste intacte (exit 1, les 2 checks d'état en FAIL). Vérificateur repris tel
  quel, non modifié.

**Bloqué — attend une machine Intel.** Aucune compilation prétendue (pas de
MSVC, pas de SDK MFX/VPL ici ; le PC RTX 3070 n'a pas de QSV) : build fork au
pin + 0066, preuve `add_roi` accepté sur v1, 0 `warn("encode failed")` /
`MFX_ERR_UNSUPPORTED`. Check-list §6 du rapport.

**Livrable chantier :** `~/workspace/pulsar-encoder/phase5/qsv-v1.md` — identique
octet pour octet à la copie branche
`docs/encoder-bench/phase5/qsv-v1/QSV-V1-PHASE5-2026-12-09.md` (vérifié par
`cmp`).

Incident mineur en cours de route : un `put` a échoué sur un mauvais chemin
local (`FileNotFoundError`, jamais atteint l'API), puis un 409 sur sha périmé —
les deux récupérés proprement, sans effet sur la branche.

## 3. Solar émetteur — resolveChangedRects écrit, câblage fait

**Branche Solar `Anaïs-Recherche-pulsar-roi-solar` : `f0b93b9d` →
`6cc11ca018578f9340bfa5560b5bd1c49bbe6b2a`** — 11 commits (1 par fichier), chaque
fichier vérifié `MATCH` octet pour octet via l'API. Main `c71eab93` inchangée,
0 run CI (0 workflow run vérifié), aucun 403.

**Fait.**
- **`resolveChangedRects` écrit** (`src/engine/scene-hints-resolver.ts`, neuf) :
  marche de mise en page LSML (frame/stack/repeat + bindings géométrie),
  appariement ops → nœuds, classification texte (nœud texte ou bbox texte
  dominante > 50 %, sinon background), déduplication et bornage au viewport.
  Fail-open strict : position improuvable → ancêtre plaçable, sinon rien.
- **Émetteur câblé** dans `NativeLsdpRuntime` (chemins scalaire + complet,
  `cut: isSceneCut(rendering)`), gate opt-in via `MountOptions.sceneHints`,
  fail-open conservé (aucun émetteur sans config, erreurs →
  `SCENE_HINTS_FAILED` récupérable, montage jamais bloqué).
- **Correctif émetteur phase 3** : `emitChange({frameId: -3})` émettait un hint au
  lieu de `null`.
- **Correction majeure d'hypothèse phase 3** : l'appariement §4.5 était faux —
  `ownerPath` ne porte jamais de segments LSML, aucun reçu Vision ne porte
  d'identifiant LSML. Les rects viennent du document, la projection ne fait que
  borner. Ancres dans le rapport.

**Mesuré** (tout local, Node 24, toolchain présente).
- **Tests ciblés 126/126** : émetteur 28, résolveur 36, runtime 41, composition 21.
- **Suite complète 610/611** ; le seul échec est le flake connu `native-state`
  (timeout même à 30 s, fichier jamais touché, **26/26 isolé**). Baseline main :
  537/537.
- **Couverture mes fichiers 100/100/100** (émetteur, résolveur ; câblage runtime
  100 % aussi) après ajout de 19 tests défensifs. **Globale 80,85 % lignes —
  seuil 100 % non atteint mais pré-existant** : baseline main `c71eab93` est à
  79,65 % (fichiers d'entrée/serveur à 0 %, seuls 13/81 fichiers à 100 %).
- **Typecheck exit 0. Lint mes 10 fichiers exit 0** ; `npm run lint` complet
  échoue sur 1 erreur pré-existante (`bench.mjs:49`, reproduite sur main
  pristine, hors périmètre).

**Reste (PC Windows).** Round-trip Solar → Pulsar (`accepted: true` /
`applied_regions`), PSNR bande texte pour valider l'hypothèse A1
(repeat-dans-stack), latence Take p95 ≤ 78 ms. Commandes PC exactes dans le
rapport (`git checkout` branche, `npm test`, `typecheck`, `lint` — le lint
complet échouera sur l'erreur pré-existante attendue).

**Livrable chantier :** `~/workspace/pulsar-encoder/phase5/solar-emitter.md`.

## 4. Prism émetteur — extension textRegions

**Branche Prism `Anaïs-Recherche-pulsar-roi-prism`, base main `e00c8533`
inchangée, tête poussée `5b5d9e40c3c23bf9c940d7589a474ce15b71b84f`** (4 commits
phase 5 : `e152b0a0d7a3` émetteur, `7e0705e0ced5` tests, `09641925d34e`
câblage, `5b5d9e40c3c2` doc). 4 puts API, tous 200, zéro 403, zéro run CI.

**Sources texte vérifiées dans le code (pas supposées) :** plan Solar /1-/2 =
capture/solarBand/group uniquement, sans classe texte ; document de scène Prism
= modèle d'authoring rendu par Vision (géométrie owned by Vision) ; Orion =
process manager sans géométrie texte. Donc source disponible aujourd'hui :
**régions déclarées et bornées** — env `PRISM_SCENE_HINTS_TEXT_REGIONS` (JSON
`[{top,bottom,left,right}]`, parsée au boot, 15 max, côtés ≥ 16 px, classe
forcée `text`, priorité forcée **+0,1**, entrée invalide droppée seule, JSON
malformé = fond seul). Voie future : plan Solar /3 via le même
`textRegionsProvider`, sans changement de contrat Pulsar.

**Implémenté :** fond plein cadre (−0,1) + textes (+0,1) triés fond-d'abord,
clampés au viewport, plafond 16 régions ; dégradé fond seul sans source (env
absente / malformée / provider en échec) ; **interlock un-seul-émetteur**
`PRISM_SCENE_HINTS_SOLAR_ACTIVE=1` → zéro appel obs-ws, raison
`solar emitter active` ; gate `PRISM_SCENE_HINTS_EMIT=1` défaut off ; fail-open
partout ; **chemin Take inchangé** (`send()` : même appel après le journal
`sent`, avant `afterCommit`).

**Mesuré :** harnais Node **18/18** (9 v1 + 9 nouveaux : parse déclaré, clamp,
plafond 16, provider texte → `applied_regions: 3`, dégradé fond seul, provider
en échec, Solar actif) ; `tsc --noEmit` strict TS 5.9.3 **0 erreur** dans les
fichiers touchés (13 erreurs pré-existantes dans 2 fichiers frères non touchés,
prouvées identiques par contrôle négatif avec les fichiers phase 3) ; Prettier
3.6.2 config repo propre. 4 blobs relus sur la branche, octet-identiques aux
locaux.

**Bloqué / attend Windows :** `vitest run` + `npm run typecheck` complets
(chaîne Electron non installable ici) ; build Prism + stub Pulsar ; round-trip
Take → hint (`accepted:true, applied_regions:2` avec texte déclaré, `1` sans) ;
preuve ROI fond + texte sur vraie scène (x264 + NVENC H.264, VMAF) avant toute
activation live — les régions déclarées sont statiques, une région mal placée
boosterait la mauvaise zone.

**Livrable chantier :** `~/workspace/pulsar-encoder/phase5/prism-emitter.md`.

## 5. Corpus vraie scène 30 s + VMAF — corrections majeures

**Corpus 30 s type live (v2, reconstruit après correction d'un défaut).**
1280×720 @30 fps, 900 frames, 2 Takes (frames 300 et 600). Mouvement mesuré :
**5,18 % de pixels changés** en moyenne (seuil 12), **88,7 % / 88,8 % aux
Takes** — contre ~2,5 % / ~2 % sur le corpus compteur des phases 0–2. Sources
étiquetées : fond « jeu » **synthétique**, caméra PiP 320×180 **synthétique
(stand-in)**, **overlay compteur Vision RÉEL** — bande 750×125 extraite telle
quelle des 60 vraies frames `frames-60` (rendu lavapipe, `native-burst`,
compteur 0001→0060, +2/s, sans rupture), titres/ticker synthétiques. Défaut v1
corrigé en cours de route : la bbox des pixels qui changent (560×120) tronquait
les deux zéros de tête du compteur (`21/0512`) ; v2 = compteur complet, vérifié
visuellement (`0021/0512` à la frame 300). Tous les chiffres sont v2 (corpus,
encodes et VMAF refaits).

**Banc 30 s — 7 variantes x264 CBR 2500k (débit / PSNR / texte / VMAF /
keyframes).**

| Variante | Débit | PSNR | Texte | VMAF | Keyframes |
|---|---|---|---|---|---|
| A stock | 2537,2 | 36,89 | 35,53 | 96,85 | toutes les 60 |
| B Take-aware | 2515,8 | 36,70 | 34,67 | 96,55 | 0, 300, 600 |
| M GOP10 sc40 | 2515,8 | 36,70 | 34,67 | 96,55 | **0, 300, 600** |
| H Take+VBV4k | 2503,1 | 36,70 | 34,66 | 96,48 | 0, 300, 600 |
| J medium | 2503,9 | 37,00 | 35,04 | 97,11 | 0, 300, 600 |
| K ROI combinée | 2513,3 | 37,28 | **43,51** | **97,43** | 0, 300, 600 |
| L ROI texte seul | 2516,6 | 37,13 | 38,98 | 97,23 | 0, 300, 600 |

**Ce qui change vs la borne supérieure.**
- **M = B (correction majeure de la phase 2) :** sur des coupes franches, le
  scenecut met les IDR exactement aux Takes, métriques identiques à 2
  décimales. La conclusion « aucun seuil n'alignera les IDR » était un artefact
  du corpus quasi statique. GOP 10 s + scenecut 40 suffit sur un live réel ;
  l'IDR forcée ne reste utile que comme garantie.
- **Gain débit Take-aware évaporé : −0,84 %** (contre −6,3 %) ; VMAF B −0,30 vs
  A en global, mais +0,25/+0,42 juste après les Takes.
- **Réserve VBV 4000k : aucun effet** (−0,04 dB après Take) → recommandation
  d'abandon.
- **Medium : gain évaporé** (−1,3 % débit, +0,11 dB) et 13,8 fps sur cette VM,
  sous le temps réel.
- **ROI = gagnant net :** K texte +8,84 dB vs B à débit −0,1 %, meilleure VMAF ;
  L quasi gratuit (+4,31 dB texte, débit +0,03 %). Réserve : K a le VMAF min le
  plus bas (90,82, fond affamé).
- PSNR 36,7–37,3 dB / SSIM 0,923 (contre 56–63 dB / 0,9997 saturés avant) : le
  contenu réel est ~20 dB plus dur.

**VMAF : installé OUI, ici.** ffmpeg statique 7.0.2 (johnvansickle.com,
`--enable-libvmaf`) + modèle `vmaf_v0.6.1.json` fourni dans le bundle (modèle
embarqué, pas de `.pkl` séparé nécessaire) ; ~15 fps, 7 variantes mesurées,
script `phase5/measure_vmaf.py`. Incident corrigé : `model_path=` rejeté par
ffmpeg 7.0.2 (`Option not found`) ; l'option valide ici est `model=path=…`.
**À vérifier sur le PC** : `measure_quality.ps1` utilise `model_path=` — si le
ffmpeg Windows le rejette, basculer sur `model=path=`. Install Windows exacte
dans le rapport (§4) : winget `Gyan.FFmpeg` ou gyan.dev full, modèles depuis
`raw.githubusercontent.com/Netflix/vmaf/master/model/`, vérification
`ffmpeg -filters | Select-String "libvmaf"`, puis
`measure_quality.ps1 -VmafModel …`. VMAF 720p = comparatif entre variantes
seulement (modèle calibré 1080p).

**Push.** 1 seul commit groupé (Git Data API) `d16b974f` sur
`Anaïs-Recherche-pulsar-encoder-gop-av1` (tête 1b5583c3 → d16b974f), 8 fichiers
sous `docs/encoder-bench/phase5/` (rapport, 2 scripts, 3 JSON
résultats/manifest, `sample_frame_0300.png`). Zéro 403, **zéro run CI vérifié**
sur la branche, jamais main. Référence lossless 402 Mo et encodes non poussés
(trop lourds) ; sha256 dans `corpus_manifest.json`, reproductibles via
`bench_phase5.py`.

**Bloqué / non fait.** Pas de NVENC/QSV/zéro-copie/latence Take (pas de GPU ici)
— PC ce soir. Corpus encore partiellement synthétique (jeu + caméra modélisés,
pas de vraie capture) ; AV1 logiciel non re-tourné sur 30 s (3–6 fps, hors
live) — les −61/−66 % restent une borne 1 s.

**Livrable chantier :** `~/workspace/pulsar-encoder/phase5/corpus-vmaf.md`.

## 6. Go-live 15 janvier 2027 — document de décision

**Livrables :** `~/workspace/pulsar-encoder/GO-LIVE-15-JANVIER.md` (313 lignes)
et `~/workspace/pulsar-encoder/phase5/go-live.md` (résumé de chantier). Sans
code, sans push.

**Contenu** (chiffres repris des rapports phases 1–4 et du README du pack PC,
rien inventé).
- **Matrice des voies :** voie 0 GOP 10 s (−9,1 % débit, 1 157,3 vs 1 273 kbps,
  keyframes `[0]` seulement, alignement NON) ; voie 3 reconfigure NVENC
  (76a5b88c, IDR 0–1 frame, 10 critères) ; voie 1 patch libobs 62 (2e854151,
  fichier `0065`, exclu de l'intégration d4c762c8 pour conflit d'ancre +
  redondance) ; ROI Solar (ad18b4b7 / f0b93b9d, +3 à +5 dB texte attendus) ; ROI
  Prism (dc6483d7 / 3ed6d9aa, fond seul, −2,6 dB texte CRF) ; cap QSV v1
  (cfd72892, rien à faire pour le live, PC sans QSV) ; voie 2 recréation rejetée
  (blackout).
- **Critères go/no-go par voie :** keyframes ±1 sur 100 Takes, latence Take p95
  ≤ 78 ms (réf. 73–78 ms), 0 frame perdue, VMAF en confirmation seulement,
  ingest Twitch ≥ 10 min pour le GOP 10 s ; un seul critère en échec = voie
  abandonnée.
- **Rollbacks exacts :** retirer l'env + respawn partout (voie 0 → vérifier
  `keyint: 120` ; voie 3 → code inerte désarmé ; voie 1 → retirer le fichier
  0065 de `patches/` + rebuild ; Solar → arrêter l'émetteur ; Prism → retirer
  `PRISM_SCENE_HINTS_EMIT`), plus rollback d'urgence vers la config de
  référence main `66bff3f3`.
- **Ordre d'activation le soir du live :** base (NVENC H.264 CBR p5, GOP 2 s) →
  voie 0 (si ingest prouvé) → voie 3 (si 10/10) → ROI Solar (si round-trip +
  A/B passés) → Prism en filet si Solar indisponible ; voie 1 en réserve ; un
  seul émetteur ROI actif ; jamais deux nouveautés à la fois.
- **12 décisions restantes à Mathias :** patch 62 go/no-go, voie 3 comme
  tactique, émetteur des hints, carte ROI par défaut, identifiants obs-websocket
  pour Solar, rects sans projection native, classification texte / lanes A/B,
  GOP 10 vs GOP 2 si ingest échoue, réserve VBV 4000k, numérotation des
  patches, cap QSV v1, 3e domaine de preuve / langue des docs.

**Honnêteté :** le document martèle que rien n'est prouvé sur Windows (builds
MSVC, 100 Takes, round-trips ROI, VMAF, ingest Twitch, latence avec voies
activées), que 3 branches ont un stub octet-identique à main (patchs à appliquer
sur le PC avant tout build), et que la cross-compilation est prouvée impossible
ici.

## 7. Ce qui attend encore le PC Windows ce soir

Desktop-6DJBJGG, RTX 3070, test Vision `e35be22` avant le pack PC phase 4.

- Builds MSVC des stubs patchés (risque n° 1 : `NV_ENC_PIC_FLAG_FORCEIDR`
  dans le SDK NVENC vendu) ; appliquer d'abord les patchs des 3 branches à stub
  octet-identique à main (patch 62, GOP 10, QSV).
- 100 Takes par voie IDR (keyframes ±1, p95 ≤ 78 ms, 0 frame perdue), dans les
  3 modes du dispatcher unifié (fork rebuildé avec la **v2** du patch 0065).
- Round-trips ROI Solar puis Prism (un seul émetteur actif), preuve ROI vraie
  scène, VMAF (ffmpeg full + modèles ; vérifier `model=path=` vs `model_path=`
  dans `measure_quality.ps1`).
- Ingest Twitch ≥ 10 min pour GOP 10 s, zéro-copie en mesure seulement, QSV non
  applicable (pas d'iGPU sur le PC).
- 12 décisions Mathias listées §6 — patch 62, émetteur des hints, carte ROI
  par défaut en tête.

**L'objectif n'est pas terminé** : tout ce qui était faisable sans GPU Windows
est fait ; les preuves PC sont en attente.
