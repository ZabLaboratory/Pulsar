# pulsar-browser (CEF) sur Linux — chantier 5, blocage F2

Date : 2026-12-11. **État 2026-12-12 : mergé dans main (`ef2f3a08`) —
browser/CEF Linux fait, opt-in `--with-browser`, défaut OFF ; DMA-BUF
non prouvé (GPU).** Branche d'origine `Anaïs-Recherche-pulsar-linux-browser`
(basée sur le socle `83c28c4`). Windows inchangé : tout le spécifique
Windows est gardé `if(WIN32)` / `#ifdef _WIN32`.

## Verdict

Le plugin compile, se charge et rend sur Linux (VM, Xvfb/llvmpipe) :
`browser_source` enregistré, CEF initialisé, page locale rendue en
logiciel (OnPaint) et relue par screenshot websocket
(640×360, ratio bleu 0,973). Le chemin textures partagées DMA-BUF
n'est **pas** prouvé : il exige le fork CEF d'OBS et une machine
Linux avec GPU (voir §4). Ne pas simuler.

## 1. CEF Linux 6533

- Windows vend `cef_binary_6533_windows_x64_v2` (CDN OBS), runtime
  Chromium **127.0.6533.120**.
- Le CDN OBS ne publie **aucun** build Linux 6533 : `cef_binary_6533_linux64.tar.bz2`,
  `cef_binary_6533_linux_x64.tar.xz`, variantes `_v2` → 404 vérifiés
  le 2026-12-11. OBS Linux obtient son CEF via les distributions /
  Flatpak, construit depuis le fork CEF d'OBS.
- Provisionnement retenu : binaire **officiel** CEF (Spotify CDN),
  `cef_binary_127.3.5+g114ea2a+chromium-127.0.6533.120_linux64_minimal.tar.bz2`
  — même Chromium 127.0.6533.120 que le Windows, SHA1
  `5116dec271b16baf3940bdb51a900fb5138c7f76` (index officiel), 354 893 823 octets.
- Script reproductible : `scripts/fetch-cef-linux.sh`
  (télécharge, vérifie SHA1, extrait `--no-same-owner` vers
  `.deps/cef_binary_6533_linux_x64`, gitignoré ; idempotent).
  CMake cherche `.deps/cef_binary_*linux*`, `upstream/.deps/…`, ou
  `-DPULSAR_CEF_ROOT=<dir>`.

## 2. CMake (`plugins/pulsar-browser/CMakeLists.txt`)

| Élément | Windows (inchangé) | Linux |
|---|---|---|
| libobs / frontend | `RelWithDebInfo/obs.lib` | `libobs.so` / `libobs-frontend-api.so` |
| rundir plugins | `rundir/RelWithDebInfo/obs-plugins/64bit` | `rundir/<config>/lib/x86_64-linux-gnu/obs-plugins` |
| runtime MSVC | `/MT`, `CMAKE_MSVC_RUNTIME_LIBRARY`, `/IGNORE:4099` | — |
| liens | `d3d11 dxgi Ws2_32` | `Threads`, `dl`, rpath `$ORIGIN` |
| include pthread | `deps/w32-pthreads` | — (pthread système) |
| ip-string | `deps/ip-string-windows.cpp` | `deps/ip-string-posix.cpp` (existant amont, `inet_pton`) |
| helper | `add_executable(… WIN32)` + manifest + `/SUBSYSTEM:WINDOWS` | exécutable console, `main()` |
| CEF wrapper | prébuilt `/MT` du pin OBS | compilé depuis `libcef_dll/` |
| nlohmann_json | obs-deps | paquet système (`nlohmann-json3-dev`) |
| staging runtime | `libcef.dll`, `chrome_elf.dll`, `.pak`, locales… | `libcef.so`, `libEGL/libGLESv2/libvk_swiftshader/libvulkan`, `chrome-sandbox`, snapshots, `.pak`, locales |

Le code C++ était déjà largement gardé (`windows.h`, `d3d11.h`, DXGI
sous `#ifdef _WIN32` ; branches `__linux__` héritées d'obs-browser).
Un seul correctif code : `#include <util/platform.h>` dans
`obs-browser-source.cpp` (`os_gettime_ns` non gardé, déclaré en
pratique via `windows.h` sur Windows).

## 3. Build et test

```bash
scripts/build-linux-fork.sh --skip-apt        # fork, preset ubuntu
scripts/build-linux-pulsar.sh --with-browser  # fetch CEF + build
# ou, CEF déjà provisionné :
scripts/fetch-cef-linux.sh

PULSAR_EXPECT_BROWSER=1 scripts/run-probes.sh -- probe-browser-linux.py
ctest --test-dir ../pulsar-build --output-on-failure
```

Sans `--with-browser`, comportement v1 inchangé (browser OFF,
probes pass=3). Avec : probes pass=4 (probe-browser-linux en extra),
`browser_source` dans `GetInputKindList`, log de boot
`[obs-browser]: CEF Version 127.0.6533.120 (runtime), 127.3.5+… (compiled)`.

Piège constaté : la barrière readiness CEF (5 s,
`obs-browser-plugin.cpp`) rejette le premier `browser_source` si
`CefInitialize` dépasse — mesuré ~11 s à froid en VM chargée, ~1 s à
chaud. Le `CreateInput` websocket réussit quand même avec une source
vide. La probe retente remove+create ; un hôte Linux doit faire de
même ou pré-initialiser. Timeout non modifié (comportement Windows).

Packaging : `scripts/package-linux.sh` embarque le payload CEF si
`pulsar-browser.so` est présent (helper, `.pak`, locales, snapshots),
strip inclus (`libcef.so` ≈ 1,3 Go non strippé), rpath
`$ORIGIN:$ORIGIN/..` pour le plugin et le helper.

## 4. Textures partagées : ce qui manque exactement

Le chemin Linux EGL/DMA-BUF existe déjà dans le code hérité
(`browser-client.cpp` : `gs_texture_create_from_dmabuf`,
`drm-format.cpp`, formats/modifiers DRM) mais il dépend de
l'extension **`CEF_OSR_EXTRA_INFO`** du fork CEF d'OBS
(`CefAcceleratedPaintInfo` avec planes/fds/modifier). Le CEF officiel
6533 ne la porte pas (vérifié dans `include/cef_version.h` : absent),
donc `cef-headers.hpp` ne définit pas `ENABLE_BROWSER_SHARED_TEXTURE`
sur Linux et le plugin rend en logiciel (OnPaint → upload texture).

Le CMake détecte `CEF_OSR_EXTRA_INFO` dans les headers : déposer un
build Linux du fork CEF OBS dans `.deps/` active le chemin DMA-BUF
(`drm-format.cpp` inclus) sans changement CMake. Reste alors à
prouver, sur machine Linux avec GPU (`/dev/dri`, EGL DMA-BUF) :

1. `obs_cef_all_drm_formats_supported()` vrai sur le driver cible ;
2. `OnAcceleratedPaint` reçu, `gs_texture_create_from_dmabuf` OK,
   copie vers la texture source sans tearing ;
3. `PULSAR_BROWSER_GPU=1` + blacklist NVIDIA (`check_hwaccel_support`) ;
4. cadence réelle à la résolution du live.

Aucun de ces points n'est simulable en VM (pas de `/dev/dri`).
