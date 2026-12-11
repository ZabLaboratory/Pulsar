# ÉTAPE 2 — `pulsar-headless` minimal Linux — RAPPORT LIVRÉ

**Date :** 2026-12-11
**Objectif :** goal_7e243009a2f4 — portage complet de Pulsar sur Linux
**Statut : LIVRÉ — premier binaire `pulsar` Linux qui démarre et répond à
obs-websocket en loopback (preuve §5).**
**Procédure reproductible :** `scripts/build-linux-fork.sh` (§3, socle) +
`scripts/build-linux-pulsar.sh` (binaire) + `scripts/probe-loopback-linux.py`
(preuve).

## 0. Verdict en une phrase

Le binaire existe et parle : `pulsar` démarre sous Xvfb (Mesa llvmpipe),
publie `PULSAR_READY`, répond `GetVersion` (OBS 32.1.2 / ws 5.7.3) avec
authentification sur `127.0.0.1:4455`, refuse une seconde instance du même
id, et s'arrête proprement sur SIGTERM/SIGINT (exit 0) — après extraction
des hunks libobs des 4 patches gardés, sans lesquels le stub ne compilait
pas (125 erreurs).

## 1. Ce qui est fait, par blocage

| Blocage | Fait | Fichiers |
|---|---|---|
| C1 `graphics_module` | `"libobs-opengl.so"` sous Linux, `"libobs-d3d11.dll"` sous Windows, surcharge `PULSAR_GRAPHICS_MODULE` | `plugins/pulsar-headless/main.cpp` (`reset_video`) |
| A2/A3 CMake Linux | chemins amont surchargeables (`PULSAR_UPSTREAM_DIR` / `PULSAR_UPSTREAM_BUILD_DIR`), `libobs.so` / `libobs-frontend-api.so`, Qt6 système, rundir `bin/` Linux + `$ORIGIN` RUNPATH, sorties websocket dans le rundir Linux | `CMakeLists.txt` (racine), `plugins/pulsar-headless/`, `pulsar-frontend-stub/`, `pulsar-websocket/CMakeLists.txt` |
| C7 SHA/HMAC | OpenSSL (`SHA256()`/`HMAC()`, libcrypto) sur Linux ; `bcrypt` Windows-only ; `OpenSSL::Crypto` lié sur Linux | `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`, `CMakeLists.txt` |
| C4 arrêt gracieux | `sigaction` SIGTERM/SIGINT → drapeau `g_running` + boucle d'attente (même chemin de teardown que Windows) | `plugins/pulsar-headless/main.cpp` |
| C5 identité runtime | bail legacy-alias POSIX : `flock` + socket Unix abstrait `@pulsar-program-preview`, fichier `pulsar-program-preview.lock`, autorité `legacy-alias` ; `PULSAR_DIRECTSHOW_LEGACY_ALIAS` gardé (interface lue par les probes) | `plugins/pulsar-headless/runtime-identity.cpp/.h`, `main.cpp` |
| C6 durcissement POSIX | 4 gestes `#201` en POSIX (`mkdir` 0700 + `lstat` anti-lien + propriétaire `geteuid`, temp `O_EXCL\|O_NOFOLLOW` 0600, `rename` atomique, re-vérification propriétaire) dans `dir-hardening` et `log-handler` ; `seed_websocket_config` les utilise sur Linux | `plugins/pulsar-headless/dir-hardening.cpp/.h`, `log-handler.cpp`, `main.cpp` |
| Fence navigateur | la barrière `pulsar_browser_pre_shutdown` n'est exigée que si le module `pulsar-browser` est chargé — sans elle, tout arrêt gracieux sans navigateur échouait fermé (`_Exit(1)`) | `plugins/pulsar-headless/main.cpp` (`browser_pre_shutdown_required`) |

Notes :
- `shutdown_event_requested()` n'est **pas** du code mort : sur Windows il
  est appelé par la boucle d'attente (sous `#ifdef _WIN32`) ; il n'a
  simplement pas de pendant Linux — les signaux POSIX le remplacent.
- `shutdown_event_requested()`, l'événement hérité et `SetConsoleCtrlHandler`
  restent intacts sous `#ifdef _WIN32`. Aucun changement Windows de
  comportement, sauf la barrière navigateur (vacuité explicite, voir §1).

## 2. Patches libobs extraits (prérequis du build)

Le stub exige des API introduites par les patches gardés — sans elles, 125
erreurs de compilation, toutes dans `pulsar-frontend-stub.cpp`. Extraits
`libobs/` uniquement, moitiés win-dshow écartées (`patches-linux/README.md`,
détail par patch) : 0009 (5 sections), 0017 (6), 0019 (1), 0050 (5). Dans
leur sillage, les 8 portables en échec à l'étape 1 s'appliquent :
0016, 0018, 0026, 0045, 0046b, 0053, 0055, 0056. Total : **12/12, 0 échec**,
vérifié deux fois (copie de build + clone scratch indépendant).

Fix-up Linux `0056-linux-unused-var-fixup.patch` : `hardware_readback_capable`
et `qualified_readback` ne sont utilisés que sous `#ifdef _WIN32` ; non
gardés, ils cassent libobs avec `-Werror=unused-variable`. Code Windows
byte-identique.

## 3. Builds mesurés (VM 4 CPU / 8 Go, ninja -j2)

| Build | Temps | Résultat |
|---|---|---|
| Fork : `libobs-opengl obs-x264 obs-ffmpeg obs-nvenc obs-frontend-api` (après 12 patches) | 34 s, 55 pas | 0 erreur, 0 warning ; symboles `obs_view_queue_atomic_swap_with_floor`, `obs_get_main_view`, `obs_video_add_borrowed_callback`, `obs_video_get_mix_pipeline_stats`, `obs_view_create_active`, `source_profiler_request_telemetry` présents dans `libobs.so.30` |
| Pulsar : `pulsar-headless` (stub inclus) | 46 s | 0 erreur ; `pulsar` 9,3 Mo |
| Pulsar : `pulsar-websocket` | 233 s (PCH lourde) | 0 erreur ; `obs-websocket.so` 35,6 Mo, locale `en-US.ini` stagée |

Échecs rencontrés et résolus en route (tous documentés dans le rapport
complet) : `/tmp` tmpfs plein pendant la PCH websocket (`TMPDIR` déplacé
hors `/tmp`) ; `libobs-opengl.so` introuvable (lien non versionné manquant
dans le rundir — `build-linux-fork.sh` §5 le crée) ; `default.effect`
introuvable (le binaire doit vivre dans `rundir/Debug/bin`, pas
`bin/64bit` — layout Linux d'OBS).

## 4. Démarrage mesuré

`PULSAR_RUNTIME_ROOT=<state> PULSAR_PORT=4455 xvfb-run` (ou Xvfb direct
`DISPLAY=:99`) :

```
PULSAR_RUNTIME_INSTANCE id=... legacy_alias=1 alias_lease=acquired alias_authority=legacy-alias
PULSAR_SHUTDOWN_CONTROL mechanism=posix_signals signals=SIGTERM,SIGINT
PULSAR_SESSION <id>
PULSAR_READY ws=ws://127.0.0.1:4455 password=<redacted>
pulsar-headless: libobs 32.1.2-6-gbd73b9228-modified-pulsar ready, idling (Ctrl+C to exit)
```

Sans X : `obs_startup` échoue (`Unable to open X display`) — libobs Linux
exige un serveur X, même headless. Avec Xvfb, `reset_video` réussit sur
Mesa llvmpipe (rendu logiciel, sans GPU).

## 5. Preuve loopback (`scripts/probe-loopback-linux.py`, stdlib only)

```
[PASS] boot PULSAR_READY
[PASS] ready url is loopback ws://127.0.0.1:4455
[PASS] Hello op==0
[PASS] Hello carries auth challenge
[PASS] Identified op==2 (negotiatedRpcVersion 1)
[PASS] GetVersion ok obsVersion=32.1.2 wsVersion=5.7.3
[PASS] GetSceneList answered result=True code=100
[SKIP] non-loopback refused (pas d'adresse locale routable sur cette VM)
[PASS] same-id second instance refused exit=1
[PASS] SIGTERM exit code 0
[PASS] shutdown marker in log
[PASS] leases released
RESULT: PASS
```

Preuves complémentaires (même procédure) :
- SIGINT : exit 0, marqueur d'arrêt, baux libérés.
- C1 : `PULSAR_GRAPHICS_MODULE=libobs-nope.so` → exit 1, erreur nommant
  `libobs-nope.so`, `obs_reset_video failed`.
- C5 : deux instances d'id différents démarrent ; la seconde obtient
  `alias_lease=refused` + `legacy_alias=0` (mapping dédié) et exit 0.
- C6 : `obs-websocket/` en 0700, `config.json` en 0600 après boot.
- C7 : trace activée (`PULSAR_TRACE_*`) → `footer_mac`, `manifest_mac`,
  `chain_head` en hex 64 car. réels (branche OpenSSL) ; exit 0.

## 6. Non fait / blocages restants

- **Plugins itération 3** (`pulsar-multi-stream`, `pulsar-scene-source`,
  `pulsar-capture-effects`, `pulsar-camera-effects`) : leurs CMakeLists
  codent encore des chemins Windows (`.lib`, `build_x64`) — non touchés
  ici. `PULSAR_BUILD_CAPTURE_EFFECTS` est désormais une option (défaut ON,
  Windows inchangé).
- **Tests natifs Linux (A4/H1)** : le CTest reste `if(WIN32)` ; les tests
  de logique pure ne sont pas encore câblés Linux.
- **Preuves GPU/encodeur/affichage** : impossibles dans la VM — `libnvidia-encode.so.1`
  absent (pas de pilote NVIDIA), `window_capture`/`wasapi_output_capture`/
  `fade_transition`/`rtmp_output`/`virtualcam_output` non trouvés (plugins
  amont non buildés : `obs-transitions`, `obs-outputs`, `linux-capture`).
  Ces erreurs sont non fatales au boot ; l'encodage réel exige une machine
  Linux avec GPU.
- **Présentation Linux (F1), browser/CEF (F2), caméra virtuelle (B3/B4),
  packaging (G1), patch IDR 0066 (D5)** : inchangés, itérations suivantes.
- **0042/0052 (gardés)** : parties libobs non extraites — aucun consommateur
  Linux ne les exige pour l'instant.
