# Pulsar objectif 2 — Chantier 3/6 : ROI + hints côté Solar (phase 3)

**Date :** 2026-12-09. **Branche Pulsar :**
`Anaïs-Recherche-pulsar-roi-solar` (ZabLaboratory/Pulsar), depuis main
`66bff3f3e17279dbce4c4203bcfeb7f5fb337e22`, jamais main, jamais merge/release,
zéro run CI Lumencast, tests locaux uniquement. **Branche Solar :**
`Anaïs-Recherche-pulsar-roi-solar` (ZabLaboratory/Solar), depuis main
`c71eab937ef2a7be848506ad43983fd1d3b229e6`, fichiers neufs uniquement.
**Décision Mathias 2026-12-09 07:34 CET :** toutes les solutions en parallèle,
une branche par solution (6 chantiers) — l'émetteur Solar est celui-ci,
l'émetteur Prism est un chantier séparé.

## 0. Résumé — ce qui est livré

| Élément | Fait |
|---|---|
| Côté Pulsar : vendor `pulsar:SetSceneHints` + `add_roi`/`clear_roi` | **Réutilisé de la phase 2, vérifié sur base main** : patch appliqué à blanc sur main (`a80a4c5b` / `e46c94d0` inchangés), 3 fichiers octet-identiques au staging phase 2, checker **11/11**, harnais g++ **ALL CHECKS PASSED** |
| Correction phase 2 → phase 3 (CMake) | **Résolu** : le header neuf n'exige aucune modification CMake — `plugins/pulsar-frontend-stub/CMakeLists.txt` ne liste pas les headers, `include/` est sur le chemin d'inclusion. Le point ouvert phase 2 §8.1 est fermé. |
| Correction phase 2 → phase 3 (monotonie après resync) | **Nouveau, côté émetteur** : la séquence LSDP peut repartir de zéro après resync Solar alors que Pulsar garde son dernier accepté → l'émetteur garantit `max(séquence, dernierÉmis + 1)`. Aucun changement Pulsar nécessaire. |
| Côté Solar : module émetteur | **Neuf** : `src/engine/scene-hints-emitter.ts` (construction pure + client obs-websocket v5 minimal + heartbeat 250 ms + auth challenge/réponse) + tests vitest + README, sur branche Solar dédiée |
| Côté Solar : interface exacte + câblage | **Documentée** : ancres `NativeLsdpRuntime` (séquence, chemins scalaire/complet, `cut`), résolution des rects depuis la projection, options `MountOptions`, 5 points ouverts. Le câblage n'est **pas** appliqué (travail d'intégration Solar, avec sa toolchain) |
| Note Pulsar | **14,5/20 inchangée** — recherche + code en branche non validé sur Windows |

## 1. Côté Pulsar — réutilisation phase 2 (rien de neuf dans le code)

Base vérifiée avant application : main `66bff3f3`, stub sha `a80a4c5b`
(400 002 o), multi-stream sha `e46c94d0` (152 935 o) — **identiques aux
bases phase 2**. Le patch `pulsar-scene-hints.patch` (phase 2, 779 lignes)
est donc réappliqué tel quel, sans modification :

| Fichier (branche) | Contenu | sha256 vérifié |
|---|---|---|
| `plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h` | Nouveau, logique pure (validation, clamp, tri, TTL, carte par défaut) | `662b09e6…` (identique phase 2) |
| `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` | Patché (+306 lignes) : 2 procs, `refreshEncoderRoiOnTake`, rétention encodeur sans traçage, hook Take | `a4bdc74a…` (identique phase 2) |
| `plugins/pulsar-multi-stream/src/plugin-main.cpp` | Patché (+153 lignes) : `on_set_scene_hints`, request 20, pont proc | `1fcd5384…` (identique phase 2) |

Comportement (rappel phase 2) : `pulsar:SetSceneHints` fail-open, max 16
régions, `|priorité| ≤ 0,3` (clamp (0,3 ; 0,5], rejet > 0,5), côtés ≥ 16 px,
`frame_id` monotone, TTL 500 ms, `clear_roi()` inconditionnel à chaque Take
(hook `OnDualLaneCutCommitted`), carte par défaut texte +0,1 / fond −0,1
opt-in (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`, défaut off), `cut` informatif,
`complexity` stockée inutilisée. **Aucune correction du code Pulsar n'a été
nécessaire pour la variante Solar** : le contrat accepte déjà n'importe quel
`frame_id` monotone, et la ré-émission heartbeat (même `frame_id`) est
acceptée (seul le strictement inférieur est rejeté).

Correction phase 2 §8.1 (CMake) : relu
`plugins/pulsar-frontend-stub/CMakeLists.txt` (main, sha `a64228ea`) — les
sources `.cpp` sont listées explicitement, **les headers ne le sont pas** ;
`target_include_directories(... "${PROJECT_SOURCE_DIR}/include")` met le
dossier sur le chemin. Le header neuf est donc compilé sans aucune
modification CMake. Point fermé.

## 2. Côté Solar — ce qui a été lu (ZabLaboratory/Solar, main `c71eab93`)

| Fait | Ancre |
|---|---|
| Séquence LSDP monotone, strictement croissante | `src/engine/native-lsdp-runtime.ts` :57-77, :521-522 |
| Chemin scalaire rapide (émission possible) | même fichier, ~:600-620 (`sequence` :605, `patches.add`, `solar:lsdp-received`) |
| Chemin complet (émission + `cut`) | même fichier, ~:690-710 (`sequence` :696, `rendering`, `solar:lsdp-applied`) |
| Rects projetés (texels de scène globaux) | `src/scenes/native-composition-contracts.ts` (`NativeCompositionProjection`, `surfaces[].ownerPath`/`rect`, `groups[].bounds`) ; `src/engine/native-composition-session.ts` (`currentProjection`) |
| Document LSML courant | `native-lsdp-runtime.ts` (`this.document`, `this.hash`) |
| Options de montage | `src/types/index.ts` (`MountOptions`) |
| `ws` déjà en devDependency ; `WebSocket` global en CEF | `package.json` |

Détail complet + câblage pas à pas : `SOLAR-EMITTER-INTERFACE.md` (même
dossier). Le câblage (options, construction de l'émetteur, deux points
d'émission, `resolveChangedRects`) n'est pas appliqué ici : il touche des
fichiers existants du repo Solar et exige sa toolchain (`npm test`,
`typecheck`, `lint`) — travail d'intégration Solar, à faire dans la
branche Solar avec vérification locale.

## 3. Le module émetteur Solar (branche Solar, fichiers neufs)

`src/engine/scene-hints-emitter.ts` (zéro import Solar — rects déjà classés
+ URL en entrée) :

- **`buildSceneHint(input)`** (pur) : clamp au viewport, abandon des rects
  < 16 px (sinon Pulsar rejette le hint entier), priorités par défaut +0,1
  (changés) / −0,1 (fond plein cadre, toujours ajouté sauf opt-out), clamp
  ±0,3, tri par aire décroissante (fond d'abord, texte ensuite), max 16
  régions (fond + 15 changées, plus grandes gardées), `complexity` =
  aire changée / aire viewport [0,1] (estimation), `cut` tel que fourni,
  `null` si viewport ou `frame_id` invalide.
- **`SceneHintsEmitter`** : client obs-websocket v5 minimal (Hello op 0 →
  Identify op 1, auth SHA-256 challenge/réponse via WebCrypto → Identified
  op 2 → `CallVendorRequest` op 9 `pulsar/SetSceneHints` → réponse op 10),
  **heartbeat 250 ms** (même `frame_id`, contre le TTL Pulsar de 500 ms),
  **monotonie garantie côté émetteur** (`max(séquence, dernier + 1)` —
  correction resync, §0), fail-open total (aucune erreur ne remonte dans
  le runtime, tout passe par `onError`), transport injectable
  (`BrowserWebSocketTransport` par défaut, `WebSocket` global CEF).
- **`tests/unit/scene-hints-emitter.test.ts`** : logique pure, cycle de vie,
  auth v5, monotonie après resync, fail-open, transport navigateur, WebCrypto.
  Couverture visée 100 % (seuil du repo). **Non exécuté ici** (pas de
  toolchain Solar dans cette VM).

Vérifié localement (Node 24, type-stripping, module seul, aucun import
Solar) : chargement + hint nominal/bornes/16 max + cycle Identify →
`SetSceneHints` op 9 + monotonie 10 → 3 → 11 → 20 après resync simulé.

## 4. Tests faits (locaux, non-GPU)

| Test | Résultat |
|---|---|
| Patch phase 2 `--dry-run` + application réelle sur copies vierges de main | **OK** — 3 fichiers octet-identiques au staging phase 2 (sha256 §1) |
| `check_roi_phase2.py --pulsar-dir <arbre vérifié>` | **11/11 PASS** (mêmes lignes qu'en phase 2) |
| `scene-hints-harness.cpp` (g++ 13.3, `-Werror`) | **ALL CHECKS PASSED** |
| Header en TU g++ `-std=c++17 -Wall -Wextra -Werror` | **OK** (zéro warning) |
| Équilibrage accolades/parenthèses/crochets (stub + multi-stream patchés) | **OK** (delta 0 partout) |
| Module émetteur Solar (Node 24, type-stripping, module seul) | **OK** — chargement, hint nominal/bornes, cycle op 9, monotonie resync |
| Tests vitest Solar | **NON EXÉCUTÉS** — pas de toolchain Solar ici ; à lancer dans le repo Solar |
| Compilation MSVC + OBS + Qt (Pulsar et Solar) | **Impossible ici** — exige Windows |

## 5. Ce qui attend Windows / une décision

**Windows / toolchain :**
1. Compilation MSVC du stub + multi-stream patchés (branche Pulsar) — le
   seul risque résiduel est une API mal orthographiée (toutes vérifiées
   dans le fork) ; CMake vérifié sans changement (§1).
2. `npm test` + `typecheck` + `lint` dans le repo Solar (branche Solar).
3. Câblage §4 de l'interface (runtime + options + `resolveChangedRects`).
4. Round-trip live Solar → Pulsar (`accepted:true`, `applied_regions`),
   preuve ROI sur vraie scène (check-list ROI phase 2), `clear_roi` au
   Take, latence Take p95 (réf. 73–78 ms).
5. Reconnect/resync Solar en live : reprise des hints (monotonie
   émetteur), pas de ROI bloquée sur l'ancienne scène.

**Décisions pour Mathias (ouvertes, voir interface §5) :**
1. Qui fournit l'URL + le mot de passe obs-websocket à Solar (hôte Solar /
   Prism) ? Sans eux, l'émetteur ne démarre pas.
2. Rects sans projection native (`currentProjection == null` sur hôtes
   non natifs) : résoudre depuis la géométrie LSML (champs non vérifiés
   ici — lire `native-document.ts` avant) ou n'émettre que sur hôtes
   natifs ?
3. Classification des nœuds (texte vs autre) : non bloquante (priorité
   +0,1 par défaut sur tout nœud changé).
4. Lanes A/B : n'activer l'émetteur que sur la lane Program (un seul
   `lastAcceptedFrameId` côté Pulsar) ou accepter les rejets fail-open ?
5. Carte par défaut ROI opt-in (défaut off) : l'activer pour le 15 janvier
   ou la garder off tant que la bande n'est pas re-mesurée sur vraie scène ?
   (décision déjà ouverte en phase 2, inchangée).

## 6. Coût / risque pour le live du 15 janvier 2027

- **Coût runtime Solar : ~nul.** Les rects viennent des deltas LSDP déjà
  calculés et de la projection déjà calculée ; un hint par changement +
  heartbeat 250 ms (quelques centaines d'octets, loopback). Aucun
  nouveau calcul pixels, aucun nouveau port/protocole (même canal
  obs-websocket que tout le contrôle Pulsar).
- **Risque live : faible par construction (fail-open des deux côtés).**
  Hint absent / malformé / périmé / rejeté → encodeur strictement
  inchangé ; erreur transport Solar → `onError` seulement, jamais de
  throw dans le runtime ; `clear_roi()` à chaque Take empêche toute
  carte d'ancienne scène de survivre. Le pire cas est l'absence de gain
  (ROI dormante), pas une régression.
- **Risques restants (à fermer sur Windows) :** ROI mal placée si les
  rects résolus sont faux (priorité +0,1 au mauvais endroit = texte
  flouté ailleurs) — la résolution des rects (§4.5 de l'interface) est
  le point le plus délicat et n'est pas encore écrite ; carte par défaut
  (bande du banc compteur) non re-mesurée sur vraie scène — garder
  l'opt-in off tant que ce n'est pas fait ; lanes A/B (§5.4).
- **Ce chantier ne change rien au live tant que le câblage Solar (§4)
  n'est pas fait et validé** : sans émetteur câblé, personne n'appelle
  `SetSceneHints` et Pulsar se comporte exactement comme aujourd'hui.

## 7. Fichiers poussés

**Branche Pulsar `Anaïs-Recherche-pulsar-roi-solar`** (depuis main
`66bff3f3`, tête `6aebf0ded3d10844474e61ba5ad5f071180afd6a`, 8 fichiers, 8
commits, aucun 403) :
- `plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h` (nouveau)
- `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` (patché, base `a80a4c5b`)
- `plugins/pulsar-multi-stream/src/plugin-main.cpp` (patché, base `e46c94d0`)
- `docs/encoder-bench/phase3/roi-solar/pulsar-scene-hints.patch`
- `docs/encoder-bench/phase3/roi-solar/check_roi_phase2.py`
- `docs/encoder-bench/phase3/roi-solar/scene-hints-harness.cpp`
- `docs/encoder-bench/phase3/roi-solar/SOLAR-EMITTER-INTERFACE.md`
- `docs/encoder-bench/phase3/roi-solar/PHASE3-ROI-SOLAR-2026-12-09.md` (ce rapport)

**Branche Solar `Anaïs-Recherche-pulsar-roi-solar`** (depuis main
`c71eab93`, tête `f0b93b9db5a57e4383a7375e8de3ee0ba9af66aa`, 3 fichiers, 3
commits, aucun 403) :
- `src/engine/scene-hints-emitter.ts` (nouveau)
- `src/engine/scene-hints-emitter.README.md` (nouveau)
- `tests/unit/scene-hints-emitter.test.ts` (nouveau)

**Non poussé :** staging local (`~/workspace/pulsar-encoder/phase3/` :
copies de vérification, fichiers lus via gh.py), `work/` phase 2.

## 8. Hors scope (non touché)

- Les 5 autres chantiers (patch libobs n° 62, reconfigure NVENC, ROI
  Prism, GOP 10, cap QSV) : aucun fichier touché.
- Audit Blue, Grid VPS : non touchés.
- NVENC AV1 : hors scope (RTX 3070 Ampere).
- Main (Pulsar et Solar) : inchangée. Aucun merge/release, zéro run CI.
