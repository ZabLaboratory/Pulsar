# Pulsar objectif 2 — Phase 2 : avancement (4 chantiers en parallèle)

**Date :** 2026-12-09
**Statut :** Phase 2 livrée et poussée en branche. Rien dans Pulsar lui-même n'est
appliqué en production : tout est en branche de recherche, à valider sur le PC
Windows ce soir ou par décision de Mathias.
**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1` (ZabLaboratory/Pulsar),
base Phase 1 `3380083e`, main `66bff3f3` inchangée, zéro run CI Lumencast.
**Méthode :** 4 sous-agents en parallèle (GOP, ROI, IDR, check-list PC), un seul
push groupé par le coordinateur, arrêt net au premier 403.
**NVENC AV1 :** projet compatibilité matériel long terme, hors scope (décision
Mathias 2026-12-09). RTX 3070 Ampere encode H.264/HEVC seulement.

## 0. Résumé — ce qui est fait, ce qui est mesuré, ce qui bloque

| Chantier | Verdict |
|---|---|
| 1. GOP long + scenecut | **Validé en débit, NON sur l'alignement** : GOP 10 s = −9,1 % débit, mais 0 IDR sur les Takes — le scenecut ne voit pas les Takes Vision-like |
| 2. ROI en branche | **Implémentation préparée et poussée** : `pulsar:SetSceneHints` + `obs_encoder_add_roi()`, fail-open, 11/11 vérifié — compilation et preuve live exigent Windows |
| 3. IDR au Take | **Trois voies préparées, rien appliqué** : patch libobs n° 62 recommandé comme solution de fond, détour NVENC comme tactique, recréation rejetée pour le live |
| 4. Check-list PC Windows | **Finale, prête** : 11 encodes + 2 optionnels, VMAF, latence Take p95, zéro-copie en mesure seulement |

Note Pulsar : **14,5/20 inchangée** — recherche + bench + code en branche non
validé sur Windows, pas de code livré en production.

## 1. Chantier 1 — GOP long + scenecut (voie par défaut)

Rapport : `docs/encoder-bench/phase2/gop/PHASE2-GOP-SCENECUT-2026-12-09.md`.

- `PULSAR_VIDEO_KEYINT_SEC` : stub `:6313–6331`, entier 0–20, défaut 2, lu une
  fois au boot (boot-fixed), `i_keyint_max = keyint_sec × fps` → 600 frames
  à 60 ips pour 10 s.
- **Scenecut : 0 occurrence** dans le stub et dans `obs-x264.c` — actif par
  défaut libx264 (seuil 40), implicite, sans knob. Aucun knob
  `buffer_size`/`maxrate` dans Pulsar.
- Piège : repli `applyX264Defaults` (stub `:5052–5058`) code `keyint_sec=2`
  en dur → si la création de l'encodeur GPU échoue, le GOP 10 s est
  silencieusement ignoré. `KEYINT_SEC=0` = GOP 250 frames, pas infini.

Mesures locales (banc `bench_phase2_gop.py`, variantes M/N/O) :

| Variante | Débit | PSNR / texte | PSNR après Take | Keyframes |
|---|---|---|---|---|
| A stock | 1 273 kbps | 61,08 / 56,12 | 60,0 / 63,6 / 64,4 | 0, 60, 120, 180, 240 |
| B forcé | 1 192 kbps | 61,26 / 56,27 | 58,2 / 61,5 / 62,7 | 0, 75, 150, 225 |
| **M GOP 10 s + sc40** | **1 157,3 (−9,1 % vs A)** | **61,29 / 56,46** | **62,4 / 63,3 / 63,3** | **[0] seulement** |
| N M + VBV 4000k | 1 163,1 | 61,23 / 56,38 | 62,4 / 63,2 / 63,2 | [0] |
| O GOP 10 s + sc0 | 1 157,3 | 61,29 / 56,46 | identique à M | [0] |

- **M == O octet pour octet** : le scenecut ne contribue rien sur ce contenu.
- Diagnostics : le scenecut marche pour les coupes massives (`cut720.mkv` →
  keyframes 0, 60, 120), mais les Takes ne changent que 1,85 % / 16,32 % /
  1,82 % des pixels — structurellement sous le critère x264. Seuil 10 et sans
  `zerolatency` : toujours keyframes [0]. **Aucun seuil ne fera aligner les
  IDR sur des Takes Vision-like ; l'alignement garanti reste le chantier IDR.**
- Point positif : M bat B après les Takes (+4,2 / +1,7 / +0,6 dB) — l'IDR
  forcée affamée coûtait plus qu'elle ne rapportait ; pas de creux post-Take
  à corriger sur ce contenu. N abandonné (réserve VBV inutile sans IDR).
- Doc d'activation : `GOP10-ACTIVATION.md` (`PULSAR_VIDEO_KEYINT_SEC=10`,
  risques dont GOP 10 s hors recommandation Twitch 2 s, rollback = retirer
  l'env + respawn).

## 2. Chantier 2 — ROI en branche

Rapport : `docs/encoder-bench/phase2/PHASE2-ROI-DESIGN-2026-12-09.md`.
Patch : `docs/encoder-bench/phase2/pulsar-scene-hints.patch` (779 lignes,
3 fichiers : header neuf + stub + multi-stream).

- **`pulsar:SetSceneHints` vit dans `pulsar-multi-stream`**
  (`plugin-main.cpp:3240`, request `:3426`, compteur 19 → 20) — le stub ne
  possède aucun vendor `pulsar`. Le handler valide (fail-open) puis transmet
  le hint canonique en JSON via le proc global `pulsar_scene_hints_set`
  (mécanisme établi, ADR-005).
- **ROI appliquée dans le stub** (`obs_encoder_add_roi` / `clear_roi`) via
  `PulsarRuntimeTelemetry`, hook `refreshEncoderRoiOnTake` dans
  `OnDualLaneCutCommitted` (`:6312`, après `commit()`). `clear_roi()`
  inconditionnel à chaque Take.
- Règles : max 16 régions, `|priorité| ≤ 0,3` (rejet entier si dépassé au
  contrat ; clamp à ±0,3 côté stub dans `(0,3 ; 0,5]`, rejet au-delà de 0,5),
  côtés ≥ 16 px, `frame_id` monotone, TTL 500 ms, hint absent/malformé/
  périmé → encodeur inchangé. `cut` informatif seulement ; `complexity`
  stockée, inutilisée (M4/M5).
- Carte par défaut : qoffset texte −0,1 / fond +0,1 = priorités libobs texte
  **+0,1** / fond **−0,1** (signe opposé, piège documenté), bande du banc
  Phase 1, opt-in `PULSAR_SCENE_HINTS_DEFAULT_MAP=1` (défaut off).
- Télémétrie : réponse vendor synchrone, proc snapshot, logs
  `[pulsar-scene-hints]`.

Corrections aux documents précédents (vérifiées) :

1. **Le DRAFT Phase 1 ne compile pas** : il appelle `videoEncoder_` dans
   `OnDualLaneCutCommitted`, or ce membre (`:2770`) appartient à
   `PulsarRuntimeTelemetry`, pas à `PulsarFrontendAPI`. Corrigé ici.
2. Le vendor ne peut pas vivre dans le stub ; la consigne « `add_roi` dans
   le stub » reste respectée.
3. **`videoEncoder_` est null sans traçage** : `initialize()` retourne tôt
   si `PULSAR_TRACE_*` est absent, avant l'assignation `:812`. Le patch
   retient l'encodeur dans le chemin early-return (`:805`), sinon la ROI
   serait silencieusement inopérante.

Tests : `patch --dry-run` + application réelle sur copies vierges → fichiers
octet-identiques ; vérificateur statique `check_roi_phase2.py` **11/11** sur
le code patché, **2/11** sur le pristine (contrôle négatif) ; harnais g++
**ALL CHECKS PASSED**. Non fait, exige Windows : compilation MSVC + OBS +
Qt, round-trip vendor live, preuve ROI sur vraie scène, comportement QSV
(refus gracieux attendu).

Décisions ouvertes pour Mathias : émetteur des hints (Solar vs Prism) ;
carte par défaut off — l'activer pour le 15 janvier ? ; `cut` informatif ;
cap ROI QSV (ajouter au fork ou renoncer) ; logs de rejet ; événement
`pulsar:SceneHintsApplied` non implémenté.

## 3. Chantier 3 — IDR au Take, trois voies

Rapport : `docs/encoder-bench/phase2/idr/CHANTIER3-IDR-TAKE-2026-12-09.md`.
Vérification des ancres : `check_idr_voies.py`, **18/18 PASS**.

Faits nouveaux :

- **Amont OBS non plus :** `obs-encoder.h` amont 32.2.2 lu intégralement —
  aucun callback `request_keyframe`. Le patch 62 n'est **pas un backport**,
  c'est une API nouvelle propre à Pulsar (un callback du même nom a existé
  en 2014 puis été retiré).
- **Voie 3, timing exact :** `obs_encoder_update()` actif → déféré
  (`reconfigure_requested`, `obs-encoder.c:561`), consommé au début du
  prochain `do_encode()` (`:1406-1409`) → reconfigure + `forceIDR` sur la
  **prochaine frame : 0–1 frame après le Take**, sans patch libobs.
- **Voie 2, verrou libobs :** `obs_output_set_video_encoder2` refuse si la
  sortie est active (`obs-output.c:1024-1030`) — swap à chaud impossible,
  il faut arrêter les 3 sorties.

| | Voie 0 (défaut) | Voie 1 patch 62 | Voie 2 recréation | Voie 3 détour NVENC |
|---|---|---|---|---|
| Latence / Take | 0 ms, IDR décalée | **0–1 frame** | **Secondes de blackout** | **0–1 frame** + reconfigure |
| Couverture | Tous | x264 + NVENC (QSV/AMF non, v1) | Tous | NVENC seul, pas CQP |
| Risque / maintenance | Nul | Moyen (fork, rebase ~30 min sans conflit) | Élevé en live | Moyen (hack sur `resetEncoder`) |
| Coupure visible | Non | Non | Oui (RTMP reconnect, split record, replay vidé) | Non (à mesurer) |

Recommandation : **voie 1 comme solution de fond** (seule voie propre) ;
**voie 3 comme tactique immédiate** — zéro patch libobs, mesurable dès le
test PC de ce soir, tient le 15 janvier si 0 frame perdue et IDR non
affamée, sinon abandon → voie 0 ; **voie 2 rejetée pour le live**
(récréation réservée au démarrage / entre deux lives) ; **voie 0 reste le
filet**.

Décisions attendues de Mathias : (1) patch 62 go / no-go, (2) voie 3
autorisée comme tactique avant le 15 janvier, (3) confirmation du rejet
de la voie 2 pour le live. Caveats : lignes vérifiées sur la branche par
défaut, contenu au pin `bd73b922` non vérifié — re-vérification requise
avant application ; latences = estimations issues du code, pas des mesures.

## 4. Chantier 4 — Check-list PC Windows finale

Check-list : `docs/encoder-bench/phase1/PC-WINDOWS-CHECKLIST.md` (mise à jour).
Script : `docs/encoder-bench/phase2/pc/measure_quality.ps1`.

- ~1 h 15–1 h 30, test Vision d'abord, bench ensuite. 11 encodes + 2
  optionnels, **tous à 2500k CBR pour être comparables** (la v1 faussait la
  comparaison avec NVENC à 6000k) : A stock, **B Take-aware CBR (ajoutée,
  manquait en v1)**, H VBV 4000k, I VBV 5000k (optionnel), J medium, L ROI
  texte, K ROI combinée, **NVENC H.264 p5 ll (défaut réel Pulsar)**, p7 ll,
  p7 hq, HEVC p7 ll, p7 ll 6000k (diagnostic optionnel).
- VMAF : install build full via winget, modèles `vmaf_v0.6.1`, fallback
  déclaré si absent. Latence Take p95 : 1080p60, RTMP loopback, décodage
  logiciel, 100 chauffe + 100 mesurés, réf. 73–78 ms, gain < 10 ms = bruit.
- Zéro-copie D3D11 : mesure seulement (télémétrie patch 0016, CPU par delta,
  nvidia-smi, gate futur −10 ms p95, aucune décision ce soir).
- ROI : ffmpeg L/K prêt ce soir, Pulsar **en attente chantier 2**.

Corrections à la v1 : nom de sonde #253 corrigé
(`docs/issue-253-nvenc-chain-study.md`) ; **`PULSAR_NVENC_LOW_LATENCY=1`
ne donne pas tune `ll`** — relu le stub (main, sha a80a4c5b, ~6335–6352) :
`=1` force tune **`ull`**, `=0` = profil qualité, non défini = activé
(ull) ; **preset NVENC par défaut = p5, pas p7** (stub ~4974–4984).
Limites : `measure_quality.ps1` non exécuté sous Windows ici (pas de
PowerShell dans la VM — lancer une fois sur la variante A avant le batch) ;
chemin de `pulsar.exe` à compléter sur place ; si le temps manque, priorité
spawns 6a/6b/6c. **Aucune commande NVENC AV1 dans la check-list.**

## 5. Ce qui attend le PC Windows ce soir / une décision de Mathias

PC (Desktop-6DJBJGG, RTX 3070, Vision branche `e35be22`) :
spawn x264 `KEYINT_SEC=10` (vérifier `keyint: 600` dans le log) ; positions
keyframes vs Takes sur vraie scène ; débit, PSNR/VMAF, temps de jointure ;
Take à coupe massive ; même spawn NVENC H.264 ; ingest Twitch sous GOP 10 s
≥ 10 min. Compilation MSVC + preuve ROI live. Mesure voie 3 (détour NVENC)
si autorisée.

Décisions Mathias : patch libobs n° 62 (go / no-go), voie 3 comme tactique,
rejet voie 2 pour le live, émetteur des hints (Solar vs Prism), carte par
défaut ROI pour le 15 janvier, cap ROI QSV.

## 6. Fichiers poussés (branche, tête `ce30f22cb5b2210094b3698298b1cbedd3aca9e4`, 22 fichiers, 22 commits groupés par unité logique, aucun 403)

- `docs/encoder-bench/phase2/gop/` : `bench_phase2_gop.py`,
  `results_phase2_gop.json`, `GOP10-ACTIVATION.md`,
  `PHASE2-GOP-SCENECUT-2026-12-09.md`
- `plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h` (nouveau)
- `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` (patché,
  base `a80a4c5b`, sha256 `a4bdc74a…`)
- `plugins/pulsar-multi-stream/src/plugin-main.cpp` (patché, base
  `e46c94d0`, sha256 `1fcd5384…`)
- `docs/encoder-bench/phase2/` : `pulsar-scene-hints.patch`,
  `PHASE2-ROI-DESIGN-2026-12-09.md`, `check_roi_phase2.py`,
  `scene-hints-harness.cpp`, `apply-scene-hints.py`,
  `PC-WINDOWS-CHECKLIST-ROI.md`
- `docs/encoder-bench/phase2/idr/` : `take-idr-voie1-patch62-REFINED.patch`,
  `take-idr-voie2-recreation-NOTE.md`,
  `take-idr-voie3-nvenc-reconfigure-DRAFT.patch`, `check_idr_voies.py`,
  `CHANTIER3-IDR-TAKE-2026-12-09.md`
- `docs/encoder-bench/phase1/PC-WINDOWS-CHECKLIST.md` (mise à jour)
- `docs/encoder-bench/phase2/pc/measure_quality.ps1`,
  `docs/encoder-bench/phase2/pc/CHANTIER4-PC-WINDOWS-2026-12-09.md`
- `docs/encoder-bench/phase2/PHASE2-AVANCEMENT-2026-12-09.md` (ce rapport)

Non poussés : `work/` (staging ROI), encodes et logs PSNR du banc,
`bench/out/`, fichiers Phase 1 déjà poussés.
