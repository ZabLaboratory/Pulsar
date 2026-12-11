# pulsar-linux-compat — remplacements Linux B5 (nv-filters) + B4 (win-dshow)

Plugin **Linux uniquement** (le CMake retourne immédiatement sur
Windows). Il câble les équivalents des deux familles abandonnées en
v1 du socle Linux, sans toucher au chemin Windows du live.

## Carte de remplacement B5 — nv-filters (patches 0060–0064)

| Fonction Windows (NVIDIA Broadcast) | Équivalent Linux câblé | Écart qualité / fonction |
|---|---|---|
| `nvidia_audiofx_filter` — denoise voix (AudioFX) | **Stock** `noise_suppress_filter` (obs-filters, méthode RNNoise, build interne du fork) — cible `obs-filters` ajoutée à `build-linux-fork.sh` | RNNoise est le remplaçant de référence, qualité proche sur voix ; pas de réglage d'intensité Maxine, latence ~10 ms (480 échantillons). Même moteur câblé sous id Pulsar : `pulsar_linux_denoise_filter` (RNNoise, sources vendored du fork) |
| `nv_greenscreen_filter` — fond virtuel IA sans fond vert | **Stock** `chroma_key_filter` (obs-filters, GPU) + repli CPU `pulsar_linux_greenscreen_filter` (FFmpeg chromakey) | **Écart réel** : chromakey exige un vrai fond vert uni ; la segmentation IA sans fond n'a pas d'équivalent câblé ici |
| `nv_blur_filter` / `nv_background_blur_filter` — flou d'arrière-plan IA | `pulsar_linux_background_blur_filter` (FFmpeg gblur, CPU async, BGRA) | Flou **plein cadre**, pas de segmentation sujet/fond : à combiner avec chromakey + fond flouté en composition, ou accepter le flou global. CPU, pas GPU |
| Video denoise (0063) | Non câblé comme filtre ; FFmpeg `hqdn3d`/`nlmeans` disponibles dans libavfilter du système | À câbler sur le même modèle que gblur si le besoin est confirmé |
| Autoframe / eye-contact (0064, AR SDK) | **Aucun équivalent** | Perte de fonction actée sur Linux tant qu'un modèle AR libre n'est pas intégré |
| `pulsar-nv-secure-load` (chargement DLL NVIDIA) | Sans objet sur Linux (stub no-op v1, C9) | — |

## Carte B4 — win-dshow (caméra virtuelle + retour)

| Fonction Windows | Équivalent Linux câblé | Écart / limite |
|---|---|---|
| `virtualcam_output` (DirectShow, file `OBSVirtualCamVideo`) | **Stock** `virtualcam_output` de `linux-v4l2` (même id, celui que le stub crée déjà) → périphérique `v4l2loopback`, format YUYV | Exige le **module noyau v4l2loopback** chargé sur la machine (`modprobe v4l2loopback exclusive_caps=1 card_label='OBS Virtual Camera'`, le plugin tente `pkexec modprobe` au start). Pas de module = pas de caméra, échec propre. Consommateurs : toute appli V4L2, pas DirectShow |
| `program_return_output` (file `OBSPulsarProgramReturnVideo`) | `program_return_output` de ce plugin → file POSIX B3 (patch 0069), NV12 + metadata `write_ex` (frame_id, timestamps) | Même nom de file et même format que Windows ; lecteur = `video_queue_open_named` POSIX. Orphelins shm après kill brutal : récupérés au prochain create (flock + pid estampillé, patch 0069) |
| Retour Preview (`OBSPulsarPreviewReturnVideo`) | `preview_return_output` de ce plugin, même transport | Idem |
| Helper D3D11 authentifié du retour | Sans objet : la file POSIX est 0600, propriétaire = utilisateur du processus | Modèle d'auth différent (permissions Unix vs token D3D11) |

## Preuves (VM, sans GPU ni module noyau)

`tests/linux-compat-probe` (CTest) : denoise RNNoise mesuré sur bruit
blanc + survie d'un ton 1 kHz, variance avant/après gblur, alpha
chromakey, packing YUY2 BT.601, transport retour **inter-processus**
(writer → file B3 → lecteur fork), enregistrement réel des modules
`obs-filters` / `linux-v4l2` / `pulsar-linux-compat` dans libobs,
état v4l2loopback rapporté.

**Exige une machine Linux réelle** : start de `virtualcam_output`
(module noyau), image caméra virtuelle consommée par une appli,
rendu GPU du `chroma_key_filter` stock, qualité RNNoise sur voix
réelle.

## Tester

```bash
scripts/build-linux-fork.sh --skip-apt   # + obs-filters, linux-v4l2
scripts/build-linux-pulsar.sh            # + pulsar-linux-compat, probe
ctest --test-dir ../pulsar-build -R linux-compat-probe --output-on-failure
scripts/run-probes.sh                    # filter kinds via websocket
```
