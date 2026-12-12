# Check-list PC Windows — validation ROI, variante émetteur Prism

# PC : Desktop-6DJBJGG, RTX 3070, Windows.
# Branches : Pulsar `Anaïs-Recherche-pulsar-roi-prism` (vendor + ROI),
# Prism `Anaïs-Recherche-pulsar-roi-prism` (émetteur + câblage AntennaArm).
# Complète la check-list ROI phase 2 (PC-WINDOWS-CHECKLIST-ROI.md) —
# ne la remplace pas : les cas de rejet vendor y sont déjà couverts.
# Durée estimée : ~45 min (dont 15 min de round-trip Prism).
# Règle : chiffres bruts, pas de résumé seul ; copier-coller les réponses
# vendor, les lignes de log et les entrées de journal exactes.

## 0. Préalables (build + spawn)
# - Build Windows MSVC du stub patché + multi-stream : compiler sans
#   erreur ni warning nouveau. Vérifier que le header
#   `pulsar-scene-hints.h` est bien pris en compte (aucun changement
#   CMake requis : le CMake du stub ne liste que les .cpp, `include/`
#   est sur le chemin d'inclusion).
# - Build Prism (Electron) avec l'émetteur ; `npm run typecheck` et
#   `vitest run src/main/runtime/pulsar/_test/pulsar-scene-hints.test.ts`
#   verts dans le repo.
# - Spawn Pulsar avec une vraie scène (jeu + caméra + overlay texte +
#   2 Takes minimum), pas le compteur seul.
# - Noter l'encodeur actif (GetCapabilities : encoders[],
#   active_encoder) et PULSAR_VIDEO_* du spawn. Refaire les étapes 1-4
#   pour x264 ET NVENC H.264 (PULSAR_VIDEO_ENCODER=nvenc, PRESET=p7,
#   KEYINT_SEC=10).
# - Référence latence Take p95 : 73-78 ms (sonde #253, logiciel).

## 1. Gate off = zéro appel (comportement main)
# - Sans PRISM_SCENE_HINTS_EMIT=1 : faire 2 Takes.
# - Attendu : aucun appel `SetSceneHints` (vérifier dans les logs
#   obs-websocket / journal Prism : aucune entrée « Hints de scène »),
#   latence Take p95 inchangée (réf. 73-78 ms), débit/PSNR = référence
#   sans ROI. Copier-coller le p95 mesuré.

## 2. Round-trip Prism (gate on)
# - Relancer Prism avec PRISM_SCENE_HINTS_EMIT=1. Faire 1 Take.
# - Attendu côté Prism (journal `prism.antenna`) : entrée « Hints de
#   scène émis », accepted=true, appliedRegions=1, reason=ok,
#   encoderFamily=x264|nvenc, frameId = frame du TakeCommitted.
#   Copier-coller l'entrée exacte.
# - Attendu côté Pulsar : log `[pulsar-scene-hints] applied=1/1
#   frame_id=<même frame> encoder=<famille>`. Copier-coller la ligne.
# - Vérifier le proc snapshot `pulsar_scene_hints_snapshot_frame` :
#   valid=true, applied_regions=1, last_decision="roi applied".
# - Vérifier qu'un seul `GetVideoSettings` a eu lieu pour le runtime
#   (viewport en cache : le 2e Take n'en refait pas).

## 3. Preuve ROI fond seul (Prism v1)
# - A/B sur la même scène, 2500k CBR, 60 s chacune, 2 Takes minimum :
#   A) gate off, B) gate on (fond plein cadre, priorité libobs -0,1).
# - Mesurer : débit moyen, PSNR global, PSNR bande texte, VMAF si
#   dispo. Attendu (extrapolation du banc §5.4 N7, à confirmer) :
#   débit en baisse, PSNR texte en légère baisse (-2,6 dB en CRF sur
#   le corpus compteur) — sur vraie scène, noter si la baisse texte
#   est visible ou négligeable.
# - Refaire pour x264 ET NVENC H.264. Si NVENC ignore la ROI
#   (qpDeltaMap non appliqué), le noter explicitement : B == A.

## 4. clear_roi au Take + latence
# - Faire 2 Takes rapprochés (< 500 ms) puis 2 Takes espacés (> 2 s).
# - Attendu : après chaque Take, la ROI de la scène précédente est
#   effacée puis re-posée (log `applied=1/1` à chaque Take, pas de
#   carte survivante) ; latence Take p95 sans régression vs §0
#   (gain < 10 ms = bruit).
# - Vérifier qu'un Take sans hint frais (gate off entre deux Takes)
#   laisse l'encodeur inchangé (pas de crash, pas de log d'erreur).

## 5. Respawn Pulsar (cache viewport)
# - Tuer puis respawner Pulsar (nouveau runtimeInstanceId), 1 Take.
# - Attendu : un nouveau `GetVideoSettings` est émis (cache invalidé
#   par le changement de runtime), puis `SetSceneHints` accepté.
#   Copier-coller les deux appels.
