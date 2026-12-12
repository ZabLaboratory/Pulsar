# Pulsar objectif 2 — Phase 4 : validation, pack PC, intégration

**Date :** 2026-12-09
**Statut :** Phase 4 livrée. Tout ce qui pouvait être fait sans GPU Windows est fait.
**Objectif : NON terminé** — il ne le sera que quand les preuves Windows existeront
(builds MSVC, 100 Takes par voie, preuve ROI vraie scène, VMAF).
**Main Pulsar :** `66bff3f3` inchangée. Zéro run CI. NVENC AV1 non touché (long terme).
**Note Pulsar :** 14,5/20 inchangée.

## 1. Branche d'intégration — poussée, tête `d4c762c8`

Branche `Anaïs-Recherche-pulsar-encoder-validation`, 2 commits, main inchangée,
zéro 403, jamais merge.

| Commit | Contenu |
|---|---|
| `76f5f1ee` | Intégration : GOP 10 + reconfigure + ROI, 26 fichiers, code +795/−13 |
| `d4c762c8` | Pack PC (5 fichiers texte, voir §2) |

### Patchs intégrés
- **GOP 10 s + scenecut (voie 0)** : correctif `applyX264Defaults` — `keyint_sec`
  suit `PULSAR_VIDEO_KEYINT_SEC` aussi en repli x264 (stub +22/−11, le « +13/−9 »
  du rapport phase 3 était inexact). Conflit GOP10 × reconfigure résolu à la main
  (hunk #5, `rateControl` hissé, sémantique identique).
- **Reconfigure NVENC (voie 3, tactique IDR)** : `requestTakeIdrOnTake()` + 3
  atomiques + snapshot boot, IDR 0–1 frame au Take, opt-in
  `PULSAR_TAKE_IDR_RECONFIGURE=1` (stub +95/−1).
- **ROI côté Pulsar** : vendor `pulsar:SetSceneHints`, `add_roi`/`clear_roi`,
  `clear_roi` à chaque Take, carte par défaut opt-in (header +218, stub +306,
  multi-stream +154/−1). Le patch ROI est octet-identique entre Solar et Prism
  (un seul code côté Pulsar). Émetteur v1 : **Solar principal** (rects texte),
  **Prism filet** (fond seul), un seul actif à la fois.

### Patch 62 EXCLU de l'intégration
Conflit d'ancre précis : hook stub `@@ -6030` (ancre main `vendor->freezeAfterFrontendRollback()`
:6030) — sur l'intégré, le bloc reconfigure occupe cet emplacement (:6403–6407).
Raisons de fond : redondance IDR avec la voie 3, hook incompilable contre libobs
stock (symbole inexistant sans fork 0065), vérificateur ROI P2-10 l'interdit.
Matériel conservé dans `Anaïs-Recherche-pulsar-idr-patch62` / `2e854151` ;
remplacer l'appel reconfigure par le hook, ou utiliser la branche unifiée (`c2a26c17`) — ne jamais appliquer le hook sur une branche qui a déjà un site IDR.
Cap QSV également hors branche (patch fork seul, PC sans QSV).

### Vérificateurs rejoués sur l'intégré
| Vérificateur | Résultat |
|---|---|
| `check_gop10_fix.py` | **12/12** |
| `check_reconfigure.py` | **16/16** |
| `check_roi_phase2.py` | **11/11** (dont P2-10) |
| `check_roi_libobs.py` | **9/11** — ROI-6 + IDR-3 FAIL = effets voulus de l'intégration |
| `check_patch62.py` | **25/28** — 18/18 fork PASS, 3 échecs = hook stub exclu |

Détail : `~/workspace/pulsar-encoder/phase4-validation/PHASE4-VALIDATION-2026-12-09.md`
(aussi dans la branche : `docs/encoder-bench/phase4-validation/`).

## 2. Pack validation Windows — prêt, poussé dans la branche

`docs/encoder-bench/phase4-validation/pc-pack/` (branche, commit `d4c762c8`) et
`~/workspace/pulsar-encoder/pc-pack/` (local, + `source_lossless.mkv` 2,2 Mo non
poussé, régénérable depuis le banc).

| Fichier | Contenu |
|---|---|
| `README-PC-PACK.md` | Point d'entrée unique : ordre des 11 phases, 6 branches/têtes, critères go/no-go chiffrés par voie, rollbacks, hors scope |
| `run-pc-validation.ps1` | Script d'entrée unique, 502 lignes, `-Phase Prereqs/Av1Proof/Matrix/Builds/Gop10/IdrReconfigure/IdrPatch62/RoiSolar/RoiPrism/Latency/Report/All`, logs + `verdicts.json` |
| `probe_keyframes.ps1` | Keyframes ffprobe vs CSV des Takes → alignement exact / ±1 |
| `measure_quality.ps1` | Copie octet-identique du script phase 2 |
| `RESULTS-TEMPLATE.md` | Modèle de rapport à remplir sur le PC |
| `source_lossless.mkv` | Source de test locale (10 s, 720p30, Takes 75/150/225) |

Contenu : matrice ffmpeg 13 encodes (2500k CBR, NVENC p5/p7 ll, p7 hq, HEVC p7 ll,
x264), 100 Takes par voie IDR, round-trips ROI Solar puis Prism (arrêt explicite
de l'émetteur Solar entre les deux), latence Take p95 ≤ 78 ms (réf. sonde #253
73–78 ms, gain < 10 ms = bruit), zéro-copie D3D11 en mesure seulement, QSV marqué
non applicable sur ce PC. **Aucune commande NVENC AV1** — seule la preuve
d'absence (§1). Scripts **jamais exécutés** (pas de PowerShell dans la VM) ;
accolades 95/95, crochets 41/41 vérifiés ; à lancer une fois sur la variante A
avant le batch. Le script refuse de mesurer la latence sans la commande exacte
de la sonde #253 (lue dans le checkout, rien inventé).

Prérequis PC exacts : Windows 10/11, PowerShell 5.1+, Git, `C:\bench\pulsar`,
pilote NVIDIA + `nvidia-smi` (RTX 3070), ffmpeg full + ffprobe (Gyan full,
`libvmaf` + modèles, sinon VMAF = ABSENT), MSVC VS 2022 + CMake + Qt +
dépendances OBS 32.1.2, Node.js 24 + npm, chaîne Electron Prism, checkouts
Pulsar main `66bff3f3` / Solar `c71eab93` / Prism `e00c8533`, scène live réelle
(jeu + caméra + overlay texte, 2 Takes min), test Vision (`e35be22`) avant le pack.

## 3. Cross-compilation Linux → Windows — impossible ici, prouvé

Rapport : `~/workspace/pulsar-encoder/CROSSCOMPILE-2026-12-09.md`.

- **mingw-w64 installé** (GCC 13-win32 + variante `-posix`, cmake 3.28.3 déjà
  présent). Chaîne prouvée fonctionnelle : header logique pure
  `pulsar-scene-hints.h` compile propre (`-Wall -Wextra -Werror`, exit 0) ;
  les deux harnais Phase 3 compilent en vrais `.exe` PE32+ Windows (non lancés,
  pas de Wine, non présentés comme preuve d'exécution).
- **Aucun stub ne compile ici** : les 4 unités × 5 branches échouent à
  l'identique — `obs.h: No such file or directory` ; CMake seul :
  `No non-Qt x64 obs-deps directory found`. SDK OBS/Qt/obs-deps, SDK NVENC,
  MSVC/ATL absents. Seul MSVC + `build-win.ps1` sur le PC peut compiler le stub.
- **Découverte majeure : 3 branches ont un stub octet-identique à main**
  (md5 `76737d4942…`, blob `a80a4c5b`) — `idr-patch62`, `gop10`, `roi-qsv`.
  Leurs patchs existent comme **documents non appliqués** (`stub-take-hook.patch`,
  `pulsar-frontend-stub-gop10-fallback.patch`, patch `0065` libobs) ;
  `git apply --check` passe proprement. **Étape 1 sur le PC = appliquer ces
  patchs avant tout build**, sinon le build MSVC compilera du code main.
  Branches `idr-reconfigure` et `roi-solar`/`roi-prism` contiennent bien le code
  patché. Le piège GOP10 est toujours présent dans le fichier récupéré.
- Check-list de compilation PC précise dans le rapport (§7) : VS 2022 + ATL,
  CMake, pin upstream `bd73b922`, étape 1 appliquer les patchs, puis upstream
  (`windows-x64`, headless) puis Pulsar (`pulsar.exe` attendu dans
  `upstream/build_x64/rundir/RelWithDebInfo/bin/64bit/`), ordre recommandé
  gop10 → reconfigure → patch62 → ROI Solar puis Prism, un seul émetteur actif.
- Incident outil : `gh.py` échoue sur les branches `Anaïs-…` (`ï` non
  percent-encodé) — contournement `fetch_branch_file.py` écrit sur place
  (GET seulement, même flux d'identifiants).

## 4. Nettoyage /tmp — fait

| | Utilisé | Libre | % |
|---|---|---|---|
| Avant | 162 Mo | 351 Mo | 32 % |
| Après | 13 Mo | 500 Mo | 3 % |
| Libéré | ~149 Mo | | |

L'incident Phase 3 (/tmp plein à 100 %) s'était déjà partiellement résorbé seul
(`npm-cache2` disparu, `pytest-of-root` redescendu de 262 à 143 Mo).
Supprimé : `pytest-1` (72 Mo), `pytest-2` (72 Mo), `node-compile-cache`
(6,4 Mo), `tsx-0` (0,3 Mo) — aucun processus pytest/node/tsx en cours.
Conservé : `pytest-3` (session courante), fichiers de travail Phase 3
(`/tmp/pulsar-*`, `/tmp/roi-*`, `/tmp/patch62`, `/tmp/obs-studio`,
`/tmp/prism-roi`, ~15 Mo), temporaires du build Rust grid en cours
(processus `cc` actif, non touché).

## 5. GOAL.md — mis à jour

Sections Phase 2 (rappel), Phase 3 (tableau des 6 chantiers, branches et têtes),
Phase 4 (chiffres /tmp + blocages PC exacts) ajoutées, rien d'existant modifié.
Objectif explicitement **NON marqué terminé**.

## 6. Ce qui attend le PC ce soir — liste exacte

PC : Desktop-6DJBJGG, RTX 3070, test Vision (`e35be22`) avant le pack.

1. **Builds MSVC** : stub intégré (GOP10 + reconfigure + ROI) ; risque n° 1 =
   `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans le SDK NVENC vendu (STOP
   explicite dans le pack si échec) ; **appliquer d'abord les patchs patch62 /
   gop10** (branches au stub = main, §3) ; build Prism ; `npm test/typecheck/lint`
   Solar.
2. **100 Takes par voie IDR** : patch 62 (x264 + NVENC H.264 + NVENC HEVC),
   reconfigure (10 critères, un seul échec = abandon, retour voie 0),
   GOP 10 (scenecut muet attendu = résultat, pas échec). Keyframes ±1 frame,
   Take p95 ≤ 78 ms, 0 frame perdue.
3. **Preuve ROI vraie scène** : round-trips Solar → Pulsar puis Prism → Pulsar
   (un seul émetteur à la fois), A/B vraie scène, carte par défaut opt-in.
   Câblage Solar non appliqué, `resolveChangedRects` non écrite, fond seul
   Prism −2,6 dB à re-mesurer.
4. **VMAF** : ffmpeg full + modèles, sinon PSNR/SSIM seulement.
5. **Zéro-copie D3D11** : mesure seulement, aucun knob, aucune décision ce soir.
6. **GOP 10 s / ingest Twitch ≥ 10 min** (hors recommandation 2 s, non testé).
7. **QSV** : machine Intel requise, PC sans QSV — non applicable ce soir.

## 7. Branches — état final

| Branche | Tête |
|---|---|
| `Anaïs-Recherche-pulsar-encoder-gop-av1` | `1b5583c3` |
| `Anaïs-Recherche-pulsar-idr-patch62` | `2e854151` |
| `Anaïs-Recherche-pulsar-idr-reconfigure` | `76a5b88c` |
| `Anaïs-Recherche-pulsar-roi-solar` (Pulsar) / Solar | `ad18b4b7` / `f0b93b9d` |
| `Anaïs-Recherche-pulsar-roi-prism` (Pulsar) / Prism | `dc6483d7` / `3ed6d9aa` |
| `Anaïs-Recherche-pulsar-gop10` | `31f63b67` |
| `Anaïs-Recherche-pulsar-roi-qsv` | `cfd72892` |
| **`Anaïs-Recherche-pulsar-encoder-validation`** | **`d4c762c8`** (2 commits) |

Main Pulsar `66bff3f3` inchangée (vérifié). Main Solar `c71eab93`, main Prism
`e00c8533` inchangées. Blue / Grid non touchés. NVENC AV1 non touché.
