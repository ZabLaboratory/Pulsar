# Pulsar objectif 2 — Chantier 4/6 : ROI + hints côté Prism

**Date :** 2026-12-09. **Statut :** livré et poussé en branches de
recherche. Rien en production, jamais main, jamais merge/release,
zéro run CI Lumencast, tests locaux uniquement.
**Décision cadre :** 2026-12-09 07:34 CET — toutes les solutions en
parallèle, une branche par solution (6 chantiers).

## 0. Têtes de branches poussées

| Repo | Branche | Base main | Tête | Contenu |
|---|---|---|---|---|
| ZabLaboratory/Pulsar | `Anaïs-Recherche-pulsar-roi-prism` | `66bff3f3` | `7484fbda` | Vendor `pulsar:SetSceneHints` + ROI (port Phase 2) + docs phase 3 |
| ZabLaboratory/Prism | `Anaïs-Recherche-pulsar-roi-prism` | `e00c8533` | (voir §5) | Émetteur `PulsarSceneHintsEmitter` + test + câblage `AntennaArm` + doc |

Main des deux repos inchangée. Aucun 403 (arrêt net prévu au premier
403, non déclenché). NVENC AV1 hors scope. Aucun LSDP/LSML/Blue dans
Pulsar (seuls des hints dérivés : rectangles + classe + priorité).
Audit Blue et Grid VPS non touchés.

## 1. Côté Pulsar : port du chantier ROI Phase 2

Le code Phase 2 (branche `Anaïs-Recherche-pulsar-encoder-gop-av1`,
tête `1b5583c3`) est porté tel quel sur la nouvelle branche depuis
main — les blobs de base sont identiques à main (vérifié : stub
`a80a4c5b`, multi-stream `e46c94d0`, lus sur main avant le port).

| Fichier | Changement |
|---|---|
| `plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h` (nouveau, 218 lignes) | Logique pure : validation, clamp, tri, TTL, carte par défaut. Aucune dépendance libobs |
| `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` (+306 lignes) | 2 procs (`pulsar_scene_hints_set` / snapshot), `obs_encoder_add_roi()` / `clear_roi()` dans `PulsarRuntimeTelemetry`, hook `refreshEncoderRoiOnTake` dans `OnDualLaneCutCommitted`, rétention encodeur sans traçage |
| `plugins/pulsar-multi-stream/src/plugin-main.cpp` (+153 lignes) | `on_set_scene_hints`, enregistrement `SetSceneHints`, compteur 19 → 20 |

Règles inchangées (contrat §3.2) : max 16 régions, `|priorité| ≤ 0,3`
(contrat ; clamp à ±0,3 côté stub dans `(0,3 ; 0,5]`, rejet au-delà),
côtés ≥ 16 px, `frame_id` monotone, TTL 500 ms, `clear_roi()`
inconditionnel à chaque Take, `cut` informatif seulement, `complexity`
stockée inutilisée (M4/M5), carte par défaut texte −0,1 / fond +0,1
(qoffset ; priorités libobs texte +0,1 / fond −0,1) opt-in
`PULSAR_SCENE_HINTS_DEFAULT_MAP=1` (défaut off).

**Correction/fermeture d'un point ouvert Phase 2 (§8.1) :** le CMake
du stub liste uniquement les `.cpp` ; les headers ne sont pas listés
explicitement et `include/` est sur le chemin d'inclusion
(`target_include_directories PUBLIC "${PROJECT_SOURCE_DIR}/include"`).
`#include "pulsar-scene-hints.h"` résout donc sans aucune modification
CMake — vérifié sur `plugins/pulsar-frontend-stub/CMakeLists.txt`
(main).

**Re-vérification du port :** patch Phase 2 appliqué sur copies
vierges de main → fichiers octet-identiques aux fichiers patchés
Phase 2 (stub sha256 `a4bdc74a…`, multi-stream `1fcd5384…`, header
`662b09e6…`) ; `check_roi_phase2.py` **11/11** ; harnais g++
**ALL CHECKS PASSED**. (Une erreur de staging — header dupliqué par
application du patch sur une copie pré-existante — a été détectée par
le sha256 et corrigée avant la poussée ; le fichier poussé est le
header 218 lignes, sha256 `662b09e6…`.)

## 2. Côté Prism : l'émetteur

Fichiers (branche Prism, même nom) :

| Fichier | Contenu |
|---|---|
| `src/main/runtime/pulsar/pulsar-scene-hints.ts` (nouveau) | `PulsarSceneHintsEmitter` + fonctions pures (validation miroir, construction, parse réponse) |
| `src/main/runtime/pulsar/_test/pulsar-scene-hints.test.ts` (nouveau) | Tests vitest, mêmes cas que le harnais local (§4) |
| `src/main/broadcast/engine/antenna-arm.ts` (patché, 3 hunks) | Câblage : émission après Take vérifié, dans `send()` |
| `docs/encoder-bench/phase3/roi-prism/PRISM-SCENE-HINTS-2026-12-09.md` | Doc module + câblage + interface exacte |

**Ce que l'émetteur fait.** Après chaque Take vérifié
(`prepareAndTake` → `TakeCommitted`, `frameId` exact), il appelle
`CallVendorRequest("pulsar", "SetSceneHints", {frame_id, regions,
cut: true})` sur le canal obs-websocket loopback déjà utilisé par
`PulsarSceneSwitch`. Régions v1 : **fond plein cadre uniquement**
(priorité libobs −0,1), viewport lu sur `pulsar:GetVideoSettings`
(`width`/`height` = taille de sortie, sans downscale) et mis en cache
par `runtimeInstanceId` (résolution boot-fixed). Pas de `complexity`
(aucun estimateur de mouvement dans Prism). Pas de régions texte :
voir §3.

**Garanties.** Fail-open strict : `emitTakeHints` ne lève jamais —
canal absent, viewport illisible, réponse malformée, `frame_id`
régressé → `{emitted: false, reason}` + log journal Prism
(`prism.antenna`). Validation miroir du contrat côté émetteur (Prism
n'envoie jamais un hint que Pulsar rejetterait). Garde `frame_id`
monotone locale. Gate `PRISM_SCENE_HINTS_EMIT=1` (défaut off) : sans
elle, zéro appel obs-ws — le chemin Take est bit-identique à main.
Point d'extension : `textRegions` dans `buildTakeHints` (validées,
triées fond-d'abord) pour le jour où Solar publie ses rects texte.

## 3. Pourquoi Prism n'émet pas de régions texte (fait vérifié)

Prism reçoit de Solar un plan de composition native (`viewport` +
`surfaces[]` avec `rect` + `groups[]` avec `bounds`) — mais aucune
classe texte : le texte vit dans le rendu CEF de Vision, et « all
layout geometry remains owned by Vision »
(`native-composition-consumer.ts:161`). Une surface de capture (jeu,
caméra) n'est ni du `text` ni du `background` : la mapper sur
`background` pénaliserait en QP exactement le contenu qui doit rester
net ; la mapper sur `text` serait un mensonge sémantique. La v1
émet donc le fond seul. Conséquence mesurée (recherche §5.4 N7) :
**−29 % bits en CRF pour −2,6 dB texte** — une économie de bits, pas
un gain de qualité texte. Le gain texte +3,7 dB (−0,1, N5) reste
l'apanage de l'émetteur Solar (chantier 3/6).

## 4. Tests locaux (non-GPU)

| Test | Résultat |
|---|---|
| Patch Phase 2 sur copies vierges main → octet-identique | OK |
| `check_roi_phase2.py` sur le code porté | **11/11** (contrôle négatif pristine : 2/11) |
| Harnais g++ `scene-hints-harness.cpp` (`-Werror`) | **ALL CHECKS PASSED** |
| Harnais Node `run-emitter-checks.mjs` (type-stripping natif, 9 cas) | **9/9** — nominal, cache viewport, monotonie, désactivé = 0 appel, obs en panne = pas de throw, `GetVideoSettings` illisible = pas de `SetSceneHints` |
| `tsc --noEmit` strict + `noUncheckedIndexedAccess` (TS 5.9.3) du module | **0 erreur** |
| `tsc --noEmit` strict du test vitest (stub `vitest` minimal) | **0 erreur** |
| `tsc --noEmit` strict du câblage `antenna-arm.ts` + émetteur + `pulsar-scene-switch.ts` (miroir partiel du repo) | **0 erreur dans les fichiers touchés** (les seules erreurs sont des modules frères absents du miroir, fichiers non touchés) |
| Prettier (`printWidth 80`, config repo) des 3 fichiers TS touchés | Propre |

Non fait, exige Windows : compilation MSVC + OBS + Qt du stub et de
multi-stream patchés ; `npm run typecheck` / `vitest run` complets
dans le repo Prism (chaîne Electron, non installable ici) ; round-trip
vendor live ; preuve ROI sur vraie scène.

## 5. Têtes poussées et vérification

| Repo | Tête | Commits (cette branche) | Vérification |
|---|---|---|---|
| Pulsar | `7484fbda` | 3 code (header, stub, multi-stream) + 5 docs | 3 blobs code relus sur la branche, octet-identiques (header `aff1171d…`, stub `d47637c6…`, multi-stream `1fa4d3fa…`) ; 4 docs relus, octet-identiques |
| Prism | `3ed6d9aa` | 4 (émetteur, test, câblage, doc) | 4 blobs relus sur la branche, octet-identiques (émetteur `3c0cfe9a…`, test `568b5d11…`, antenna-arm `1c8f2cd3…`, doc `862cb741…`) |

Vérification des bases avant poussée : main Pulsar `66bff3f3`
(inchangée), main Prism `e00c8533` ; blobs de base du port Phase 2
identiques à main. Aucun 403.

## 6. Fichiers (branche Pulsar, `docs/encoder-bench/phase3/roi-prism/`)

- `PHASE3-ROI-PRISM-2026-12-09.md` (ce rapport)
- `SOLAR-VS-PRISM-2026-12-09.md` (comparaison explicite, §7 résumé)
- `PC-WINDOWS-CHECKLIST-ROI-PRISM.md` (validation Windows, §8)
- `pulsar-scene-hints.patch` (copie du patch Phase 2, traçabilité du port)

Non poussés : `work/` (staging local : test-apply, tscheck,
tscheck-prism), `prism/` (copies de travail de l'émetteur et du
harnais — les fichiers de référence sont ceux des branches).

## 7. Comparaison Solar vs Prism (résumé)

Détail : `SOLAR-VS-PRISM-2026-12-09.md`.

| | Solar | Prism (v1) |
|---|---|---|
| Régions texte | Oui, bbox exactes | Non (fond seul) |
| `frame_id` / `cut` | Compteur Vision / connu | Exacts (auteur du Take) |
| `complexity` | Estimable (deltas LSDP) | Absente |
| Latence ROI | ~0 frame (hint avant la frame) | ~1 aller-retour loopback post-Take ; frame du Take non couverte |
| Canal | À construire | Existe déjà |
| Gain atteignable | Texte +3,7 dB + fond −29 % bits | Fond seul : −29 % bits, −2,6 dB texte |
| Recommandation | Voie principale (gain texte) | Filet activable pour le 15 janvier si Solar pas prêt |

**Un seul émetteur actif à la fois (v1) :** le stub accepte le
dernier hint à `frame_id` monotone — un hint Solar à `frame_id`
Vision élevé ferait rejeter le hint Prism post-Take comme régressé
(et inversement). La coexistence exige une discipline d'ordre
(Solar prioritaire, Prism seulement sans hint Solar frais) —
décision ouverte.

## 8. Ce qui attend Windows

Détail opérationnel : `PC-WINDOWS-CHECKLIST-ROI-PRISM.md`.

1. Build MSVC du stub patché + multi-stream (vérifier l'include du
   header, aucun changement CMake requis).
2. Build Prism (Electron) avec l'émetteur, `PRISM_SCENE_HINTS_EMIT=1`.
3. Round-trip : Take → hint émis → réponse vendor `accepted:true,
   applied_regions:1` + log `[pulsar-scene-hints] applied=1/1` +
   journal Prism ; cas désactivé = zéro appel.
4. Preuve ROI fond seul : débit et PSNR global/bande texte, x264 et
   NVENC H.264, 2 Takes minimum ; vérifier `clear_roi` au Take et
   l'absence de régression latence Take p95 (réf. 73–78 ms).
5. TTL / monotonie réelles : hint retardé, `frame_id` régressé,
   respawn Pulsar (cache viewport invalidé par `runtimeInstanceId`).

## 9. Coût / risque pour le live du 15 janvier 2027

- **Risque direct : nul par défaut.** Gate off des deux côtés
  (émetteur Prism off, carte par défaut Pulsar off) : sans activation
  explicite, le comportement est bit-identique à main.
- **Risque à l'activation (Prism seul) : faible.** Le chemin Take
  n'est pas modifié (appel après le journal `sent`, émetteur non
  levant) ; le pire cas est un hint ignoré (ROI absente, encodeur
  inchangé). Le seul effet qualité est celui du fond seul : −29 %
  bits en CRF mais −2,6 dB texte mesurés sur le corpus compteur —
  **à re-mesurer sur vraie scène avant d'activer pour le live** (le
  fond d'une vraie scène n'est pas le fond plat du banc).
- **Gain attendu (Prism seul) : économie de bits, pas qualité texte.**
  Ne pas vendre la variante Prism comme le gain +3,7 dB : ce gain
  exige l'émetteur Solar.
- **Décisions ouvertes pour Mathias :** activer Prism seul pour le
  15 janvier (fond seul) ou attendre Solar (gain texte) ; discipline
  d'ordre si les deux émetteurs coexistent ; publication des rects
  texte Solar → Prism ; carte par défaut Pulsar on/off ; `cut`
  informatif ; cap ROI QSV (ajouter au fork ou renoncer).

## 10. Hors scope (non touché)

- Chantiers 1/6 (patch libobs n° 62), 2/6 (reconfigure NVENC), 3/6
  (ROI Solar), 5/6 (GOP 10), 6/6 (cap QSV) : rien lu ni modifié
  pour eux au-delà des rapports Phase 1/2 cités.
- NVENC AV1 (RTX 3070 Ampere, H.264/HEVC seulement).
- Ni main, ni merge/release, ni CI.
