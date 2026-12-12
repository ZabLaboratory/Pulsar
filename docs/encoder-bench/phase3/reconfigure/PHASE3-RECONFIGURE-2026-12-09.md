# Pulsar objectif 2 — Chantier 2/6 : voie reconfigure NVENC (IDR au Take)

**Date :** 2026-12-09. **Branche :** `Anaïs-Recherche-pulsar-idr-reconfigure`
(ZabLaboratory/Pulsar), depuis main `66bff3f3`, jamais main, jamais
merge/release. **Zéro run CI Lumencast, tests locaux uniquement.**
**Statut : implémenté en branche, non compilé sous Windows, non mesuré.**

Principe (chantier 3, voie 3) : au Take, `obs_encoder_update()` avec des
settings vides. libobs fusionne (rien ne change) puis, l'encodeur étant
actif, défère (`reconfigure_requested`) ; `do_encode()` consomme au
prochain encode et appelle `nvenc_update()`, qui reconfigure avec
`resetEncoder = 1` + `forceIDR = 1`. **IDR sur la prochaine frame encodée :
0 à 1 frame après le Take, sans patch libobs, sans arrêter les sorties.**

## 1. Ce qui a été implémenté (stub seul, +94 / −1 lignes)

Base : `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`, main,
sha `a80a4c5b` (7 938 lignes). Patch :
`take-idr-reconfigure.patch` (7 hunks, application vérifiée, §4).

| Hunk | Site (main) | Contenu |
|---|---|---|
| H1 | `:3856`, après `videoEncoder` | 3 membres `std::atomic<bool>` : `videoEncoderIsNvenc`, `videoEncoderIsCqp`, `takeIdrReconfigureEnabled` |
| H2 | `:3368`, après `OnDualLaneCutCommitted` (décl.) | Déclaration `requestTakeIdrOnTake(takeId, frameId)` |
| H3 | `:5914`, avant `OnDualLaneCutCommitted` (déf.) | Définition : gating NVENC + CBR/VBR + armé, puis `obs_encoder_update(videoEncoder, settings)` avec settings vides |
| H4 | `:6031`, après le bloc vendor `takeCommitted` | Site d'appel : `if (!sceneSwitchTakeId.empty()) self->requestTakeIdrOnTake(...)` |
| H5a | `:6290`, setup | `rateControl` hissé hors du bloc `!encoderFallback` (sinon hors de portée au snapshot) |
| H5b | `:6375`, setup, après le reflet post-fallback | Snapshot : famille réelle, `effectiveRateControl` (fallback x264 ⇒ CBR), lecture de `PULSAR_TAKE_IDR_RECONFIGURE`, log de boot `[pulsar-take-idr]` |
| H6 | `:7155`, teardown, avant le release | Effacement des 3 flags avant `obs_encoder_release(videoEncoder)` |

**Décisions d'implémentation :**

- **Opt-in, défaut off.** `PULSAR_TAKE_IDR_RECONFIGURE=1` arme le détour
  (boot-fixed, comme tous les knobs `PULSAR_*`). Sans la variable, le
  comportement est rigoureusement identique à main : le hook retourne
  immédiatement. Le détour chevauche un comportement NVENC non documenté
  comme API de forçage : il ne doit être armé qu'après les mesures PC (§5).
- **Famille + rate-control résolus au setup, pas devinés au Take.** Les deux
  `TODO` du DRAFT sont fermés : `encoderFamily` reflétée post-fallback
  (`:6375`, donc x264/CBR si le GPU a échoué) et `rateControl` effectif
  sont capturés dans 3 booléens atomiques. Aucune lecture d'env au Take,
  aucun accès à un état mutable du setup depuis le callback.
- **Atomiques, pas de verrou.** Le callback tourne sur le thread graphique,
  setup/teardown sur le thread principal ; les 3 flags sont écrits une fois
  au setup et effacés au teardown (acquire/release). Le pointeur
  `videoEncoder` garde la règle de cycle de vie existante du fichier
  (lié au setup avant le premier Take, libéré au teardown après arrêt des
  sorties et annulation des swaps atomiques — même règle que `programView`
  et `currentScene`, lus sans verrou dans ce même callback). Le hook ne
  prend jamais `dualLaneMutex` : le code existant le relâche avant le bloc
  vendor précisément pour éviter un deadlock avec la dispatch WebSocket.
- **Ne bloque jamais le Take.** `obs_encoder_update()` sur encodeur actif
  ne fait que poser un drapeau ; le reconfigure a lieu sur le thread
  d'encodeur, au prochain `do_encode()`.
- **Fail-open partout.** Encodeur null, détour désarmé, famille non-NVENC,
  CQP → no-op + log INFO, le Take continue, GOP long + scenecut s'applique.
  Le log de boot `[pulsar-take-idr] reconfigure detour ARMED|off
  (family=… rate_control=… encoder=…)` rend l'armement vérifiable sans
  deviner.

## 2. Corrections au DRAFT (chantier 3) — vérifiées sur le vrai stub

1. **[C2 bis] Aucun membre `videoEncoder_` à ajouter.** Le DRAFT (et le
   patch 62) ajoutaient un membre non-possédant `videoEncoder_` à
   `PulsarFrontendAPI` parce que `videoEncoder_` appartient à
   `PulsarRuntimeTelemetry`. Mais `PulsarFrontendAPI` possède **déjà** son
   propre membre `obs_encoder_t *videoEncoder = nullptr;` (`:3856`,
   créé au setup `:6360`, lié aux 3 sorties `:6380-6388`, libéré au
   teardown `:7155-7158`). Le hook utilise ce membre existant. Ajouter
   `videoEncoder_` aurait dupliqué le pointeur (deux sources de vérité,
   dont une à synchroniser). Le vérificateur (§4) échoue si une seconde
   déclaration `videoEncoder_` apparaît.
2. **TODO famille / rate-control fermés** (voir §1, snapshot setup).
3. **Ancrage confirmé : le Take passe toujours par
   `OnDualLaneCutCommitted`.** `sceneSwitchTake()` (`:5511`) pose
   `sceneSwitchPendingTakeId` puis `queueDualLaneCut()` ; la fin de
   transition choisit `OnLaneSwitchCommitted` seulement quand
   `sameLaneTarget >= 0`, et ce chemin appartient à `switchLaneScene`
   (changement de scène sur une lane, pas un Take — `sameLaneCommandId`,
   pas un takeId). Le vendor `takeCommitted` n'est appelé que depuis
   `OnDualLaneCutCommitted`. **Non-couverture délibérée :** un changement
   de scène same-lane ne déclenche pas d'IDR (GOP + scenecut s'applique) —
   à ajouter plus tard si besoin, ce n'est pas un Take.
4. **Rollback : l'IDR se déclenche quand même.** Le site d'appel est après
   le bloc vendor, sans condition sur `rollbackNow` : la coupe a bien eu
   lieu (le swap atomique a commité), le contenu visible change à cette
   frontière, une IDR n'y nuit jamais — elle coûte seulement des bits.

## 3. Mécanique re-vérifiée (fork obs-studio, branche par défaut)

Relu directement le 2026-12-09 (`nvenc.c` sha `ddf04d21`,
`obs-encoder.c` sha `d0bbc46a`) — mêmes lignes que le chantier 3.
**Caveat inchangé :** contenu au pin `bd73b922` (OBS 32.1.2) non vérifié,
re-vérification requise avant de figer la version.

- `plugins/obs-nvenc/nvenc.c:92-118` `nvenc_update()` : si
  `can_change_bitrate`, relit bitrate/max_bitrate, reconstruit
  `NV_ENC_RECONFIGURE_PARAMS` avec `resetEncoder = 1` (`:109`) et
  `forceIDR = 1` (`:110`), puis `nvEncReconfigureEncoder()`. Le
  reconfigure est **inconditionnel à chaque update** quand le cap est
  présent — des settings vides suffisent, aucun changement de bitrate
  n'est nécessaire.
- `nvenc.c:352` : `can_change_bitrate = nv_get_cap(...,
  NV_ENC_CAPS_SUPPORT_DYN_BITRATE_CHANGE)` ; `:366` : `false` en CQP /
  lossless → voie 3 morte en CQP, silencieusement.
- `libobs/obs-encoder.c:541-565` `obs_encoder_update()` : `obs_data_apply`
  fusionne ; encodeur actif ⇒ `reconfigure_requested = true` (`:561`).
- `libobs/obs-encoder.c:1406-1409` `do_encode()` : drapeau consommé au
  début du prochain encode, **avant** `info.encode()` ⇒ 0-1 frame.
- `nvenc_update` retourne `false` si le driver refuse : `do_encode()`
  ignore le retour et encode quand même **sans IDR** (échec silencieux
  [E5] — valider par `ffprobe`, jamais par le code de retour).

## 4. Tests locaux (ce qui a été prouvé ici, sans Windows)

| Test | Résultat |
|---|---|
| Application du patch (`patch --dry-run` puis réelle) sur copie pristine de main | **OK, byte-identique** au fichier patché (`cmp` : 0 différence) |
| `check_reconfigure.py` sur le fichier patché | **16/16 PASS** |
| `check_reconfigure.py` sur main pristine (contrôle négatif) | **4/16 PASS** (les 4 = garde-fous d'absence + membre pré-existant + accolades — exactement l'attendu) |
| Harnais g++ (`take-idr-harness.cpp`, `-Wall -Wextra`, corps **exact** de `requestTakeIdrOnTake` extrait du fichier patché, obs factices) | **ALL CHECKS PASSED, 0 warning** — table de vérité : désarmé ⇒ no-op ; armé+NVENC+CBR ⇒ update ×1 ; armé+NVENC+VBR ⇒ update ×1 ; armé+NVENC+CQP ⇒ no-op ; armé+x264 ⇒ no-op ; armé+NVENC+CBR+encodeur null ⇒ no-op |
| Comptage d'accolades/parenthèses du fichier entier | équilibré (check 14) |
| Diff : +94 / −1 ligne, 7 hunks, une seule suppression (la ligne `rateControl` déplacée) | revu en entier |

## 5. Ce qui NE compile PAS ici et pourquoi — ce qui attend Windows

**Non fait ici, impossible dans cette VM :** compilation MSVC du stub
(pas de MSVC, pas de Windows SDK, pas d'en-têtes OBS/Qt — `obs.h`,
`obs-frontend-internal.hpp`, Qt — absents). Le harnais g++ ne compile que
la fonction extraite, pas le fichier complet ni son intégration
(déclaration dans la classe, site d'appel, snapshot setup). La compilation
complète est donc **à faire sur le PC** (Desktop-6DJBJGG) avant toute
mesure. Risques de compilation résiduels, jugés faibles : `std::atomic`
est déjà inclus (`:64`) et utilisé dans le fichier ; `OBSDataAutoRelease`
est déjà employé au setup ; `obs_encoder_update` est déclaré dans
`obs.h` (inclus `:54`) ; aucune nouvelle dépendance, aucun nouvel include.

**Validation PC (à ajouter à la check-list, spawn
`PULSAR_VIDEO_ENCODER=nvenc PULSAR_TAKE_IDR_RECONFIGURE=1`, NVENC H.264
CBR 2500k, p5, tune ull — le défaut réel Pulsar) :**

1. Build MSVC du stub patché (branche `Anaïs-Recherche-pulsar-idr-reconfigure`).
2. Log de boot : `[pulsar-take-idr] reconfigure detour ARMED (family=nvenc
   rate_control=CBR encoder=jim_nvenc|obs_nvenc_h264_tex|ffmpeg_nvenc)`.
3. 100 Takes (sonde #253) : `ffprobe` keyframes vs `frameId` du Take,
   tolérance ±1 frame (idéal ±0).
4. Frames perdues / Take (compteur encodeur + sortie) — critère : 0.
5. Durée du reconfigure (log autour de l'appel) — estimée < 5 ms, à mesurer.
6. PSNR 10 frames après Take vs variante H (réserve VBV 4000k) — critère :
   ≥ H (IDR non affamée) ; débit instantané à l'IDR (maxrate respecté ?).
7. Takes rapprochés (toutes les 2 s) : PSNR global vs GOP 10 s sans reconfigure.
8. CQP ⇒ no-op vérifié (aucune keyframe forcée, log `skipped (CQP)`).
9. x264 ⇒ no-op vérifié (log `skipped (encoder is not NVENC)`).
10. Latence Take p95 ≤ 78 ms (réf. 73-78 ms logiciel).

**Si un seul critère échoue :** abandon du détour pour le live, retour à
la voie 0 (GOP long + scenecut), sans rien changer d'autre — le rollback
est `PULSAR_TAKE_IDR_RECONFIGURE` retiré + respawn.

## 6. Coût / risque / latence pour le live du 15 janvier 2027

- **Latence ajoutée par Take : 0-1 frame (0-17 ms @60 fps) + durée du
  reconfigure** (estimée < 5 ms, à mesurer). Aucune latence ajoutée quand
  le détour est désarmé (défaut) ou hors NVENC/CBR/VBR.
- **Frames perdues : 0-1 estimées** (file ull, bf=0) — à mesurer [E1].
  Plus si lookahead/B-frames activés (profil qualité, pas le profil live).
- **Coupure visible : non attendue** (même encodeur, sorties jamais
  arrêtées, encode-once / fan-out préservé) — à confirmer par mesure.
- **Risques résiduels :** [E1] reset jette les références/frames en vol ;
  [E2] réservoir VBV réinitialisé ⇒ IDR affamée possible (variante B) ;
  [E3] resets répétés sur Takes rapprochés ⇒ références jamais longues ;
  [E4] course bénigne thread Take / thread encodeur (même pattern que le
  changement de bitrate depuis l'UI OBS) ⇒ IDR glisse d'une frame au pire ;
  [E5] échec silencieux driver ⇒ pas d'IDR sans log. **Aucun de ces
  risques n'existe quand le détour est désarmé.**
- **Coût de maintenance : faible** (stub seul, ~95 lignes, zéro patch
  libobs, zéro ABI). Dette : dépend d'un comportement NVENC non documenté
  comme API de forçage — si NVIDIA change `nvenc_update`, le détour meurt
  silencieusement (les keyframes ne s'alignent plus, le live continue sur
  GOP + scenecut). La voie 1 (patch libobs n° 62) reste la solution de
  fond recommandée.
- **Piège documenté (défaut réel Pulsar) :**
  `PULSAR_NVENC_LOW_LATENCY=1` force tune **`ull`**, pas `ll` (stub
  `:6347-6352`) ; `=0` = profil qualité, non défini = activé (ull).
  Preset NVENC par défaut **p5**, pas p7 (`:4974-4984`). La check-list PC
  doit spawner p5/ull, pas p7/ll.
- **NVENC AV1 : hors scope** (décision Mathias 2026-12-09 ; RTX 3070
  Ampere : H.264/HEVC seulement, AV1 matériel exige RTX 40).

## 7. Fichiers poussés (branche, 6 fichiers)

- `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` (patché, base `a80a4c5b`)
- `docs/encoder-bench/phase3/reconfigure/PHASE3-RECONFIGURE-2026-12-09.md` (ce rapport)
- `docs/encoder-bench/phase3/reconfigure/RECONFIGURE-ACTIVATION.md` (activation + procédure PC)
- `docs/encoder-bench/phase3/reconfigure/take-idr-reconfigure.patch`
- `docs/encoder-bench/phase3/reconfigure/check_reconfigure.py` (16/16)
- `docs/encoder-bench/phase3/reconfigure/take-idr-harness.cpp` (ALL CHECKS PASSED)

Note Pulsar : **14,5/20 inchangée** — code en branche non validé sur
Windows, pas de code livré en production.
