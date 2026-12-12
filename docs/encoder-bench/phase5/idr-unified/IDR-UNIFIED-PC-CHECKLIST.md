# PC Windows — check-list IDR unifiée (phase 5, chantier 1)

**Branche :** `Anaïs-Recherche-pulsar-idr-unified` (depuis main Pulsar `66bff3f3`).
**PC :** Desktop-6DJBJGG, RTX 3070. Test Vision (`e35be22`) d'abord, comme pour le pack phase 4.
**Prérequis :** ceux du pack phase 4 (`docs/encoder-bench/phase4-validation/pc-pack/README-PC-PACK.md`) : MSVC VS 2022 + CMake + Qt + dépendances OBS 32.1.2, ffmpeg full + ffprobe, `C:\bench\pulsar`, checkout Pulsar sur la branche ci-dessus. Aucune commande NVENC AV1.

## Étape 0 — Build contre libobs STOCK (le stub doit compiler dans tous les modes)

Le stub unifié compile contre libobs stock : le chemin patch62 est sous `#ifdef OBS_ENCODER_REQUEST_KEYFRAME`.

| # | Commande / action | Attendu | Sinon |
|---|---|---|---|
| 0.1 | Build `build-win.ps1` (fork **non** patché, libobs stock), `PULSAR_TAKE_IDR_MODE` absente | Build OK. Log de boot : `[pulsar-take-idr] mode=off (family=nvenc rate_control=CBR encoder=obs_nvenc)` (famille/rate selon le spawn réel). Aucune IDR forcée : keyframes = GOP long + scenecut. | STOP : le stub ne compile pas contre stock → rapporter l'erreur exacte, ne pas contourner. |
| 0.2 | Même build, `PULSAR_TAKE_IDR_MODE=reconfigure` | Build OK. Log : `mode=reconfigure`. 100 Takes : keyframes ±1 frame du Take (cf. étape 2). | Si 0 IDR : voir étape 2. |
| 0.3 | Même build, `PULSAR_TAKE_IDR_MODE=patch62` | Build OK. Log : `mode=patch62` **+ warning** `mode=patch62 demande mais ce build lie libobs stock (patch 0065 non applique...)`. Aucune IDR forcée, **aucun crash**, le Take continue. | Si crash ou build en échec → STOP, rapporter. |
| 0.4 | Même build, `PULSAR_TAKE_IDR_MODE=bogus` | Log : `PULSAR_TAKE_IDR_MODE='bogus' inconnue (...) -> off`. Comportement = off. | Si autre chose → STOP. |
| 0.5 | Même build, `PULSAR_TAKE_IDR_MODE` absente + `PULSAR_TAKE_IDR_RECONFIGURE=1` | Log : alias historique → `mode=reconfigure`. 100 Takes : keyframes ±1. | Si mode=off → l'alias est cassé, STOP. |

## Étape 1 — Fork avec le patch 0065 v2, puis rebuild

**Utiliser la v2 de CETTE branche** (`patches/0065-feat-libobs-encoder-request-keyframe.patch`), pas la v1 de la branche patch62 (sans la macro, le stub compilerait patch62 en no-op silencieux).

| # | Action | Attendu | Sinon |
|---|---|---|---|
| 1.1 | Copier le patch v2 dans le checkout du fork (pin `bd73b922`), `git apply --check` puis `git apply` | Application propre. | STOP : rapporter le rejet exact. |
| 1.2 | Rebuild du fork (upstream + Pulsar), `PULSAR_TAKE_IDR_MODE=patch62` | Build OK. **Risque n° 1 :** `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans les en-têtes du SDK NVENC vendu. Log de boot : `mode=patch62` **sans** le warning stock. | Si échec sur `nvenc.c` → STOP explicite, c'est le risque documenté depuis la phase 3. |
| 1.3 | Vérifier la macro : `findstr OBS_ENCODER_REQUEST_KEYFRAME` dans le `obs.h` installé | `#define OBS_ENCODER_REQUEST_KEYFRAME 1` présent. | Si absent → le fork n'a pas le patch, retour 1.1. |

## Étape 2 — 100 Takes par mode (la preuve)

Scène live réelle (jeu + caméra + overlay texte, 2 Takes min), 1080p60, NVENC H.264 CBR 2500k (défaut Pulsar p5 ll), puis x264 CBR 2500k pour le mode patch62. Mesure : `probe_keyframes.ps1` du pack phase 4 (keyframes ffprobe vs CSV des Takes).

| Mode | Encodeur | Critères go (un seul échec = abandon du mode, retour voie 0) |
|---|---|---|
| `off` | NVENC | Keyframes = GOP long + scenecut (référence, pas d'IDR au Take). 0 frame perdue. Take p95 ≤ 78 ms. |
| `reconfigure` | NVENC CBR | Keyframes **±1 frame** du Take, 100/100. 0 frame perdue. Take p95 ≤ 78 ms. Durée reconfigure < 5 ms (estimée, à mesurer). PSNR après Take ≥ variante H (pas d'IDR affamée). |
| `reconfigure` | NVENC CQP | **No-op loggé** (`CQP: can_change_bitrate=false`), 0 IDR forcée, 0 frame perdue. |
| `reconfigure` | x264 | **No-op loggé** (`encoder is not NVENC`), 0 IDR forcée. |
| `patch62` | NVENC H.264 | Keyframes **±1 frame** du Take, 100/100. 0 frame perdue. Take p95 ≤ 78 ms. |
| `patch62` | NVENC HEVC | Keyframes ±1 frame, 100/100. |
| `patch62` | x264 | Keyframes ±1 frame, 100/100. |
| `patch62` | QSV | Non applicable sur ce PC (pas de QSV) — à faire sur machine Intel si besoin : refus loggé, pas de crash. |

**Cas limites à jouer dans chaque mode actif :**
- **Takes rapprochés** (2 Takes à < 10 frames d'intervalle) : 1 IDR par Take, pas de double IDR sur le même `frameId` (le compte de keyframes doit rester = nombre de Takes, pas plus).
- **Double commit** : si le log montre deux `TakeCommitted` pour le même `frameId`, une seule keyframe doit suivre (garde-fou `takeIdrServedFrameId`).
- **Rollback** : un Take avec rollback force quand même l'IDR (la scène visible a changé) — vérifier 1 keyframe, pas 0, pas 2.

## Étape 3 — Rapport

Remplir `RESULTS-TEMPLATE.md` du pack phase 4 (section IDR unifiée) : pour chaque mode, log de boot exact (`mode=...`), compte keyframes vs Takes, Take p95, frames perdues, PSNR après Take, verdict go/no-go par mode. Joindre les logs `[pulsar-take-idr]` complets.

## Hors scope de cette check-list

- GOP 10 s × IDR unifiée combinés (intégration ultérieure, pas ce chantier) — tester chaque mode avec le GOP par défaut du spawn (2 s) sauf mention contraire.
- ROI (Solar/Prism), QSV v1, NVENC AV1 : inchangés, voir leurs check-lists.
