# Pulsar objectif 2 — Phase 5, chantier 1 : unification IDR (patch62 × reconfigure)

**Date :** 2026-12-09
**Statut :** chantier livré et poussé en branche dédiée. Main Pulsar `66bff3f3` inchangée, zéro run CI Lumencast, zéro 403.
**Branche :** `Anaïs-Recherche-pulsar-idr-unified` (depuis main `66bff3f3`).
**Ne touche pas :** Blue, Grid, les 5 autres chantiers Phase 5, ni les branches sources (patch62 `2e854151`, reconfigure `76a5b88c`, validation `d4c762c8` — toutes intactes).
**Note Pulsar :** 14,5/20 inchangée — recherche + code en branche, rien livré en production, preuves Windows en attente.

## 0. Le conflit résolu

La phase 4 avait **exclu** le patch 62 de l'intégration, pour trois raisons :

| Raison phase 4 | Résolution dans ce chantier |
|---|---|
| Conflit d'ancre : hook stub `@@ -6030` (ancre main `vendor->freezeAfterFrontendRollback()` :6030) vs bloc reconfigure intégré :6403–6407 | **Un seul site d'appel** dans `OnDualLaneCutCommitted` : `self->requestTakeIdr(sceneSwitchTakeId, frameId)` (U18). Les deux anciens blocs disparaissent ; il n'y a plus qu'un seul hunk à cette ancre. |
| Redondance IDR (les deux mécanismes auraient forcé une IDR au même Take) | **Dispatcher unique + garde-fou** : `takeIdrServedFrameId.exchange(frameId) == frameId` → second appel no-op (U15). Une tentative refusée ne déclenche **pas** l'autre mécanisme : une seule IDR par Take, par construction. |
| Hook incompilable contre libobs stock (`obs_encoder_request_keyframe` inexistant sans fork 0065) | **Macro feature** : le patch 0065 **v2** définit `#define OBS_ENCODER_REQUEST_KEYFRAME 1` dans `libobs/obs.h`. Le stub compile le chemin patch62 sous `#ifdef` ; contre libobs stock, il compile en no-op + warning au boot (U17, U23). Le stub unifié est compilable contre libobs stock dans tous les modes. |

## 1. Design — `PULSAR_TAKE_IDR_MODE`

Variable d'environnement unique, boot-fixed, lue une fois au setup :

| Valeur | Mécanisme | Couverture |
|---|---|---|
| `off` (**défaut**) | Aucune IDR forcée — voie 0, GOP long + scenecut | Tous |
| `reconfigure` | Détour NVENC : `obs_encoder_update()` vide → `resetEncoder=1` + `forceIDR=1` au prochain encode, 0–1 frame après le Take | NVENC CBR/VBR seulement, pas CQP |
| `patch62` | API fork `obs_encoder_request_keyframe()` (patch 0065 v2), x264 `pic.b_keyframe = 1` / NVENC `NV_ENC_PIC_FLAG_FORCEIDR`, consommation unique côté encodeur | x264 + NVENC (QSV/AMF : refus loggé, pas d'erreur) |

**Défaut `off`, justifié :** les deux mécanismes étaient opt-in dans leurs branches sources (reconfigure : défaut off explicite ; patch62 : le hook ne compile que contre le fork reconstruit, il ne peut pas être actif par défaut sans casser le build stock). Sans la variable, le comportement est donc identique à main. Valeur inconnue ou vide → warning + `off` (fail-closed). Parsing insensible à la casse ; `0`/`false`/`no` = `off`.

**Alias historique :** `PULSAR_TAKE_IDR_RECONFIGURE=1` avec `PULSAR_TAKE_IDR_MODE` absente sélectionne `reconfigure` (compatibilité branche phase 4 / pack PC `run-pc-validation.ps1`). Si `MODE` est définie, elle gagne et l'alias est ignoré (loggé). `takeIdrReconfigureEnabled` vaut `(mode == Reconfigure)` par construction, donc le helper voie 3 garde sa propre garde sans double lecture d'env.

**Garde-fou d'unicité :** `std::atomic<uint64_t> takeIdrServedFrameId`, sentinelle `max()` (un `frameId` réel ne l'atteint jamais, le compteur part de 0). Le dispatcher est idempotent par Take : un double commit du même `frameId` ne produit qu'un seul appel au mécanisme. Le mode `off` retourne avant la garde (aucun marquage). Le teardown remet le mode à `Off` et la sentinelle à `max()` avant `obs_encoder_release` (U25).

**Log de boot (remplace la ligne `reconfigure detour ARMED|off`) :**
`[pulsar-take-idr] mode=%s (family=%s rate_control=%s encoder=%s)` — une seule ligne, vérifiable au démarrage. Si `mode=patch62` sans fork reconstruit : warning explicite une fois au boot (« reconstruire le fork ou utiliser `reconfigure` »), puis silence au Take (pas de spam d'un log par Take).

**Ce qui n'a pas changé :** le snapshot boot voie 3 (famille NVENC / CQP, repli x264 force CBR), le helper `requestTakeIdrOnTake` (recopié verbatim de la branche reconfigure), la règle de cycle de vie de `videoEncoder` (aucun nouveau pointeur), `clear_roi` / ROI non touchés, GOP 10 non touché. Le hook patch62 d'origine (`stub-take-hook.patch`, appel direct `obs_encoder_request_keyframe(self->videoEncoder)`) n'existe plus sous cette forme : l'appel vit dans `requestTakeIdrViaPatch62()` (méthode membre, `videoEncoder` direct — l'idiome du fichier).

## 2. Fichiers — branche, 2 commits

| Commit | Contenu |
|---|---|
| 1 — code | `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` (stub unifié, **+224/−1** vs main), `patches/0065-feat-libobs-encoder-request-keyframe.patch` (v2, +6 lignes vs v1) |
| 2 — docs | `docs/encoder-bench/phase5/idr-unified/` : ce rapport, `pulsar-frontend-stub-idr-unified.patch`, `check_idr_unified.py`, `idr-unified-harness.cpp`, `IDR-UNIFIED-PC-CHECKLIST.md` |

Le stub unifié est un fichier complet (pas un patch à appliquer sur le PC : la branche contient le code). Le patch `.patch` est fourni comme document de revue, vérifié `git apply --check` + application réelle octet-identique sur copie pristine. Le patch fork 0065 v2 reste un **document à appliquer sur le PC** avant le rebuild du fork (comme en phase 3/4).

## 3. Mesuré

### Vérificateur unifié `check_idr_unified.py` — 30/30

| Arbre | Résultat |
|---|---|
| Stub unifié (`--expect patched`) | **30/30** (U01–U30, dont U29/U30 : fragments harnais octet-identiques au stub) |
| Stub main pristine (`--expect pristine`, contrôle négatif) | **30/30** (présence correctement détectée absente, invariants U19/U26–U28 vrais) |

### Harnais C++ `idr-unified-harness.cpp` — g++ `-std=c++17 -Wall -Wextra -Werror`, 0 warning

Les fonctions `parse_take_idr_mode()` et `requestTakeIdr()` sont copiées octet pour octet du stub (injection par script, `inject-harness.py`, jamais recopiées à la main). Deux variantes de compilation, une par état de libobs :

| Variante | Résultat |
|---|---|
| `-DOBS_ENCODER_REQUEST_KEYFRAME=1` (build contre le fork 0065) | **28/28 ALL CHECKS PASSED** |
| Sans define (build contre libobs stock) | **27/27 ALL CHECKS PASSED** (le cas patch62 devient le no-op attendu) |

Cas couverts : parse (absent/alias/casse/vide/inconnue/MODE gagne sur l'alias), off = zéro appel, reconfigure NVENC CBR = update ×1 puis double dispatch même `frameId` = toujours ×1, Take suivant = ×2, x264 / CQP / encodeur null = no-op, alias legacy arme reconfigure, patch62 fork = `request_keyframe` ×1 sans reconfigure + refus sans repli vers l'autre mécanisme, patch62 stock = no-op sans repli, teardown remet le mode à off et le même `frameId` redevient servable après reset.

### Replays des vérificateurs sources (deltas documentés, pas des régressions)

| Vérificateur | Sur l'unifié | Détail |
|---|---|---|
| `check_reconfigure.py` (16) | **14/16** | FAIL [07] : l'ancien site d'appel direct `self->requestTakeIdrOnTake(...)` est remplacé par le dispatcher unique (couvert par U18). FAIL [16] : l'ancien log `reconfigure detour ARMED\|off` est remplacé par le log de mode (couvert par U22). Tout le reste (snapshot, teardown, unicité `obs_encoder_update`, pas de swap) passe. |
| `check_patch62.py` (28) sur fork v2-patché + stub unifié | **26/28** | P01–P17 (fork) : **18/18 PASS** — la v2 ne casse rien du patch 62. FAIL P18/P18b : le check textuel phase 3 cherche `obs_encoder_request_keyframe(self->videoEncoder)` **après** `vendor->takeCommitted` ; l'appel vit désormais dans la méthode membre `requestTakeIdrViaPatch62()` (`obs_encoder_request_keyframe(videoEncoder)`, sans `self->`, définie avant `OnDualLaneCutCommitted`). Couvert par U17/U20. P18c/P18d/P18e passent. |

### Patch fork 0065 v2

- `git apply --check` OK sur copie pristine du fork (pin `bd73b922`), application réelle OK, `git am` OK (commit `43c3194` en test local).
- `check_patch62.py --expect patched` sur l'arbre v2 : P01–P17 **18/18 PASS** (API, callback append-only, dispatch, x264/NVENC, 6/6 infos, pas de nouveau bit de cap, QSV intact, ABI).
- Delta v2 vs v1 : **+6 lignes** dans `libobs/obs.h` seulement (la macro + son commentaire). Le reste est octet-identique à la v1. Le PC doit utiliser **la v2 de cette branche**, pas la v1 de la branche patch62 (la v1 reste valide pour l'API, mais sans la macro le stub unifié compilerait le chemin patch62 en no-op silencieux au lieu de l'activer).

### Équilibre du fichier

Accolades 1255/1255, parenthèses équilibrées (pristine 1237/1237). `obs_encoder_update` : 1 occurrence dans tout le fichier. `obs_encoder_request_keyframe` : 1 occurrence (dans `ViaPatch62`). Aucun `obs_output_set_video_encoder2`.

## 4. Bloqué — rien de nouveau, tout attend le PC Windows

- **Compilation MSVC impossible ici** (pas de MSVC, pas de SDK OBS/Qt, pas de GPU — prouvé phase 4). Le stub unifié n'a **jamais** été compilé. Seul le harnais g++ (logique pure extraite) compile ici.
- **Risque patch 62 inchangé :** `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans les en-têtes du SDK NVENC vendu (absent du repo), sinon échec de build sur `nvenc.c`. À lever au build fork.
- **Preuves d'exécution :** 100 Takes par mode (`off` / `reconfigure` / `patch62`), keyframes vs `frameId` ±1, latence Take p95 ≤ 78 ms, 0 frame perdue — voir `IDR-UNIFIED-PC-CHECKLIST.md`. Le mode `patch62` exige le fork reconstruit avec la **v2** ; le mode `reconfigure` exige libobs stock + NVENC CBR/VBR.
- **Non couvert par ce chantier :** l'interaction GOP 10 × IDR unifiée (la branche validation `d4c762c8` intègre GOP 10 + reconfigure, pas le dispatcher ; la fusion GOP 10 + dispatcher est un travail d'intégration ultérieur, pas de ce chantier), et le choix du mode par défaut pour le live du 15 janvier (décision opérateur : `off` aujourd'hui, `reconfigure` ou `patch62` après preuves PC).

## 5. Ce qui attend le PC Windows (Desktop-6DJBJGG, RTX 3070)

Ordre exact dans `IDR-UNIFIED-PC-CHECKLIST.md` : (1) build stub unifié contre libobs **stock** dans les 3 modes — le build doit passer dans les 3 cas, `mode=patch62` loggue le warning et ne force rien ; (2) appliquer le patch 0065 **v2**, rebuild du fork, rebuild du stub, vérifier `mode=patch62` dans le log de boot **sans** warning ; (3) 100 Takes par mode, `ffprobe` keyframes ±1, 0 frame perdue, Take p95 ≤ 78 ms ; (4) cas limites : `PULSAR_TAKE_IDR_MODE=bogus` → warning + off, alias legacy seul → reconfigure, Takes rapprochés (double commit même `frameId` = 1 IDR, vérifiable par le compte de keyframes), CQP + x264 en mode reconfigure = no-op loggé. Aucune commande NVENC AV1.

## 6. Générateurs locaux (non poussés, dans `~/workspace/pulsar-encoder/phase5/idr-unified/work/`)

`apply-unified.py` (applique les 8 hunks au stub pristine, ancres à occurrence unique), `inject-harness.py` (copie les fonctions stub → harnais), `make-patch62-v2.py` (v1 → v2), `stub-pristine.cpp` / `stub-unified.cpp`, `test-apply/` (preuve `git apply` octet-identique), `test-obs-v2/` (fork v2-patché), `test-am-v2/` (preuve `git am`), `pulsar-unified/` (arbre de test check_patch62), `harness-fork` / `harness-stock` (binaires de test).

## 7. Livraison — poussée, vérifiée

- **Branche :** `Anaïs-Recherche-pulsar-idr-unified`, tête **`c2a26c17e92b1280e402ecbf54a5c82956366081`** (2 commits : code `62e3be72a26940ee05e6a362811de0d336493c7b`, docs `c2a26c17...`).
- **Vérification post-push :** stub relu via l'API GitHub, md5 `a40486ac2411bb57a8462df077e03b28` = local, octet-identique. Main Pulsar **`66bff3f3` inchangée** (vérifié après push). Zéro 403, zéro run CI.
- **Non fait :** mise à jour de GOAL.md / rapport Phase 5 global — aucun rapport Phase 5 coordonné n'existe encore (seul `phase5/qsv-v1/` d'un autre chantier est présent) ; c'est au coordinateur de fusionner. Blue / Grid non touchés. Les 5 autres chantiers Phase 5 non touchés.
