# ÉTAPE 3 — Plugins portables + tests Linux — RAPPORT LIVRÉ

**Date :** 2026-12-11
**Objectif :** goal_7e243009a2f4 — portage complet de Pulsar sur Linux
**Statut : LIVRÉ — 4/4 plugins compilent, se chargent et s'enregistrent ;
CTest Linux 9/9 ; probes loopback PASS.**
**Procédure reproductible :** `scripts/build-linux-fork.sh` (socle) +
`scripts/build-linux-pulsar.sh` (binaire + plugins + tests) +
`ctest --test-dir <build>` + `scripts/run-probes.sh` (preuve).

## 0. Verdict en une phrase

`pulsar-multi-stream` (sans AMF), `pulsar-scene-source`,
`pulsar-capture-effects` et `pulsar-camera-effects` compilent en
`.so` Linux (0 erreur, 0 warning), se chargent dans le binaire de
l'étape 2 et répondent sur obs-websocket — vendor `pulsar`
(GetCapabilities : `encoders=['x264']`, pas d'`amf`, `nv_filters`
inutilisable), vendor `pulsar-scene`, et les trois filter kinds
enregistrés — pendant que les tests natifs de logique pure tournent
enfin sous CTest Linux (8/8) avec la suite de probes shell (H2).

## 1. Ce qui est fait, par blocage

| Blocage | Fait | Fichiers |
|---|---|---|
| A2 plugins portables | CMake Linux sous garde plateforme pour les 4 plugins : `PULSAR_UPSTREAM_DIR`/`PULSAR_UPSTREAM_BUILD_DIR` surchargeables, `libobs.so`/`libobs-frontend-api.so`, sortie `rundir/<config>/lib/x86_64-linux-gnu/obs-plugins`. Valeurs Windows inchangées. | `plugins/pulsar-{multi-stream,scene-source,capture-effects,camera-effects}/CMakeLists.txt` |
| D3 AMF | Abandon acté sur Linux : le mapping `h264_texture_amf` → `amf` est sous `#ifdef _WIN32` ; l'énumération omet la famille, le repli reste x264. | `plugins/pulsar-multi-stream/src/plugin-main.cpp` (`encoder_family_for_id`) |
| C9 nv-secure-load | Stub Linux dans le header : mêmes structs et `min_version`, probe « inutilisable » pour afx/vfx/ar, `pulsar_nv_module_should_load()` faux. Implémentation Windows byte-identique sous `#else`. | `plugins/pulsar-nv-secure-load/pulsar-nv-secure-load.h` |
| A4/H1 tests natifs | Tests de logique pure sortis du `if(WIN32)` racine : ws-debug, log-handler, output-classify, output-attempt-settled, dual-lane-config, transition-controller, media-transition, equal-view-swap (+ return-queue-safety, no-op Linux, voir §4). | `CMakeLists.txt` (racine) |
| H2 probes shell | `scripts/run-probes.sh` : phase 1 self-spawn (loopback), phase 2 instance partagée sous Xvfb + probes connect-only, SIGTERM exit 0 exigé, résumé PASS/FAIL/SKIP par probe. Nouvelle probe stdlib `probe-plugins-linux.py`. Entrée CTest `pulsar-offline-probes-linux`. | `scripts/run-probes.sh`, `scripts/probe-plugins-linux.py`, `CMakeLists.txt` |

Bug client corrigé au passage (les deux probes stdlib) : si le Hello
partage le segment TCP de la réponse 101, les octets après le
terminateur d'en-tête étaient jetés et la lecture du Hello expirait
(~1 run sur 2 mesuré). Le reliquat amorce maintenant le récepteur ;
6/6 runs PASS après correction.

## 2. Builds mesurés (VM 4 CPU / 8 Go, ninja -j2, Debug)

| Cible | Temps | Résultat |
|---|---|---|
| `pulsar-multi-stream` | 4 s | 0 erreur, 0 warning ; `.so` 1,1 Mo, `ldd` OK |
| `pulsar-scene-source` | 1 s | 0 erreur, 0 warning ; `.so` 143 Ko, `ldd` OK |
| `pulsar-capture-effects` | 10 s | 0 erreur, 0 warning ; `.so` 3,0 Mo, `ldd` OK |
| `pulsar-camera-effects` | 1 s | 0 erreur, 0 warning ; `.so` 40 Ko, `ldd` OK |
| 8 cibles de test natif | 14 s | 0 erreur |
| `scripts/build-linux-pulsar.sh` complet (incrémental, websocket relinkée) | 112 s | exit 0 |

Configure incrémental : 0,9 s. Disque : 6,7 Go libres sur `/`
(inchangé).

## 3. Preuves d'exécution

`scripts/run-probes.sh` (4,8 s, puis 6/6 runs PASS) :

```
PROBE probe-loopback-linux.py: PASS
PROBE probe-plugins-linux.py: PASS
PROBE shared-instance-sigterm: PASS
SUMMARY: pass=3 fail=0 skip=0
```

Détail plugins (instance partagée, port 4457) : GetVersion
OBS 32.1.2 / ws 5.7.3 ; `GetCapabilities` code 100,
`encoders=['x264']`, `active=x264`, aucun `amf` ;
`nv_filters.module_loaded=False`, `usable={afx: False, vfx: False,
ar: False}` ; `GetDestinations` vide ; `GetNvidiaGpuUsage`
`available=False reason=driver-unavailable` ;
`pulsar-scene/GetCaptureSource` `kind=window_capture` ;
filter kinds `pulsar_capture_effects`, `pulsar_object_blend`,
`pulsar_vignette_filter` enregistrés. Log de boot : les 8 modules
(4 amont + 4 Pulsar) chargés, vendors `pulsar` (19 requêtes) et
`pulsar-scene` enregistrés.

CTest complet : **9/9 passés, 0 échec** (8 natifs + 
`pulsar-offline-probes-linux`, 3,7 s au total).

SKIP honnête démontré : `run-probes.sh -- probe-events.py` →
`PROBE probe-events.py: SKIP` (paquet `websockets` absent, exit 2 de
la probe), jamais compté PASS.

## 4. Non fait / blocages restants exacts

- **`return-queue-safety` n'est pas de la logique pure** (contrairement
  à l'inventaire A4) : `queue-runtime-test.c` inclut `<windows.h>` et
  lie `shared-memory-queue` Win32 (B3). Câblé hors `if(WIN32)` mais
  son propre CMake retourne tôt hors Windows : 0 test enregistré sur
  Linux jusqu'à la réécriture POSIX du transport (itération 7).
- **Tests intrinsèquement Windows, toujours désactivés sur Linux**
  (non réécrits ici) : `directshow-namespace-probe`, `lease-watcher`,
  `runtime-isolation-probe`, `rtwq-lifecycle`, `nv-probe`,
  `dir-hardening-probe` (corps de test Windows-only : il passerait à
  vide sur Linux, donc exclu plutôt que compté), 
  `pulsar-headless-shutdown`, `probe-nvenc-*`, `native-rtmp-receiver` ;
  `d3d11-return-transport` et `program-display-144` n'ont jamais été
  câblés au CMake racine.
- **Manifest encodeurs sous-déclare Linux** : `encoders=['x264']`
  seulement. La whitelist de `encoder_family_for_id` ne connaît ni
  VAAPI (`ffmpeg_vaapi`/`av1_vaapi`, pourtant compilés dans
  obs-ffmpeg) ni les ids NVENC Linux au-delà de ceux déjà listés, et
  `libnvidia-encode.so.1` est absent de la VM. Itération 4
  (encodeurs) ; preuve d'encode = machine Linux avec GPU.
- **Probes Windows-era non portables** : la plupart des
  `scripts/probe-*.py` codent `pulsar.exe`, `build_x64/.../config.json`
  et importent `websockets`/`PIL` (absents ici). Seules les deux
  probes stdlib Linux tournent ; les autres sont SKIP explicites via
  `--`, pas des PASS.
- **Locale** : `Failed to load 'en-US' text` pour multi-stream,
  scene-source, capture-effects — aucun fichier `data/locale` n'existe
  dans le repo pour ces plugins (même état sous Windows), pas une
  régression Linux.
- **Preuves GPU/encodeur/affichage** : création/rendu des filtres,
  encode réel, capture — impossibles dans la VM, exigent une machine
  Linux avec GPU ; non simulées.
- Inchangés : présentation EGL (F1), browser/CEF (F2), caméra
  virtuelle/transport retour (B3/B4), packaging (G1), patch IDR (D5),
  NVML Linux (`GetNvidiaGpuUsage` répond `driver-unavailable`).
