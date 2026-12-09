# Check-list PC Windows — validation ROI phase 2 (`pulsar:SetSceneHints`)
# PC : Desktop-6DJBJGG, RTX 3070, Windows. Branche :
# Anaïs-Recherche-pulsar-encoder-gop-av1 (patch phase 2 appliqué + poussé,
# voir PHASE2-ROI-DESIGN-2026-12-09.md §10). Complète la check-list phase 1
# (PC-WINDOWS-CHECKLIST.md) — ne la remplace pas.
# Durée estimée : ~1 h (dont 20 min de round-trip vendor + rejets).
# Règle : chiffres bruts, pas de résumé seul ; copier-coller les réponses
# vendor et les lignes de log exactes.

## 0. Préalables (build + spawn)
# - Build Windows MSVC du stub patché + multi-stream : compiler sans
#   erreur ni warning nouveau. Noter la version du build.
# - Vérifier que le header est bien pris en compte (si la liste des
#   headers est explicite dans le CMake du plugin, l'ajouter :
#   plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h).
# - Spawn Pulsar avec une vraie scène (jeu + caméra + overlay texte +
#   2 Takes minimum), pas le compteur seul : la ROI doit être prouvée
#   hors du corpus quasi-statique.
# - Noter l'encodeur actif (GetCapabilities : encoders[], active_encoder)
#   et PULSAR_VIDEO_* du spawn. Refaire les étapes 1-4 pour x264 ET
#   NVENC H.264 (PULSAR_VIDEO_ENCODER=nvenc, PRESET=p7, KEYINT_SEC=10).
# - Référence latence Take p95 : 73-78 ms (sonde #253, logiciel).

## 1. Round-trip vendor (websocket, obs-websocket v5)
# CallVendorRequest("pulsar", "SetSceneHints", {...}) — cas nominal :
# {"frame_id": <frame courante>, "regions": [
#   {"top":470,"bottom":650,"left":60,"right":1220,"class":"text","priority":0.1},
#   {"top":0,"bottom":720,"left":0,"right":1280,"class":"background","priority":-0.1}],
#  "cut": false, "complexity": 0.12}
# Attendu : {"accepted": true, "applied_regions": 2, "reason": "ok",
#   "encoder_family": "x264"|"nvenc"}.
# Log attendu côté Pulsar : [pulsar-scene-hints] applied=2/2 frame_id=...
# Copier-coller la réponse exacte et la ligne de log.
# Vérifier le proc snapshot (outil proc / appel interne) :
# pulsar_scene_hints_snapshot_frame -> valid=true, applied_regions=2,
# rejected=0, expired=0, last_decision="roi applied".

## 2. Rejets fail-open (un par un, noter chaque réponse)
# Chaque cas doit répondre accepted=false, applied_regions=0, et laisser
# l'encodeur STRICTEMENT inchangé (pas de crash, pas de log d'erreur
# bloquant, le live continue ; lastDecision="roi rejected: ..." côté stub).
# 2a. regions vide [] — raison attendue : regions (array, 1..16) required
# 2b. 17 régions — regions must contain 1..16 entries
# 2c. priorité 0.9 (texte) — region priority |p| > 0.3 (contract)
# 2d. priorité 0.4 (texte) — REJETÉ côté vendor (contrat 0,3) ; noter que
#     le stub seul le clamperait à 0,3 (filet à 0,5) — ne pas tester le
#     clamp par le vendor, il est couvert par le harnais local.
# 2e. classe "face" — region class not in {text, background}
# 2f. région 10 px de haut (top 470, bottom 480) — region coords invalid
# 2g. région inversée (top 650, bottom 470) — region coords invalid
# 2h. frame_id inférieur au dernier accepté — raison stub : frame_id
#     regressed (not monotone) ; vérifier que le compteur rejected
#     s'incrémente (snapshot : rejected+1).
# 2i. complexity 1.5 — complexity must be in [0,1]
# 2j. hint malformé JSON (chaîne non JSON via proc direct, si testable)
#     ou champ frame_id absent — frame_id (int) required.
# 2k. hint sans regions — regions (array, 1..16) required.
# Après chaque rejet : renvoyer le hint nominal (§1) et vérifier qu'il
# est de nouveau accepté (le rejet n'a rien cassé).

## 3. TTL 500 ms et monotonie en conditions réelles
# 3a. Envoyer un hint nominal, attendre 600 ms sans rien envoyer, puis
#     faire un Take : vérifier que la carte est effacée (snapshot :
#     expired=1, last_decision="hint expired (TTL 500 ms)") et que le
#     Take n'applique rien (applied_regions=0).
# 3b. Envoyer un hint avec frame_id supérieur à la frame courante
#     (futur), puis faire un Take : vérifier last_decision="hint frame_id
#     after Take frame (ignored for this Take)".
# 3c. Envoyer un hint nominal juste avant un Take (moins de 500 ms) :
#     vérifier qu'il est ré-appliqué au Take (applied_regions=2).

## 4. Preuve ROI sur vraie scène (métriques, A/B)
# Pour x264 ET NVENC H.264, même scène, mêmes Takes, 30 s minimum :
# 4a. Sans hint (référence) : débit, PSNR global, PSNR bande texte
#     (crop 1160:180:60:470), VMAF si dispo, vitesse d'encodage (ips).
# 4b. Avec hint nominal (§1, renvoyé à chaque Take + à chaque changement
#     de texte) : mêmes métriques. Attendu (borne du banc phase 1) :
#     PSNR texte +3 à +5 dB, bitrate +10 à +16 % (redistribution, pas
#     économie) ; la carte combinée ne doit PAS dégrader le global de
#     plus de 3 dB. Noter les chiffres bruts des deux runs.
# 4c. Qualité visuelle : capture d'écran du texte après Take — lisible,
#     pas d'artefact de bloc sur le fond pénalisé (-0,1).
# 4d. Latence Take p95 (sonde #253, 100 Takes mesurés) : comparer avec
#     la référence 73-78 ms. Un écart < 10 ms n'est pas une régression.
# 4e. Vitesse : vérifier que l'encodeur tient le 60 ips (ou le fps de
#     la scène) avec la ROI active — pas de frame skippée attribuable
#     à la ROI.

## 5. clear_roi à chaque Take (non-régression carte)
# 5a. Hint nominal appliqué, puis Take vers une scène SANS texte à cet
#     endroit (ou sans hint) : vérifier que l'ancienne carte ne survit
#     pas — PSNR du fond après Take identique au sans-hint (±0,2 dB),
#     snapshot applied_regions=0 (ou carte par défaut si opt-in, §6).
# 5b. Deux Takes rapprochés (< 500 ms) avec hints différents : vérifier
#     que c'est le dernier hint frais qui est appliqué, pas le premier.

## 6. Carte par défaut (opt-in, à tester séparément)
# 6a. Sans hint, PULSAR_SCENE_HINTS_DEFAULT_MAP=0 (défaut) : après Take,
#     applied_regions=0, comportement identique au sans-ROI.
# 6b. Sans hint, PULSAR_SCENE_HINTS_DEFAULT_MAP=1 : après Take,
#     applied_regions=2 (bande 1160x180 + fond), PSNR texte mesuré.
#     Noter si la bande par défaut correspond à la scène réelle ou si
#     elle alloue des bits au mauvais endroit (décision §9.2 du rapport).

## 7. QSV (si disponible sur la machine de test)
# 7a. Spawn PULSAR_VIDEO_ENCODER=qsv, hint nominal : attendu
#     accepted=true côté vendor (la validation ne connaît pas l'encodeur)
#     mais applied_regions=0 côté stub (add_roi refuse, cap absent) et
#     last_decision="roi partially applied (encoder refused some regions)".
#     Vérifier : pas de crash, pas de blocage du Take, live inchangé.
# 7b. Noter la décision à prendre (ajout du cap au fork ou renoncement
#     QSV, §9.4 du rapport).

## 8. À rapporter (fichier résultats, chiffres bruts)
# - §0 : build (version, warnings), spawn (env, active_encoder).
# - §1 : réponse vendor exacte + ligne de log + snapshot.
# - §2 : les 11 réponses de rejet (2a-2k) + renvoi nominal après rejet.
# - §3 : compteurs expired / future / ré-appliqué.
# - §4 : tableau A/B complet par encodeur (débit / PSNR / PSNR texte /
#   VMAF / ips / latence Take p50+p95).
# - §5 : preuve de non-survie de la carte + dernier-hint-gagne.
# - §6 : 6a vs 6b (applied_regions, PSNR texte).
# - §7 : comportement QSV (applied_regions, last_decision).
# - Conclusion : ROI validée / non validée, avec les chiffres qui
#   justifient la bascule ou le refus.
