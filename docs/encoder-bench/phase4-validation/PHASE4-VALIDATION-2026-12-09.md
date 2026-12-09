# Pulsar objectif 2 — Phase 4 : branche d'intégration de validation

**Date :** 2026-12-09
**Branche :** `Anaïs-Recherche-pulsar-encoder-validation` (depuis main Pulsar `66bff3f3`)
**Statut :** créée et poussée — 1 commit, 26 fichiers, main inchangée, zéro run CI, zéro 403.
**Hors scope :** NVENC AV1 (long terme), Blue/Grid (non touchés).

## 1. Patchs intégrés (3/4 chantiers code + docs)

| Patch | Source (tête) | Contenu intégré | Fichiers |
|---|---|---|---|
| GOP 10 s + scenecut (voie 0) | `Anaïs-Recherche-pulsar-gop10` / `31f63b67` | correctif `applyX264Defaults` : `keyint_sec` suit `PULSAR_VIDEO_KEYINT_SEC` aussi en repli x264 | stub +22/−11, `docs/.../gop10/` (8 fichiers) |
| Reconfigure NVENC (voie 3, tactique IDR) | `Anaïs-Recherche-pulsar-idr-reconfigure` / `76a5b88c` | `requestTakeIdrOnTake()` + 3 atomiques + snapshot boot, IDR 0–1 frame au Take, opt-in `PULSAR_TAKE_IDR_RECONFIGURE=1` | stub +95/−1, `docs/.../reconfigure/` (5 fichiers) |
| ROI Solar + Prism (côté Pulsar) | `Anaïs-Recherche-pulsar-roi-solar` / `ad18b4b7` et `Anaïs-Recherche-pulsar-roi-prism` / `dc6483d7` | vendor `pulsar:SetSceneHints`, `add_roi`/`clear_roi`, `clear_roi` à chaque Take, carte par défaut opt-in | header +218, stub +306, multi-stream +154/−1, `docs/.../roi-solar/` (5 fichiers) + `docs/.../roi-prism/` (4 fichiers) |

**Total code :** 3 fichiers, +795/−13 (stub +423/−12, header `pulsar-scene-hints.h` +218, `plugin-main.cpp` +154/−1).
**Total branche :** 26 fichiers (3 code + 22 docs phase 3 + ce rapport).

**Identité vérifiée :** le patch ROI côté Pulsar est le même pour Solar et Prism —
`pulsar-scene-hints.patch` sha identique dans les deux branches (`579c5a5ff361`),
`plugin-main.cpp` et `pulsar-scene-hints.h` intégrés octet-identiques à la branche
roi-solar. Un seul code ROI côté Pulsar, deux émetteurs possibles côté client (§2).

## 2. Choix d'émetteur ROI en v1 : Solar principal, Prism filet

Un seul émetteur actif à la fois en v1 (décision phase 3, confirmée ici).

- **Solar = voie principale.** Seul émetteur qui connaît les rects texte
  (`buildSceneHint`, fond plein cadre −0,1 libobs + max 15 régions changées à +0,1,
  max 16 régions). Gain texte +3,7 dB mesuré phase 2, à prouver sur vraie scène.
  Côté Pulsar, rien à activer : le vendor accepte tout hint conforme au contrat.
  Carte par défaut opt-in côté Pulsar : `PULSAR_SCENE_HINTS_DEFAULT_MAP=1` (défaut off).
- **Prism = filet activable.** Émet le fond plein cadre seul (priorité libobs −0,1),
  sans `complexity`, après chaque Take vérifié (`frame_id` exact du `TakeCommitted`).
  Gate côté Prism : `PRISM_SCENE_HINTS_EMIT=1` (défaut off). Ne pas activer en
  croyant acheter le gain texte : fond seul = −2,6 dB texte mesuré sur le corpus
  compteur, à re-mesurer sur vraie scène avant activation.
- **Règle d'activation :** Solar OU Prism, jamais les deux ensemble — deux émetteurs
  écriraient la même carte ROI avec des `frame_id` concurrents (le stub accepte le
  hint le plus frais, l'autre serait perdu ou écrasé au Take suivant).

## 3. Conflit GOP10 × reconfigure — résolu (1 hunk, main levée)

`git apply` du patch reconfigure sur le stub déjà patché GOP10 : 6/7 hunks OK,
**hunk #5 rejeté**.

- **Fichier :** `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`
- **Hunk :** `@@ -6289,12 +6357,15 @@` (reconfigure.patch, lignes 99–115) — hoisting de
  `std::string rateControl = "CBR";` hors du bloc `if (!encoderFallback)`.
- **Cause :** le patch GOP10 a inséré le bloc de parse `PULSAR_VIDEO_KEYINT_SEC`
  (lignes 6294–6305 du fichier patché : `int keyintSec = 2;` + `getenv` + log de
  rejet) entre `OBSDataAutoRelease vEncSettings = obs_data_create();` et
  `if (!encoderFallback) {`. Le contexte attendu par le hunk #5 (ces deux lignes
  adjacentes) n'existe plus.
- **Résolution appliquée (sémantique identique au patch d'origine) :** la déclaration
  `std::string rateControl = "CBR";` + son commentaire sont insérés juste avant
  `if (!encoderFallback) {`, c'est-à-dire après le bloc de parse `keyintSec`
  (stub intégré : ligne 6684), et la déclaration intérieure au bloc est supprimée.
  Le snapshot `effectiveRateControl` (ligne 6770) lit donc la même variable, dans
  les deux chemins (primaire et repli x264 → CBR). Vérifié par `check_reconfigure.py`
  16/16, dont le check 09 (repli x264 force CBR dans le snapshot).

## 4. Patch 62 EXCLU — conflit documenté + raisons de fond

Le hook stub du patch 62 (`stub-take-hook.patch`, 18 insertions) **n'entre pas
proprement** : `git apply --check` échoue sur le stub intégré.

- **Fichier :** `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`
- **Hunk unique :** `@@ -6030,6 +6030,24 @@` (stub-take-hook.patch) — insertion du bloc
  `obs_encoder_request_keyframe(self->videoEncoder)` + log de refus, entre la
  fermeture du bloc vendor et le log `TakeCommitted`.
- **Ancre main (pristine) :** ligne 6030 `vendor->freezeAfterFrontendRollback();`,
  puis ligne 6033 `blog(LOG_INFO, "[pulsar-dual-lane] TakeCommitted count=...`.
- **Ancre intégrée :** le bloc reconfigure (voie 3) occupe déjà exactement cet
  emplacement — lignes 6403–6407 : commentaire « Voie 3: the cut committed… » +
  `if (!sceneSwitchTakeId.empty()) self->requestTakeIdrOnTake(sceneSwitchTakeId, frameId);`
  entre la ligne 6399 (`freezeAfterFrontendRollback`) et la ligne 6409 (log
  `TakeCommitted`). Le contexte attendu par le hook 62 (fermeture vendor
  immédiatement suivie du log) n'existe plus.
- **Ce n'est pas qu'un conflit de contexte :**
  1. **Redondance fonctionnelle.** Les deux hooks forcent une IDR au même Take,
     sur la même frame suivante, par deux mécanismes différents (API libobs 0065
     vs reconfigure NVENC). La voie 3 est déjà la tactique IDR retenue pour le
     live ; le patch 62 est la solution de fond, qui ne doit pas retarder le live.
  2. **Cassure de build contre libobs stock.** Le hook appelle
     `obs_encoder_request_keyframe()`, qui n'existe pas sans le fork patché
     (0065). L'inclure rendrait toute la branche d'intégration incompilable tant
     que le fork n'est pas reconstruit — alors que GOP10 + reconfigure + ROI
     compilent contre libobs stock.
  3. **Le vérificateur ROI l'interdit explicitement.** `check_roi_phase2.py`
     P2-10 exige zéro référence à `obs_encoder_request_keyframe` (PASS sur
     l'intégré) : le hook 62 ferait échouer P2-10.
- **Résolution si le patch 62 doit rejoindre l'intégration plus tard :** insérer
  son bloc après le bloc reconfigure (ligne 6408), une fois le fork reconstruit
  avec `patches/0065-*`, et relâcher P2-10. Le matériel reste disponible dans sa
  branche : `Anaïs-Recherche-pulsar-idr-patch62` / `2e854151`
  (`docs/encoder-bench/phase3/patch62/`, patch fork 0065 + hook + `check_patch62.py`).
  Le patch fork 0065 lui-même ne touche pas le dépôt Pulsar (il s'applique au
  fork obs-studio) : rien d'autre du chantier 62 n'était intégrable ici.
- **Preuve de l'exclusion par les vérificateurs :** `check_patch62.py` sur
  l'intégré = 25/28 — les 18 checks côté fork (0065) PASSENT, seuls les 3 checks
  du hook stub échouent (P18, P18b, P18e, §5).

## 5. Résultats des vérificateurs (rejoués sur le code intégré)

Exécutés le 2026-12-09 sur `work/integrated/` (stub main sha `a80a4c5b`,
multi-stream sha `e46c94d0`). Logs bruts : `~/workspace/pulsar-encoder/phase4-validation/work/results/`.

| Vérificateur | Résultat intégré | Contrôle / lecture |
|---|---|---|
| `check_gop10_fix.py` | **12/12 PASS** (exit 0) | correctif GOP10 présent et complet |
| `check_reconfigure.py` | **16/16 PASS** (exit 0) | voie 3 présente, snapshot CBR repli OK, accolades équilibrées |
| `check_roi_phase2.py` | **11/11 PASS** (exit 0) | vendor + add/clear_roi + hook Take + P2-10 (pas de `request_keyframe`) |
| `check_roi_libobs.py` | **8/11** (exit 1) | ROI-6 FAIL + IDR-3 FAIL = les deux effets voulus de l'intégration (voir ci-dessous) ; ROI-4a SKIP pré-existant |
| `check_patch62.py` (--expect patched) | **25/28** (exit 1) | 18/18 fork PASS ; 3 échecs = hook stub exclu (P18, P18b, P18e) |

**Lecture des deux FAIL de `check_roi_libobs.py` :** ce vérificateur documente
l'état *pristine* phase 1 (stub sans ROI, sans IDR). Sur main pristine, il donne
10/11 (seul ROI-4a SKIP : `nvenc-compat.c` absent de la copie locale du fork,
pré-existant, hors Pulsar). Sur l'intégré, ROI-6 FAIL (le stub appelle désormais
`obs_encoder_add_roi`, stub :2771 — c'est l'intégration ROI elle-même) et IDR-3
FAIL (forçage IDR au Take présent, stub :3669 — c'est la voie reconfigure). Ces
deux FAIL sont attendus et prouvent que l'intégration a bien eu lieu ; ils ne
sont pas des régressions.

**Non vérifié ici (comme en phase 3) :** compilation MSVC + OBS + Qt impossible
dans la VM (pas de MSVC, pas de SDK OBS, pas de GPU). Le stub intégré n'a pas été
compilé ; la compilation reste à prouver sur le PC Windows (check-lists dans
`docs/encoder-bench/phase3/*/`, §6).

## 6. Ce qui attend Windows (PC Desktop-6DJBJGG, RTX 3070)

- Build MSVC du stub intégré (GOP10 + reconfigure + ROI), build Prism, `npm test /
  typecheck / lint` Solar.
- 100 Takes voie reconfigure : keyframes `ffprobe` ±1 frame, NVENC H.264/HEVC,
  latence Take p95 ≤ 78 ms, 0 frame perdue.
- GOP 10 s : spawn `KEYINT_SEC=10` → `keyint: 600` ; spawn famille GPU indisponible
  → `x264 fallback: keyint_sec=10` ; ingest Twitch ≥ 10 min (GOP 10 s hors
  recommandation 2 s, non testé en réel).
- Round-trip ROI Solar → Pulsar et Prism → Pulsar (un seul émetteur à la fois),
  preuve ROI sur vraie scène, VMAF.
- Patch 62 (hors de cette branche) : reconstruire le fork avec `patches/0065-*`,
  puis 100 Takes x264 + NVENC, QSV → `false` sans crash.

## 7. Hors périmètre de cette branche

- **Cap ROI QSV** (`Anaïs-Recherche-pulsar-roi-qsv` / `cfd72892`) : patch fork
  2 lignes (v1 dépréciée), rien dans le dépôt Pulsar, PC live sans QSV — non
  intégré, reste dans sa branche.
- **NVENC AV1** : projet compatibilité matériel long terme, non touché.
- **Blue / Grid** : non touchés.
