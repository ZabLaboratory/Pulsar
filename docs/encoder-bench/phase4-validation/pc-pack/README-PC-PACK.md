# Pack validation Windows — Pulsar objectif 2, Phase 4

**PC :** Desktop-6DJBJGG, RTX 3070 (Ampere, NVENC 7e gén. : H.264/HEVC seulement).
**Contexte :** test Vision ce soir, branche `Anaïs-Recherche-vision-144fps`, tête `e35be22`.
**Ordre : test Vision D'ABORD, ce pack ENSUITE** (ne pas perturber la mesure Vision
avec les spawns Pulsar / encodes).
**Durée estimée : ~3 h 30 – 4 h 30** (prérequis 15 min, matrice ffmpeg ~25 min,
builds 45–90 min, 3 × 100 Takes + ROI + latence ~90 min, rapport 15 min).
**Zéro run CI Lumencast. Rien dans main. Ne rien pousser : les résultats restent
locaux, le coordinateur fera un seul push groupé en branche
`Anaïs-Recherche-pulsar-encoder-validation`.**

## Contenu du pack

| Fichier | Rôle |
|---|---|
| `README-PC-PACK.md` | Ce fichier — point d'entrée unique, ordre d'exécution, critères, rollbacks |
| `run-pc-validation.ps1` | Script d'entrée unique : phases `-Phase`, journalisation, verdicts agrégés |
| `measure_quality.ps1` | Mesures PSNR/SSIM/keyframes/VMAF par variante (phase 2, inchangé) |
| `probe_keyframes.ps1` | Keyframes d'un enregistrement vs liste de Takes → verdict d'alignement IDR |
| `RESULTS-TEMPLATE.md` | Modèle de rapport à remplir (chiffres bruts, pas de résumé seul) |
| `source_lossless.mkv` | Source de test (10 s, 720p30, 300 frames, Takes 75/150/225, 2 233 295 o) |

Tout se fait dans PowerShell, depuis **un dossier court sans espace** :
`C:\bench\pulsar` (copier tout le contenu de ce pack dedans).
Le script crée `out\`, `metrics\`, `logs\`, `builds\` sous ce dossier.

## Les 6 branches (main Pulsar `66bff3f3`, jamais touchée)

| # | Chantier | Branche Pulsar | Tête | Ce que le pack en valide |
|---|---|---|---|---|
| 1 | Patch libobs n° 62 (IDR, voie 1, fond) | `Anaïs-Recherche-pulsar-idr-patch62` | `2e854151` | Build fork + stub, 100 Takes x264 + NVENC H.264/HEVC, keyframes ±1, p95 ≤ 78 ms |
| 2 | Reconfigure NVENC (IDR, voie 3, tactique) | `Anaïs-Recherche-pulsar-idr-reconfigure` | `76a5b88c` | Build stub, 100 Takes NVENC CBR, 0 frame perdue, 10 critères, p95 ≤ 78 ms |
| 3 | ROI Solar (voie principale) | Pulsar `Anaïs-Recherche-pulsar-roi-solar` / Solar `Anaïs-Recherche-pulsar-roi-solar` | `ad18b4b7` / Solar `f0b93b9d` | Round-trip Solar → Pulsar, preuve ROI vraie scène, A/B PSNR texte |
| 4 | ROI Prism (filet) | Pulsar `Anaïs-Recherche-pulsar-roi-prism` / Prism `Anaïs-Recherche-pulsar-roi-prism` | `dc6483d7` / Prism `3ed6d9aa` | Round-trip Prism → Pulsar, preuve ROI fond seul, respawn/cache |
| 5 | GOP 10 s + scenecut (voie 0, filet) | `Anaïs-Recherche-pulsar-gop10` | `31f63b67` | Spawn `KEYINT_SEC=10`, `keyint: 600`, preuve correctif repli, ingest Twitch ≥ 10 min |
| 6 | Cap ROI QSV (fermeture propre) | `Anaïs-Recherche-pulsar-roi-qsv` | `cfd72892` | **NON APPLICABLE sur ce PC** (Ryzen 7 3800X, pas d'iGPU Intel, pas de QSV) — §7 |

**Règle ROI v1 : un seul émetteur actif à la fois.** Solar OU Prism, jamais les deux
en même temps. Le pack teste Solar d'abord (§6a), puis Prism (§6b) après arrêt
complet de l'émetteur Solar. Si les deux sont actifs, les résultats ROI sont
invalides (deux cartes concurrentes, `clear_roi` à chaque Take).

**Aucune commande NVENC AV1 dans ce pack.** La RTX 3070 ne peut pas encoder AV1
(§2 le prouve par l'erreur). NVENC AV1 = projet compatibilité matériel long terme,
décision Mathias 2026-12-09.

## Ordre d'exécution (ne pas permuter)

```
0. Prérequis ......... run-pc-validation.ps1 -Phase Prereqs
1. Preuve AV1 absent . run-pc-validation.ps1 -Phase Av1Proof
2. Matrice ffmpeg .... run-pc-validation.ps1 -Phase Matrix
3. Builds ............ run-pc-validation.ps1 -Phase Builds   (guidé, voir §5)
4. Voie 0 GOP 10 ..... run-pc-validation.ps1 -Phase Gop10
5. Voie 3 reconfigure  run-pc-validation.ps1 -Phase IdrReconfigure
6. Voie 1 patch 62 ... run-pc-validation.ps1 -Phase IdrPatch62
7. ROI Solar ......... run-pc-validation.ps1 -Phase RoiSolar
8. ROI Prism ......... run-pc-validation.ps1 -Phase RoiPrism
9. Latence + zéro-copie run-pc-validation.ps1 -Phase Latency
10. Rapport .......... run-pc-validation.ps1 -Phase Report
```

`-Phase All` enchaîne 0–2 puis s'arrête avant les builds (les builds exigent une
présence humaine : chemins `pulsar.exe`, `build-win.ps1`, décisions go/no-go).
Chaque phase écrit ses verdicts dans `logs\verdicts.json` (agrégé, jamais écrasé
sauf re-mesure explicite du même Tag) et ses logs bruts dans `logs\`.

## Prérequis PC (à installer AVANT de lancer, §0 du script)

- Windows 10/11, PowerShell 5.1+, Git (UTF-8 : les noms de branches contiennent `ï`).
- Pilote NVIDIA installé, `nvidia-smi` répond `GeForce RTX 3070`.
- **ffmpeg full + ffprobe dans le PATH** (build Gyan full : `winget install --id Gyan.FFmpeg -e`,
  sinon https://www.gyan.dev/ffmpeg/builds/ — build `ffmpeg-release-full`).
  Exigé : encodeurs `h264_nvenc`, `hevc_nvenc`, `libx264` ; filtres `addroi` et
  `libvmaf` (sinon VMAF = ABSENT, qualité = PSNR/SSIM seulement).
- Modèles VMAF dans `C:\bench\pulsar\models\` : `vmaf_v0.6.1.json` (+ `.pkl` et
  `.pkl.model` en sécurité) — le script les télécharge si absents.
- **MSVC** : Visual Studio 2022 (charge de travail C++ Desktop) + CMake + Qt +
  dépendances OBS 32.1.2 (voir `build-win.ps1` du checkout Pulsar — le script
  vérifie `vswhere` et signale ce qui manque, il n'installe rien).
- **Node.js 24 + npm** (émetteur Solar, tests vitest) et **chaîne Electron Prism**
  (`npm run typecheck`, `vitest run`).
- Checkout Pulsar local (main `66bff3f3`) + accès GitHub (branches `Anaïs-*`).
- Checkout Solar (main `c71eab93`) et Prism (main `e00c8533`) pour les §6a/6b.
- **Sonde latence #253** : la commande exacte est celle de
  `docs/issue-253-nvenc-chain-study.md` dans le checkout Pulsar — la reprendre
  telle quelle, ne pas en inventer une. Le script vérifie sa présence et refuse
  de mesurer la latence sans elle.
- Scène live réelle (jeu + caméra + overlay texte + 2 Takes minimum) pour les
  spawns §§4–6 : le compteur synthétique seul ne suffit pas pour la preuve ROI.
- **Ne pas modifier le code, ne pas changer d'env permanent** : toutes les
  variables d'env du pack ne vivent que dans la fenêtre PowerShell du spawn
  (elles meurent avec elle).

## Critères go / no-go (décider sur les chiffres, pas au jugé)

### Matrice ffmpeg (§2, réf. Linux phase 1 — comparer le SENS, pas les chiffres absolus)
- **B** : keyframes EXACTEMENT `0, 75, 150, 225`, sinon NO-GO (forçage non fonctionnel).
- **H vs B** : PSNR après-Take ≥ +1 dB sur ≥ 2 Takes ET débit ≤ +10 % vs B → GO réserve VBV.
  Linux : +2–3 dB après-Take, débit de retour au niveau de A (+7 % vs B) → GO avec coût.
- **I vs H** : si I ≈ H (±0,2 dB) → 4000k suffit, I abandonné (confirmé Linux).
- **J** : ips ≥ 60 à 720p30 ET PSNR texte ≥ B +1 dB ET débit ≤ B → GO live.
  Si ips < 60 : NO-GO live, GO record/VOD seulement (Linux : 23,6 ips).
- **K vs L** : si K texte ≥ L texte +0,5 dB avec global ≥ L global −3 dB → les deux ROI
  honorées (Linux : +0,90 dB / −2,79 dB). Si K ≈ L : 2e addroi ignoré (à trancher sur PC).
  K et L coûtent ~+15,7 % de bits vs B : GO seulement si le gain texte le justifie.
- **NVENC p7 vs p5** (ll, même débit) : p7 doit gagner ≥ +0,5 dB PSNR texte, sinon garder p5.
- **NVENC vs x264 H** (même débit 2500k) : NVENC à moins de 1 dB texte sous H → GO NVENC live ;
  > 2 dB sous H → rester x264 pour la qualité.
- **VMAF** (si dispo) : confirmation seulement — GO si aucun candidat ne perd > 1 point vs A
  à débit égal ; ne pas décider sur VMAF seul.

### Voie 0 — GOP 10 s (§4)
- Spawn x264 `KEYINT_SEC=10` : log x264 `keyint: 600` (@60 ips) / `keyint: 300` (@30 ips).
  Si `keyint: 120` → env non pris → NO-GO, investiguer, ne pas moyenner.
- Keyframes sur vraie scène : `[0]` seul sur contenu Vision-like (scenecut muet = RÉSULTAT
  attendu, pas un échec) ; IDR sur coupe massive = OUI attendu.
- Preuve correctif repli : spawn famille GPU indisponible + `KEYINT_SEC=10` →
  log `x264 fallback: keyint_sec=10` ET `keyint: 600` (au lieu de 120 sans correctif).
- Débit ≈ −9 % vs GOP 2 s sur même scène (Linux : 1 157 vs 1 273 kbps).
- Ingest Twitch sous GOP 10 s ≥ 10 min : 0 warning / 0 drop côté ingest, sinon NO-GO live
  (rester GOP 2 s — le GOP 10 s est hors recommandation Twitch 2 s).
- Rollback : retirer `PULSAR_VIDEO_KEYINT_SEC` (ou remettre `2`) + respawn ; vérifier
  `keyint: 120` après rollback.

### Voie 3 — reconfigure NVENC (§5, 10 critères, tous obligatoires sauf 8/9 si non applicables)
1. Build MSVC OK. 2. Log boot `[pulsar-take-idr] reconfigure detour ARMED (family=nvenc
   rate_control=CBR ...)`. 3. **100 Takes : keyframes aux `frameId` des Takes, tolérance ±1
   (idéal ±0)** — comptage par `probe_keyframes.ps1`. 4. **0 frame perdue / Take**
   (compteur encodeur + sortie). 5. Durée reconfigure < 5 ms (estimée, log autour de l'appel).
   6. PSNR 10 frames après Take ≥ variante H ; débit instantané à l'IDR ≤ maxrate.
   7. Takes rapprochés (toutes les 2 s) : PSNR global vs GOP 10 s sans reconfigure (pas de
   dégradation > 0,5 dB). 8. CQP : no-op vérifié — aucune keyframe forcée, log `skipped (CQP)`.
   9. x264 : no-op vérifié — log `skipped (encoder is not NVENC)`. 10. **Latence Take
   p95 ≤ 78 ms** (réf. 73–78 ms).
- **Si un seul critère échoue : détour ABANDONNÉ, retour voie 0.** Rollback : retirer
  `PULSAR_TAKE_IDR_RECONFIGURE` + respawn (désarmé, le code est inerte).
- Pièges : `PULSAR_NVENC_LOW_LATENCY=1` force tune **`ull`**, pas `ll` ; preset NVENC
  par défaut **p5**, pas p7. Le spawn de validation est p5/ull (défaut réel).

### Voie 1 — patch libobs 62 (§6, fichier `0065`, pas `0062`)
1. `0065-feat-libobs-encoder-request-keyframe.patch` copié dans `patches/`, `git am`
   rejoue les 62 patches sans conflit ; `stub-take-hook.patch` appliqué au stub ;
   entrée `LIBOBS-CHANGES-0065-entry.md` collée (compteurs 61→62).
2. `build-win.ps1` (éventuellement `-RefreshPatches`) : 0 erreur, **`NV_ENC_PIC_FLAG_FORCEIDR`
   résout dans le SDK NVENC vendu** — si le build échoue là-dessus, STOP, noter
   l'erreur exacte, prévenir le coordinateur (pas de contournement dans le patch).
3. **100 Takes par encodeur** (x264, NVENC H.264, NVENC HEVC) : keyframes vs `frameId`
   ±1, idéal ±0. QSV → `false` + log sans crash (non applicable sur ce PC : pas de QSV).
4. Débit/PSNR vs variante B (IDR affamée attendue, mitigée par VBV 4000k si activée).
5. Latence Take p95 ≤ 78 ms, 1080p60 sans régression.
6. Test ABI : module stock (struct courte) face à la libobs patchée → enregistrement
   normal, `request_keyframe` NULL (pas de refus, pas de lecture hors bornes).
- Rollback : rebuilder sans le patch 0065 (retirer le fichier de `patches/`, rebuild) —
  le patch ne touche pas le chemin nominal sans appel (drapeau `false` = encode
  octet-identique). Si build ou mesures échouent : abandon pour le live, retour voie 0.

### ROI Solar (§6a) — un seul émetteur actif
- Préalables : `npm test` + `typecheck` + `lint` verts dans le repo Solar (branche Solar
  `f0b93b9d`) ; câblage émetteur appliqué (SOLAR-EMITTER-INTERFACE.md §4 — il touche
  des fichiers Solar existants, à faire dans la toolchain Solar, pas ici).
- Round-trip : hint nominal → `{"accepted": true, "applied_regions": 2, "reason": "ok"}`,
  log `[pulsar-scene-hints] applied=2/2 frame_id=...`, snapshot `valid=true, applied_regions=2`.
- Rejets fail-open 2a–2k (cf. PC-WINDOWS-CHECKLIST-ROI.md) : `accepted=false`,
  `applied_regions=0`, encodeur strictement inchangé, puis renvoi nominal accepté.
- TTL 500 ms : hint expiré après 600 ms sans envoi → `expired=1`, Take n'applique rien.
- Preuve A/B vraie scène (x264 ET NVENC H.264, 30 s min, mêmes Takes) : attendu
  PSNR texte +3 à +5 dB, débit +10 à +16 %, global pas plus de −3 dB.
- `clear_roi` à chaque Take : ancienne carte ne survit pas (PSNR fond après Take
  identique au sans-hint ±0,2 dB).
- Carte par défaut (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`) : à tester séparément ; noter si
  la bande par défaut correspond à la scène réelle ou alloue des bits au mauvais endroit.
- Rollback : émetteur Solar arrêté + respawn Pulsar sans hint → comportement main.

### ROI Prism (§6b) — filet, fond seul
- Préalables : build Prism (Electron), `npm run typecheck` et
  `vitest run src/main/runtime/pulsar/_test/pulsar-scene-hints.test.ts` verts.
- Gate off : 2 Takes, **aucun** appel `SetSceneHints`, p95 inchangé (73–78 ms).
- Gate on (`PRISM_SCENE_HINTS_EMIT=1`) : journal `prism.antenna` « Hints de scène émis »,
  `accepted=true, appliedRegions=1, reason=ok, frameId` = frame du TakeCommitted ;
  log Pulsar `[pulsar-scene-hints] applied=1/1` ; snapshot `valid=true, applied_regions=1` ;
  un seul `GetVideoSettings` par runtime (cache viewport).
- Preuve A/B fond seul (x264 ET NVENC H.264, 2500k CBR, 60 s, 2 Takes min) : débit en
  baisse attendue, PSNR texte en légère baisse (−2,6 dB en CRF sur corpus compteur —
  sur vraie scène, noter si visible ou négligeable). **Ne pas vendre la variante Prism
  comme le gain +3,7 dB : ce gain exige l'émetteur Solar.**
- Respawn Pulsar (nouveau `runtimeInstanceId`) : nouveau `GetVideoSettings`, puis
  `SetSceneHints` accepté.
- Rollback : retirer `PRISM_SCENE_HINTS_EMIT` + respawn Prism → comportement main bit-identique.

### Latence Take (§9, sonde #253 — protocole exact du doc, 1080p60, RTMP loopback, décodage logiciel)
- Par spawn : 100 Takes de CHAUFFE (non comptés) puis 100 Takes MESURÉS.
- **p95 ≤ 78 ms : GO. p95 ≤ 68 ms : gain réel (≥ 10 ms sous la référence).
  Gain < 10 ms = bruit. p95 > 78 ms : NO-GO (régression).**
- Écart NVENC vs x264 > 10 ms = investiguer, pas valider.
- Ne pas utiliser NVDEC (mesuré 153–163 ms, plus lent que le logiciel ici).

### Zéro-copie D3D11 (§9 — MESURE SEULEMENT, aucun knob, aucune décision ce soir)
- Aucune variable d'env ne l'active/désactive. Ne rien tenter d'activer.
- Mesurer pendant chaque spawn : latence étape encode (télémétrie patch 0016),
  CPU processus Pulsar (3× 10 s), GPU via `nvidia-smi -l 5`.
- Gate FUTUR (pas de décision ce soir) : zéro-copie validé seulement si −10 ms p95
  minimum, sinon abandon. Ce soir : rapporter les chiffres.

## À rapporter (noms exacts, sous `C:\bench\pulsar\`)

- `logs\prerequis.txt`, `logs\preuve_av1_absent.txt`, `logs\verdicts.json`
- `out\*.mkv` : A_stock, B_take_cbr, H_take_vbv4k, I_take_vbv5k (si fait),
  J_take_vbv4k_medium, L_roi_text, K_roi_combined, NVENC_h264_p5_ll,
  NVENC_h264_p7_ll, NVENC_h264_p7_hq, NVENC_hevc_p7_ll, NVENC_h264_p7_ll_6M (si fait)
- `metrics\psnr_<Tag>_full.log`, `psnr_<Tag>_text.log`, `ssim_<Tag>.log`,
  `keyframes_<Tag>.txt`, `vmaf_<Tag>.json` (si VMAF dispo)
- `results_pc_windows.json` (+ mention explicite « VMAF présent/absent »)
- `logs\capabilities_<spawn>.json`, `logs\latency_<spawn>.txt` (100 valeurs + p50/p95),
  `logs\cpu_<spawn>.csv`, `logs\gpu_<spawn>.csv`
- Extraits record des spawns + keyframes vs Takes (`logs\keyframes_idr_<voie>.txt`)
- `RESULTS-PC-2026-12-09.md` (remplir `RESULTS-TEMPLATE.md`) : une ligne par variante
  et par voie — débit / PSNR / PSNR texte / PSNR après-Take / keyframes / ips /
  VMAF (si dispo) / verdict GO-NO-GO + écarts vs réf. Linux (sens confirmé ou infirmé,
  une phrase par variante).

## Ce que ce pack ne fait PAS (hors scope, rappelé à chaque phase)

- Aucune commande NVENC AV1 (long terme, RTX 3070 incompatible).
- Ne pas appliquer `take-idr-roi-hook-DRAFT.patch` (brouillon phase 1, ne compile pas —
  remplacé par le patch 62 + `stub-take-hook.patch`).
- Pas de QSV sur ce PC (pas d'iGPU Intel) ; la ROI QSV v2 fonctionne déjà sans patch,
  le patch v1 (`obs-qsv11-roi-cap-v1.patch`, branche `cfd72892`) attend une machine Intel.
- Pas de modification du code Pulsar hors des branches listées, pas de push, pas de merge,
  pas de changement d'env permanent, pas de run CI Lumencast.
- La voie 2 (recréation d'encodeur au Take) est **rejetée pour le live** (secondes de
  blackout) — elle n'est pas dans ce pack.
- Si le temps manque : priorité spawns stock / GOP 10 / NVENC, puis voie 3, puis ROI Solar.
  Le patch 62 peut attendre une session dédiée (il ne doit pas retarder le live).

## Sources (dans les branches, pas dans ce pack)

- Phase 1 : `docs/encoder-bench/phase1/PC-WINDOWS-CHECKLIST.md`, `measure_quality.ps1`
- Phase 2 : `docs/encoder-bench/phase2/CHANTIER3-IDR-TAKE-2026-12-09.md`,
  `docs/encoder-bench/phase2/PC-WINDOWS-CHECKLIST-ROI.md`
- Phase 3 patch 62 : `docs/encoder-bench/phase3/patch62/PATCH62-AVANCEMENT-2026-12-09.md`
- Phase 3 reconfigure : `docs/encoder-bench/phase3/reconfigure/RECONFIGURE-ACTIVATION.md`
- Phase 3 GOP 10 : `docs/encoder-bench/phase3/gop10/GOP10-ACTIVATION.md`
- Phase 3 ROI Solar : `docs/encoder-bench/phase3/roi-solar/SOLAR-EMITTER-INTERFACE.md`
- Phase 3 ROI Prism : `docs/encoder-bench/phase3/roi-prism/PC-WINDOWS-CHECKLIST-ROI-PRISM.md`
- Phase 3 QSV : `docs/encoder-bench/phase3/roi-qsv/ROI-QSV-CAP-2026-12-09.md`
