# Pulsar objectif 2 — Phase 6, synthèse

**Date :** 2026-12-09
**Objectif :** Innovation encodeur Pulsar : GOP piloté par le Take et AV1 — goal_f3e446cf5368.
**Statut :** livrée. Corrections Phase 5 intégrées, pack PC corrigé, GO-LIVE mis à jour, branches re-vérifiées, synthèse finale écrite.
**Contraintes respectées :** jamais main, jamais merge/release, zéro run CI Lumencast, tests locaux uniquement, Blue / Grid non touchés, NVENC AV1 long terme non touché.
**Note Pulsar : 14,5/20 inchangée** — recherche + bench + code en branche, pas de code livré.

## 0. Résumé

| # | Chantier | Livrable | Verdict |
|---|---|---|---|
| 1 | Pack PC corrigé | `phase6/pack-pc-corrige.md` ; validation `9d020359` puis `80284309` ; gop-av1 `fb0eebf4` | `model=path=`, VBV retiré, matrice corpus v2, scripts parsés OK ×4 |
| 2 | GO-LIVE mis à jour | `GO-LIVE-15-JANVIER.md` 313 → 379 lignes ; `phase6/go-live-v2.md` | 10 décisions tranchées, 2 restent à Mathias |
| 3 | Re-vérification branches | `phase6/reverification-branches.md` (422 lignes) | 14/14 têtes conformes, 60/65 sha256 MATCH, 6 écarts (E1–E6) |
| 4 | Synthèse finale | `SYNTHESE-OBJECTIF-2.md` (679 lignes) | Document autonome, 20 divergences D1–D20 signalées |

Main Pulsar `66bff3f3`, Solar `c71eab93`, Prism `e00c8533` inchangées (vérifiées).

## 1. Corrections Phase 5 intégrées

- **Scenecut aligne les IDR aux Takes sur coupes franches** : corpus 30 s v2, M = B, keyframes 0, 300, 600, métriques identiques à 2 décimales. La conclusion Phase 2 « aucun seuil n'alignera les IDR » était un artefact du corpus quasi statique. GOP 10 s + scenecut 40 suffit sur un live réel ; l'IDR forcée ne reste utile que comme garantie.
- **ROI = gagnant net sur corpus réel** : K (ROI combinée) texte +8,84 dB vs B à débit −0,1 %, VMAF 97,43 (meilleure) ; L (texte seul) +4,31 dB à débit +0,03 %.
- **Réserve VBV 4000k abandonnée** : aucun effet sur corpus réel (−0,04 dB après Take). Retirée du pack PC, des check-lists et du GO-LIVE comme voie ; conservée comme mesure historique.
- **Bug VMAF corrigé** : `measure_quality.ps1` utilisait `model_path=`, rejeté par ffmpeg 7.0.2. Option valide : `model=path=…`. Corrigé partout dans le code (grep final : 0 occurrence dans `.ps1`/`.py`).

## 2. Pack PC corrigé (chantier 1)

- Branches : validation `d4c762c8` → `9d020359` (pack, 4 fichiers) → `80284309` (rapport) ; gop-av1 `d16b974f` → `fb0eebf4` (2 fichiers). Zéro 403, zéro run CI, blobs relus octet-identiques.
- Modifiés : `measure_quality.ps1` (`model=path=`, Takes 300/600, crop 750:125:60:255, durée 30 s), `run-pc-validation.ps1` (source corpus v2 + sha256 vérifié, matrice A/B/**M**/K/L + NVENC, H/I/J supprimés, têtes Solar `6cc11ca0` / Prism `5b5d9e40`, patch 0065 v2), `README-PC-PACK.md`, `RESULTS-TEMPLATE.md`, `phase5/corpus-vmaf.md`.
- Vérifications : parseur PowerShell 7.4.6 OK ×4 sur les scripts ; relecture ligne par ligne de `run-pc-validation.ps1` (552 lignes) et `measure_quality.ps1` (128 lignes) ; chiffres recalculés depuis `results_phase5.json` + `results_vmaf.json` ; sha256 corpus `c6d51001…af7df` vérifié.
- Points signalés : corpus v2 (402 Mo) non livré — à transférer ou régénérer avant la phase 2 du pack, sinon `Prereqs` bloque proprement ; dispatcher IDR unifié (`c2a26c17`) non intégré au pack — les phases Builds/IdrReconfigure/IdrPatch62 ciblent encore les anciennes branches ; `source_lossless.mkv` retirée du pack (trash récupérable, expire 2027-01-08, régénérable).
- **Divergence à lever (voir §5, E1)** : la re-vérification (chantier 3) affirme que la branche validation contient encore le pack Phase 4. Le chantier 1 affirme le push corrigé à `80284309`. Les deux ne peuvent pas être vrais au même instant — vérifier la tête `80284309` avant de lancer le pack sur le PC.

## 3. GO-LIVE mis à jour (chantier 2)

- `GO-LIVE-15-JANVIER.md` 313 → 379 lignes ; décisions dans `phase6/go-live-v2.md`.
- Décisions tranchées en autonomie (10 + 2 confirmations) : patch 62 GO fond **après** le live si voie 3 tient ; voie 3 mesure autorisée, activation seulement si 10/10 critères, rôle redéfini **garantie** ; émetteur **Solar principale, Prism filet**, un seul actif ; carte ROI par défaut **off**, test séparé requis ; rects = géométrie du document LSML, projection = borne, fail-open strict ; classification texte / lanes Program seulement v1 ; GOP 10 vs GOP 2 si ingest échoue : **rester GOP 2 s** (gain débit réel −0,84 % seulement) ; VBV abandonnée ; numérotation IDR = 62e / fichier 0065 (v2), QSV = 63e / fichier 0066 ; cap QSV v1 pas un prérequis live ; GOP 10 voie 0 recommandée ; voie 2 rejet confirmé.
- **Restent à Mathias (2 seulement)** : #5 identifiants obs-websocket pour Solar (valeur secrète, sans elle pas de round-trip ni d'activation ROI Solar) ; #12 3e domaine de preuve / langue des docs (hors périmètre Pulsar, Blue).

## 4. Re-vérification des branches (chantier 3)

- **14/14 têtes conformes** (11 branches + 3 mains), zéro push, zéro run CI. 73 fichiers re-téléchargés, 65 comparaisons sha256 : 60 MATCH, 5 DIFF.
- Vérificateurs rejoués (reproduits) : `check_patch62` 30/30 patché, 32/32 pristine, 26/28 sur unifié ; `check_reconfigure` 16/16, 4/16 main, 16/16 validation, 14/16 unifié ; `check_gop10_fix` 12/12 validation, 6/12 main ; `check_roi_phase2` 11/11 ; `check_roi_libobs` 11/11 main ; `check_roi_qsv` 8/8 pristine/patché, 6/8 négatif ; `check_idr_voies` 18/18 ; `test_keyint_parse` 8/8 ; harnais g++ 11/11, 6/6, ALL PASSED ; Prism node 18/18, tsc 0 erreur ; Solar vitest ciblés 126/126, **suite complète 611/611** (mieux que 610/611 Phase 5, flake non reproduit), tsc rc=0, eslint rc=0.
- **Écarts trouvés (E1–E6)** :
  1. E1 — Pack PC poussé obsolète selon la re-vérification (voir §2, divergence à lever).
  2. E2 — Rapports finaux jamais poussés : rapport Phase 4 de branche = brouillon ; rapport unifié de branche sans §7 livraison.
  3. E3 — `check_roi_libobs` sur l'intégré = 9/11, pas 8/11 (le 8/11 Phase 4 est arithmétiquement incohérent).
  4. E4 — Helper reconfigure dans unified pas octet-identique (2 tirets cadratins → tirets dans les logs, effet nul).
  5. E6 — Instruction Phase 4 « insérer après :6408 » incorrecte : le hook patch62 appliqué sur validation/unifié crée **deux sites IDR par Take**, le second contournant le garde-fou atomique. Conflit sémantique, pas textuel.
  6. Conflit textuel réel restant : patch GOP10 hunk #2 en échec sur le stub unifié (fusion GOP10 × dispatcher à faire à la main).
- Cohérence : ROI octet-identique dans gop-av1 / roi-solar / roi-prism / validation (306 lignes) ; helper reconfigure verbatim dans reconfigure/validation ; validation = seule intégration GOP10+reconfigure+ROI ; unified = seule intégration patch62+reconfigure (sans GOP10 ni ROI) ; patch62/gop10/qsv = docs seulement (stub = main, blob `a80a4c5b`). **Branche finale manquante : unified + GOP10 + ROI** — base recommandée : unified. ROI Solar vs Prism : un seul émetteur actif (interlock vérifié).
- **Bloqué — à signaler** : `check_idr_unified.py` + harnais unifié **non exécutés** par la re-vérification (contrôle de risque d'exécution sur des listings contenant des dépôts git de test avec `.git/hooks/`). Fichiers octet-identiques aux locaux ; dispatcher, garde-fou atomique, modes vérifiés par lecture ; replays croisés reproduits. **Confirmation explicite de Mathias requise pour les rejouer**, ou accepter la vérification par lecture. Prettier Prism non rejoué (config repo absente).
- Recommandation du chantier : un seul push groupé par le coordinateur une fois tous les chantiers Phase 6 terminés, plus corrections de doc E3/E6 et mise à jour de la règle P2-10 pour le cas unifié. (Non fait ici : le push groupé risquait un 409 avec les chantiers parallèles actifs.)

## 5. Synthèse finale (chantier 4)

- `SYNTHESE-OBJECTIF-2.md` (679 lignes), document autonome en français.
- Chiffres consolidés en deux colonnes (corpus compteur phases 0–2, borne supérieure, vs corpus réel 30 s Phase 5 v2) pour chaque levier : GOP Take-aware (−6,3 % → −0,84 %), scenecut M (−9,1 %, keyframes [0] → M = B, 0/300/600), VBV (+2–3 dB → aucun effet), medium (−16 % → −1,3 %, 13,8 ips), ROI texte seule (+3,87 dB → +4,31 dB, débit +0,03 %), ROI combinée (+4,77 dB / +15,7 % bits → **+8,84 dB / −0,1 %**, VMAF 97,43), AV1 logiciel (−61/−66 %, borne 1 s, non re-tourné sur 30 s), AQ-mode 3, x265, CRF 23.
- 12 corrections majeures (§4) et **20 divergences signalées** (D1–D20), dont GO-LIVE périmé sur 5 points Phase 5 (corrigé chantier 2), l'écart +13/−9 vs +22/−11 du correctif GOP 10, le contrôle négatif QSV 5/8 vs 6/8 (expliqué).
- **Liste OUVERTE faisable sans PC (§8, 8 items, non faits ici vu la contrainte « document seulement »)** : mise à jour de GO-LIVE (faite chantier 2) et GOAL.md (arrêté Phase 4), fusion GOP 10 × dispatcher, AV1 logiciel re-tourné sur 30 s, exposition d'`aq-mode 3`, correction `model_path=` (faite chantier 1), corpus v3 à fond réel, choix du mode IDR par défaut. La liste PC est fermée ; celle-ci ne prétend pas l'être. **→ matière pour une Phase 7.**

## 6. Ce qui attend encore le PC ce soir (liste fermée)

Desktop-6DJBJGG, RTX 3070, test Vision `e35be22` avant le pack PC (pack corrigé, corpus v2 à transférer/régénérer d'abord) :
- Builds MSVC des stubs patchés (risque n° 1 : `NV_ENC_PIC_FLAG_FORCEIDR` dans le SDK NVENC vendu) ; appliquer d'abord les patchs des 3 branches à stub octet-identique à main (patch 62, GOP 10, QSV).
- 100 Takes par voie IDR (keyframes ±1, p95 ≤ 78 ms, 0 frame perdue), dans les 3 modes du dispatcher unifié (fork rebuildé avec la **v2** du patch 0065).
- Round-trips ROI Solar puis Prism (un seul émetteur actif), preuve ROI vraie scène, VMAF (ffmpeg full + modèles, option `model=path=`).
- Ingest Twitch ≥ 10 min pour GOP 10 s, zéro-copie en mesure seulement, QSV non applicable (pas d'iGPU sur le PC).
- Décision #5 Mathias : identifiants obs-websocket pour Solar.

**L'objectif n'est pas terminé** : tout ce qui était faisable sans GPU Windows est fait pour la Phase 6 ; les preuves PC sont en attente, et une Phase 7 reste possible sur les 8 items ouverts (§5).
