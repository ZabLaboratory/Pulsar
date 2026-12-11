# Étape 5 — Présentation Linux (F1)

**Date :** 2026-12-11 · **Branche :** `Anaïs-Recherche-pulsar-linux-socle`
**Rapport complet :** `ETAPE5-PRESENTATION-2026-12-11.md` (dossier de
l'objectif, hors repo). Main non touchée, aucun merge, zéro run CI.

## Verdict

« Présentation » sur Linux v1 = **offscreen EGL** pour le produit
headless (déjà prouvé aux étapes 2–4), et **`obs_display` →
`eglSwapBuffers`** pour un affichage fenêtré éventuel. Il n'y a pas de
file de présentation à porter : EGL n'a ni maximum-frame-latency ni
waitable object, le compositeur (Wayland) ou le serveur X possède le
rythme. L'étape livre la contrepartie diagnostic du patch 0065
(patch `patches-linux/0067`, knob swap-interval + compteurs present)
et une probe fenêtrée qui présente réellement des frames sous
Xvfb/llvmpipe : 176 draws / 3 s = 58,7 fps, present moyen 5,17 ms.
llvmpipe ne prouve rien sur un vrai GPU ni sur la latence d'affichage.

## Définition du chemin (lecture du code)

- **Produit actuel** : `pulsar-headless` ne crée **aucun**
  `obs_display` (grep : seul `tests/program-display-144` en crée un,
  côté Windows). Le rendu Program vit dans la texture principale
  libobs, consommée par les encodeurs ; le contexte EGL sans swapchain
  se rabat sur un pbuffer 2×2 (`gl-x11-egl.c`, `plat->pbuffer`).
  C'est le chemin prouvé depuis l'étape 2 — la « présentation » v1
  Linux est donc offscreen par construction, cohérent avec la portée
  « sortie RVB Programme locale uniquement ».
- **Fenêtré X11** : `obs_display_create` → swapchain EGL sur fenêtre
  fille XCB (`gl_x11_egl_platform_init_swapchain`), present =
  `eglSwapInterval(0)` codé en dur + `eglSwapBuffers`
  (`gl_x11_egl_device_present`). **Wayland** : même forme
  (`gl_wayland_egl_device_present`). `device_is_present_ready`
  (`gl-nix.c`) retourne **toujours vrai** : aucune porte de readiness,
  aucune file, aucune statistique — l'opposé du 0065 D3D11 (latence
  1/2/3, waitable, trace DXGI).
- **DRM/KMS direct** : écarté en v1. libobs-opengl n'a que deux
  plateformes (`OBS_NIX_PLATFORM_X11_EGL`, `OBS_NIX_PLATFORM_WAYLAND`,
  `obs-nix-platform.h`), aucun backend GBM/KMS ; en écrire un = nouveau
  backend, exige DRM master + écran, hors périmètre VM et hors besoin
  headless.
- **Équivalent file/latence** : sur Wayland, le rythme réel vient des
  frame callbacks du compositeur et de `wp_presentation` (feedback) —
  non câblés dans libobs-opengl au pin. Sur X11, DRI3/Present. Rien de
  tout ça n'est simulable en VM ; c'est le chantier « machine GPU +
  écran », pas un portage mécanique du 0065.

## Implémenté (patch 0067, `patches-linux/`)

- `PULSAR_EGL_SWAP_INTERVAL=0|1` opt-in (défaut 0 = valeur historique),
  lu une fois, appliqué par les present X11 **et** Wayland.
- Compteurs dans `gl-nix.c` : `readiness_checks`, `present_calls`,
  timestamps `CLOCK_MONOTONIC` début/fin du dernier present, durée
  totale/max de l'appel `eglSwapBuffers`. Exportés par
  `pulsar_opengl_program_present_snapshot()` (header
  `libobs-opengl/pulsar-program-present-linux.h`, ABI diagnostic
  runtime-interne comme le 0065, à appeler sous `obs_enter_graphics`).
- 100 insertions, 5 fichiers, défaut inchangé, Windows inchangé
  (fichiers Linux uniquement). `scripts/build-linux-fork.sh` applique
  0067 après 0066 (30 patches).

## Mesuré (VM, Xvfb, llvmpipe, 1280×720@60)

Nouvelle probe `tests/program-present-linux-probe/` (CTest, xvfb-run,
retour tôt sur Windows / fork absent) : fenêtre X11 réelle,
`obs_display`, draw callback `obs_render_main_texture`, snapshot via
dlsym.

| Run | Draws | Cadence | Intervalle draw médian / p95 / max | Present moyen / max |
|---|---|---|---|---|
| swap_interval=0, 3 s | 176 | 58,7 fps | 16,67 / 17,60 / 89,81 ms | 5,17 / 18,78 ms |
| swap_interval=1, 2 s | 120 | 60,0 fps | 16,67 / 16,90 / 27,72 ms | 4,48 / 13,82 ms |

`present_calls` = draws + 1 (frame en vol), `readiness_checks ==
present_calls` (aucune porte EGL, confirmé par mesure). Le coût
present llvmpipe (~5 ms) est une copie logicielle Xvfb, pas un chiffre
GPU. CTest complet : **11/11** (10 de l'étape 4 + cette probe),
probes loopback incluses — aucune régression du chemin headless.

## Exige du matériel (non simulé)

- Preuve d'affichage réelle : machine Linux GPU + écran, X11 et
  Wayland, cadence vsync, tearing, latence présentation→photon.
- Équivalent « file latence 2 » : frame callbacks / `wp_presentation`
  côté Wayland, DRI3 Present côté X11 — à concevoir sur la machine
  cible, pas en VM.
- DRM/KMS direct scanout : nouveau backend libobs-opengl, hors v1.
