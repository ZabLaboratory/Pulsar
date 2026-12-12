# Pulsar objectif 2 — Phase 7, chantier 2 : fusion GOP10 × dispatcher unifié

**Date :** 2026-12-09
**Objectif :** Innovation encodeur Pulsar : GOP piloté par le Take et AV1 — goal_f3e446cf5368.
**Statut :** chantier livré et poussé en branche dédiée. Main Pulsar `66bff3f3` inchangée, zéro run CI Lumencast, zéro 403.
**Branche :** `Anaïs-Recherche-pulsar-encoder-final` (depuis `Anaïs-Recherche-pulsar-idr-unified` `c2a26c17`).
**Tête code :** `d95b37a65d9f312fec237c32af67bdcbe790573b` (commit code ; le commit docs qui suit porte ce rapport, le patch de fusion et les vérificateurs).
**Ne touche pas :** Blue, Grid, NVENC AV1 (projet long terme), les branches sources (unified `c2a26c17`, gop10 `31f63b67`, validation `80284309`, roi-solar `ad18b4b7`, roi-prism `dc6483d7` — toutes intactes).
**Note Pulsar :** 14,5/20 inchangée — recherche + code en branche, rien livré en production, preuves Windows en attente.

## 0. Ce que cette branche est

La branche finale manquante, signalée Phase 5 §5.3 et Phase 6 §5.3 : aucune branche
ne contenait jusqu'ici **dispatcher IDR unifié + correctif GOP10 + ROI**. La
validation (`d4c762c8` / `80284309`) a GOP10 + reconfigure + ROI (sans dispatcher,
sans patch62) ; l'unifiée (`c2a26c17`) a dispatcher + patch62 (sans GOP10, sans ROI).
Celle-ci réunit les trois, depuis la base recommandée (unified).

| Fichier | Contenu fusionné |
|---|---|
| `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` | Unified + GOP10 (+22/−11) + ROI (+306/−0) : 8161 → 8478 lignes, **+328/−11** vs unified. sha256 `a8d97e6c32081f94cd0b9bad0795ecd08ef90ba6e95533bf9d22c1eea3b6d457`, md5 `4e6d7619a05984cecab5d435ed3745aa` |
| `plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h` | Nouveau fichier ROI, octet-identique roi-solar / roi-prism / validation (sha256 `662b09e69ee9…`, blob `aff1171d96b2`) |
| `plugins/pulsar-multi-stream/src/plugin-main.cpp` | Version ROI, octet-identique roi-solar / validation (sha256 `1fcd5384de67…`, blob `1fa4d3fa53a3`) ; l'unified avait le fichier main |
| `patches/0065-feat-libobs-encoder-request-keyframe.patch` | Hérité de la base unified (v2, +6 lignes, macro `OBS_ENCODER_REQUEST_KEYFRAME`) — inchangé |

## 1. Conflits résolus

### 1.1 Hunk #2 du patch GOP10 — le seul conflit textuel (Phase 6 §6)

Le patch GOP10 (`pulsar-frontend-stub-gop10-fallback.patch`, 4 hunks) appliqué tel
quel sur le stub unifié : hunks 1, 3, 4 OK, **hunk #2 en échec**. Cause : le hunk #2
remonte le parse `PULSAR_VIDEO_KEYINT_SEC` juste avant `if (!encoderFallback)`,
exactement là où l'unifié a déjà hissé `std::string rateControl = "CBR"` (son
propre hoist, pour le snapshot Take-IDR). Les deux hoists veulent la même ancre.

**Résolution à la main (recette validation, Phase 4) :** les deux hoists sont
combinés dans un seul bloc, dans l'ordre GOP10 puis rateControl :

```cpp
OBSDataAutoRelease vEncSettings = obs_data_create();
// PULSAR_VIDEO_KEYINT_SEC is parsed here, outside the !encoderFallback
// branch: ... (commentaire GOP10, repris octet-identique de la validation)
int keyintSec = 2;
if (const char *e = std::getenv("PULSAR_VIDEO_KEYINT_SEC"); e && *e) { ... }
// Hoisted out of the !encoderFallback block: the effective rate control
// is snapshotted for the Take-IDR unification (phase 5) after the
// fallback decision below. ... (commentaire UNIFIE, conservé tel quel)
std::string rateControl = "CBR";
if (!encoderFallback) {
```

Le parse interne (dans le `if`) est supprimé, laissant deux lignes vides comme
dans la validation. Sémantique inchangée des deux côtés : `keyintSec` vaut 2 par
défaut et suit l'env 0–20 ; `rateControl` vaut CBR en repli. Vérifié : un seul
`getenv("PULSAR_VIDEO_KEYINT_SEC")`, une seule définition `int keyintSec = 2;`
(check GOP10 n° 4 et 8, 12/12).

**Delta GOP10 mesuré sur cette fusion : +22/−11** (et non +13/−9). Le +13/−9 du
rapport Phase 3 était inexact (divergence D13, synthèse §9) ; le +22/−11 est la
valeur mesurée à l'intégration Phase 4 et reproduite ici à l'identique. Le delta
total du stub (+328/−11) se décompose exactement : GOP10 +22/−11, ROI +306/−0.

### 1.2 ROI — aucune friction

Les 7 insertions ROI (main → roi-solar, pures additions, 0 suppression) ont des
ancres à occurrence unique dans le stub unifié (vérifié avant fusion : 7/7
`hits_contexte=1`) et sont présentes octet-identiques dans la validation (7/7).
Ancres : `#include` (:113), enregistrement procs (:736), rétention encodeur
early-return (:851), méthodes télémétrie (:1013, :2787, :3105), appel Take
(:6484). Le code ROI inséré est celui de roi-solar, octet-identique à
roi-prism et à validation (306 lignes, hash de la Phase 6 `b04dc2065f56`).

### 1.3 E6 — le hook patch62 n'est PAS appliqué (conflit sémantique)

L'instruction Phase 4 « insérer après :6408 » est incorrecte (Phase 6, E6) :
appliquer `stub-take-hook.patch` sur validation ou unifié réussit avec fuzz 2
mais crée **deux sites IDR par Take**, le second contournant le garde-fou
atomique. Cette fusion ne l'applique donc pas : la voie patch62 vit déjà
**dans** le dispatcher (`requestTakeIdrViaPatch62()`), sous `#ifdef
OBS_ENCODER_REQUEST_KEYFRAME`. Aucun second site n'existe : un seul appel
`self->requestTakeIdr(sceneSwitchTakeId, frameId);` dans tout le fichier
(U18, :6525 dans le stub fusionné), un seul `obs_encoder_update` (:6327) et
un seul `obs_encoder_request_keyframe` (:6348, dans `ViaPatch62`).

## 2. Vérificateurs — vérification par lecture seule

**Blocage explicite : les scripts originaux n'ont pas été exécutés dans cette
session.** Un contrôle de risque d'exécution s'est déclenché sur des listings
contenant des dépôts git de test avec `.git/hooks/` ; la consigne de la mission
l'interdisait déjà pour `check_idr_unified.py` et le harnais unifié, et le
contrôle l'étend aux trois autres vérificateurs dans cette session. Les scores
ci-dessous viennent donc d'une **re-implémentation locale des règles, relues
dans les sources** (`verify_fused_readonly.py`, poussé avec la branche) :
mêmes motifs, mêmes comptages (dont le `strip_code` pour les accolades), appliqués
au stub fusionné. Contrôle négatif : la même re-implémentation sur le stub
unifié de base donne GOP10 6/12, ROI 1/11, REC 14/16, IDR 30/30 — exactement
les chiffres Phase 6, ce qui prouve que la re-implémentation discrimine comme
les originaux. **À rejouer avec les scripts originaux** (poussés dans
`docs/encoder-bench/phase7/`) avant de considérer ces scores comme définitifs ;
le parent doit confirmer ce rejouage.

| Vérificateur (règles relues) | Fusionné | Base unifiée | Attendu / commentaire |
|---|---|---|---|
| `check_gop10_fix.py` | **12/12** | 6/12 | 12/12 = validation Phase 4. Piège corrigé. |
| `check_reconfigure.py` | **14/16** | 14/16 | FAIL [07] et [16] = deltas voulus de l'unification (Phase 5/6) : l'ancien site d'appel direct est remplacé par le dispatcher unique ; l'ancien log `reconfigure detour ARMED\|off` est remplacé par le log de mode `[pulsar-take-idr] mode=%s`. Tout le reste passe, dont [12] un seul `obs_encoder_update` et [14] accolades équilibrées (1289/1289, code nettoyé). |
| `check_roi_phase2.py` | **10/11** | 1/11 | Seul P2-10 FAIL, par conception : le dispatcher référence `obs_encoder_request_keyframe` (U17/U20). La règle P2-10 (« aucune référence à l'API ») n'a jamais été mise à jour pour le cas unifié (Phase 6 §3) — le vérificateur ROI ne peut pas passer 11/11 sur une branche IDR unifiée sans retouche de sa règle. P2-1 à P2-9 passent (procs :743/:747, add/clear :2821/:2843, hook Take :6491 après `OnDualLaneCutCommitted` :6393, rétention :855, vendor 20 requests, carte par défaut texte +0,1 / fond −0,1). |
| `check_idr_unified.py` U01–U30 | **30/30** | 30/30 | Dont U15 (garde `exchange(frameId, acq_rel) == frameId`, :6382), U18 (un seul site d'appel), U20 (une seule occurrence `request_keyframe`, dans `ViaPatch62`), U28 (accolades/parenthèses équilibrées). U29/U30 : `parse_take_idr_mode` et `requestTakeIdr` du harnais octet-identiques au stub — **comparaison textuelle seulement, harnais non exécuté** (28/28 fork + 27/27 stock restent les chiffres Phase 5). |

**Équilibre du fichier :** parenthèses 4439/4439, accolades 1289/1289 (code nettoyé
par `strip_code`, même méthode que les vérificateurs). Le comptage naïf donne
470/468 sur le fusionné comme 468/466 sur l'unifié et 455/453 sur main pristine :
artefact de méthode (littéraux contenant `{`/`}`), pas une rupture — le delta
fusionné vs unifié est de +2 net, exactement le delta ROI (roi-solar 457 vs
main 455), GOP10 net 0.

**Non rejoués :** harnais C++ unifié (lecture seule, U29/U30 ci-dessus),
harnais reconfigure / scene-hints / patch62 (inchangés par cette fusion, leurs
chiffres Phase 3–5 restent valables : 6/6, ALL CHECKS PASSED, 11/11).
`check_patch62.py` non rejoué ici : le fork 0065 v2 est inchangé depuis
l'unifié (26/28 Phase 5/6, P18/P18b = appel dans la méthode membre, couvert
par U17/U20). `check_roi_libobs.py` non rejoué : attendu 9/11 sur le fusionné
(ROI-6 + IDR-3, effets voulus — cf. E3 Phase 6 : 9/11, pas 8/11).

## 3. Ce qui attend MSVC sur le PC (Desktop-6DJBJGG, RTX 3070)

Ordre : test Vision (`e35be22`) d'abord, puis pack PC (corrigé Phase 6,
validation `80284309`, corpus v2 30 s, Takes 300/600, `model=path=`).

1. **Builds MSVC** : stub fusionné (cette branche) contre libobs **stock** dans
   les 3 modes (`off` / `reconfigure` / `patch62`) — le build doit passer dans
   les 3 cas, `mode=patch62` loggue le warning et ne force rien ; puis
   appliquer le patch 0065 **v2** (de cette branche, `patches/0065-...`),
   rebuild du fork, rebuild du stub, vérifier `mode=patch62` dans le log de
   boot **sans** warning. Risque n° 1 inchangé (STOP explicite dans le pack) :
   `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans les en-têtes du SDK NVENC
   vendu, sinon échec sur `nvenc.c`. Le correctif GOP10 n'ajoute aucun risque
   de build (logique pure, aucune nouvelle dépendance) ; la ROI non plus
   (header logique pure, déjà compilé sous mingw Phase 4 pour le header seul).
   À noter : le stub fusionné n'a **jamais** été compilé nulle part (ni ici,
   ni sur le PC) — comme tous les stubs des Phases 3–5.
2. **Preuve GOP10** : spawn x264 `KEYINT_SEC=10` → log `keyint: 600` (@60 ips)
   / `keyint: 300` (@30 ips) ; si `keyint: 120` → env non pris → NO-GO.
   Preuve du correctif repli : spawn famille GPU indisponible +
   `KEYINT_SEC=10` → log `x264 fallback: keyint_sec=10` ET `keyint: 600`
   (au lieu de 120 sans correctif). Keyframes sur vraie scène : `[0]` seul
   sur contenu Vision-like (scenecut muet = résultat attendu, pas un échec) ;
   IDR sur coupe massive = OUI attendu. Débit ≈ −9 % vs GOP 2 s sur même
   scène (Linux : 1 157 vs 1 273 kbps). **Ingest Twitch ≥ 10 min** (GOP 10 s
   hors recommandation 2 s) : 0 warning / 0 drop, sinon NO-GO live — rester
   GOP 2 s.
3. **100 Takes par mode du dispatcher** (`off` / `reconfigure` / `patch62`),
   fork rebuildé avec la **v2** du patch 0065 ; keyframes vs `frameId` ±1,
   0 frame perdue, Take p95 ≤ 78 ms ; cas limites (Takes rapprochés, double
   commit même `frameId` = 1 IDR — vérifiable par le compte de keyframes —,
   CQP/x264 no-op en mode reconfigure, `PULSAR_TAKE_IDR_MODE=bogus` →
   warning + off, alias legacy seul → reconfigure). Voie 3 : 10 critères,
   un seul échec = abandon, retour voie 0. Voie 1 : 100 Takes par encodeur
   (x264, NVENC H.264, NVENC HEVC).
4. **Round-trips ROI** (un seul émetteur actif à la fois) : Solar d'abord
   (branche Solar `6cc11ca0`, `npm test` + `typecheck` + `lint` verts),
   puis Prism après arrêt complet de l'émetteur Solar (branche Prism
   `5b5d9e40`). Hint nominal → `{"accepted": true, "applied_regions": 2,
   "reason": "ok"}` ; rejets fail-open 2a–2k ; TTL 500 ms ; preuve A/B
   vraie scène (x264 ET NVENC H.264, 30 s min, mêmes Takes) : attendu PSNR
   texte +3 à +5 dB (Phase 3) — Linux Phase 5 : K +8,84 dB à débit −0,1 %,
   L +4,31 dB à +0,03 %. `clear_roi` à chaque Take. Carte par défaut
   (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`) : test séparé, noter si la bande
   par défaut correspond à la scène réelle. Latence Take p95 ≤ 78 ms avec
   l'émetteur actif. Décision #5 Mathias toujours ouverte : identifiants
   obs-websocket pour Solar.
5. **VMAF** : ffmpeg full + modèles (`model=path=`), sinon PSNR/SSIM
   seulement. Matrice corpus v2 (A / B / M / K / L + NVENC).
6. **Zéro-copie D3D11** : mesure seulement, aucun knob, aucune décision.
   **QSV** : pas ce PC (pas d'iGPU) — machine Intel requise, fermeture
   propre après le live. **Aucune commande NVENC AV1** (RTX 3070 Ampere,
   projet compatibilité matériel long terme).

## 4. Générateurs locaux (non poussés)

`~/workspace/pulsar-encoder/phase7/work/` : `fetch_remote.py` (téléchargement
API lecture seule), `analyze_roi.py` (ancres ROI), `fuse_final.py` (fusion),
`verify_fused_readonly.py` (vérification par lecture), `push_final_code.py` /
`push_final_docs.py` (pushs API), `remote/` (fichiers re-téléchargés :
unified, validation `80284309`, roi-solar, main, gop10.patch, 4 vérificateurs,
harnais unifié), `fused/` (arbre fusionné).

## 5. Livraison — poussée, vérifiée

- **Branche :** `Anaïs-Recherche-pulsar-encoder-final`, tête code
  `d95b37a65d9f312fec237c32af67bdcbe790573b` (commit code, parent
  `c2a26c17e92b1280e402ecbf54a5c82956366081`).
- **Vérification post-push :** blobs relus via l'API — stub `5f1a4e07b635`
  (428 206 o), header `aff1171d96b2` (= roi-solar/validation), plugin-main
  `1fa4d3fa53a3` (= roi-solar/validation). Main Pulsar `66bff3f3` inchangée
  (vérifié après push). Zéro 403, zéro run CI.
- **Différence connue avec le rapport local :** le rapport local
  (`~/workspace/pulsar-encoder/phase7/ch2-fusion-finale.md`) ajoute la tête
  finale (commit docs) ; cette copie de branche s'arrête à la tête code
  (le sha du commit docs n'existe pas encore au moment où le rapport est
  écrit — même cause que l'écart E2 Phase 6, signalée ici au lieu d'être
  tue).
