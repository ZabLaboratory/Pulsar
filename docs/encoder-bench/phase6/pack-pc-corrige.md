# Phase 6, chantier 1 — Pack PC Pulsar corrigé (2026-12-09)

**Objectif :** Pulsar objectif 2 — innovation encodeur (goal_f3e446cf5368).
**Contraintes respectées :** jamais main, jamais merge/release, zéro run CI Lumencast,
tests locaux uniquement, Blue / Grid non touchés, NVENC AV1 long terme non touché.
**Note Pulsar : 14,5/20 inchangée** — corrections de pack + docs, pas de code livré.

## 0. Résumé

| # | Correction | Fichiers | Vérification |
|---|---|---|---|
| 1 | `model_path=` → `model=path=` (ffmpeg 7.0.2 rejette `model_path=`, `Option not found`) | `measure_quality.ps1` (pack + `bench/` + 2 branches), notes `corpus-vmaf.md` + `GO-LIVE-15-JANVIER.md` | Grep exhaustif + syntaxe PowerShell (parseur 7.4.6) |
| 2 | Réserve VBV 4000k (H) et medium (J) retirées du pack | `run-pc-validation.ps1`, `README-PC-PACK.md`, `RESULTS-TEMPLATE.md` | Grep H/I/J/vbv/4000k — restes = notes d'abandon uniquement |
| 3 | Matrice d'encodes mise à jour, chiffres corpus v2 30 s | Mêmes 3 fichiers + `measure_quality.ps1` (Takes 300/600, crop 750:125:60:255) | Tous les chiffres re-calculés depuis `results_phase5.json` + `results_vmaf.json` (§4) |
| 4 | Re-vérification complète des scripts | Les 3 scripts du pack + `bench/measure_quality.ps1` | Syntaxe OK ×4, relecture ligne par ligne (§5) — **non exécutés sous Windows** |

## 1. `model_path=` → `model=path=`

**Cause (Phase 5, prouvée) :** ffmpeg statique 7.0.2 rejette `model_path=` dans
`libvmaf` (`Option not found`) ; l'option valide est `model=path=…`, utilisée
avec succès par `phase5/measure_vmaf.py` (7 variantes mesurées).

**Occurrences de code corrigées (4 fichiers, 1 ligne chacun) :**

| Fichier local | Copie en branche | Branche |
|---|---|---|
| `pc-pack/measure_quality.ps1` (l. 96, + en-tête + Takes/crop v2, §3) | `docs/encoder-bench/phase4-validation/pc-pack/measure_quality.ps1` | `Anaïs-Recherche-pulsar-encoder-validation` |
| `bench/measure_quality.ps1` (l. 96, + commentaire phase 6 ; Takes/crop phase 1 inchangés — document historique) | `docs/encoder-bench/phase2/pc/measure_quality.ps1` | `Anaïs-Recherche-pulsar-encoder-gop-av1` |

La forme retenue est `libvmaf=model=path='$modelEsc':…` (chemin quoté, comme
avant) : c'est la forme documentée ffmpeg, et le parseur d'options libvmaf
(`av_dict_parse_string` / `av_get_token`) accepte les valeurs quotées — la
preuve phase 5 utilisait la forme non quotée sous Linux, la forme quotée est
le prolongement direct de l'ancienne ligne (seule la clé change).

**Mentions en prose mises à jour :**
- `phase5/corpus-vmaf.md` (§4, « à vérifier sur le PC » → « corrigé en Phase 6 »,
  + § installation) — local + branche `gop-av1`.
- `GO-LIVE-15-JANVIER.md` (l. 33, 248, 355 : « à corriger » → « corrigé Phase 6 » ;
  critère « NVENC vs x264 H » → « NVENC vs x264 B ») — local uniquement
  (document non poussé).

**Mentions volontairement inchangées (archives, pas du code) :**
- `PHASE5-CONTINUATION-2026-12-09.md` (§5, §7 : « à vérifier sur le PC ») et
  `phase5/go-live.md` : rapports livrés phase 5, on ne réécrit pas l'historique —
  la résolution est ce rapport + le pack corrigé.
- `SYNTHESE-OBJECTIF-2.md` (l. 542, 600 : tâche listée « Non fait ») et
  `phase6/go-live-v2.md` : documents de travail du coordinateur / chantier
  parallèle — **non touchés** (voir §7).
- `phase6/work/remote/` : snapshots distants téléchargés par le chantier
  parallèle phase 6 (09:21–09:22 CET) — **non touchés**.

Grep final `model_path=` sur `~/workspace/pulsar-encoder/` : **0 occurrence
dans du code** (`.ps1` / `.py`). Restes = prose d'incident (phase 5, GO-LIVE,
README, commentaires des scripts corrigés) + archives ci-dessus.

## 2. Réserve VBV 4000k retirée

**Motif (Phase 5, corpus v2) :** H ≈ B (−0,04 dB PSNR après Take : 37,27 vs
37,31 à la frame 300 ; VMAF 96,48 vs 96,55) — aucun effet. J (medium) : gain
évaporé (−1,3 % débit, +0,11 dB, 13,8 ips sur la VM) — NO-GO live.

**Retraits dans le pack :**
- `run-pc-validation.ps1` `Invoke-Matrix` : encodes H (`H_take_vbv4k.mkv`,
  maxrate/bufsize 4000k), I (`I_take_vbv5k.mkv`, 5000k, optionnel) et J
  (`J_take_vbv4k_medium.mkv`, preset medium + VBV 4000k) **supprimés** ;
  commentaire d'en-tête de matrice expliquant le retrait.
- `README-PC-PACK.md` : critères « H vs B », « I vs H », « J » supprimés ;
  critère voie 3 n° 6 « PSNR après-Take ≥ H » → « ≥ B » ; critère voie 1 n° 4
  « mitigée par VBV 4000k si activée » supprimé ; liste « À rapporter »
  (H/I/J retirés) ; section « Corrections Phase 6 » en tête.
- `RESULTS-TEMPLATE.md` : lignes H/I/J du tableau §2 supprimées ; critère
  voie 3 n° 6 → B ; §6 « réserve VBV » → « abandonnée Phase 6 » ; §11 :
  « Réserve VBV 4000k : ABANDONNÉE Phase 5/6 — ne pas réactiver ».
- `GO-LIVE-15-JANVIER.md` : déjà à jour côté décisions (l. 31, 109, 175, 237,
  324 : « ABANDONNÉE Phase 6 ») — seules les 3 lignes `model_path=` restantes
  ont été corrigées ici (§1).

## 3. Matrice d'encodes — chiffres corpus v2 30 s

Corpus v2 : 1280×720 @30 fps, 900 frames, 30 s, Takes frames 300 et 600,
bande texte = panneau Vision réel 750×125 en (60, 255). Source :
`corpus_lossless.mkv`, 389 675 594 o,
sha256 `c6d510010f3b3c5af71649f91463c29197ea0417c620ab89cb95932e015af7df`.

| Variante | Débit | PSNR / texte | VMAF | Keyframes |
|---|---|---|---|---|
| A stock | 2 537,2 kbps | 36,89 / 35,53 | 96,85 | toutes les 60 |
| B Take-aware | 2 515,8 kbps | 36,70 / 34,67 | 96,55 | 0, 300, 600 |
| M GOP10 sc40 | 2 515,8 kbps | 36,70 / 34,67 | 96,55 | 0, 300, 600 |
| K ROI combinée | 2 513,3 kbps | 37,28 / **43,51** | **97,43** | 0, 300, 600 |
| L ROI texte seule | 2 516,6 kbps | 37,13 / 38,98 | 97,23 | 0, 300, 600 |

Gains vérifiés par re-calcul (§4) : K texte **+8,84 dB vs B** à débit −0,1 %,
meilleure VMAF (réserve : VMAF min 90,82, fond affamé) ; L texte **+4,31 dB**,
débit +0,03 % ; K vs L : texte +4,53 dB, global +0,15 dB (les deux ROI
honorées) ; M = B sur débit/PSNR/VMAF/keyframes à 2 décimales (les champs
`encode_fps`/`encode_s` seuls diffèrent : 41,9 vs 41,7 ips — temps, pas
métriques) ; B vs A : −0,84 % débit.

**Changements scripts :**
- `measure_quality.ps1` (pack) : `$Takes = @(300, 600)` (était 75/150/225),
  `$TextCrop = "crop=750:125:60:255"` (était `1160:180:60:470`), durée attendue
  30 s, exemples d'usage H → K/B, référence `corpus_lossless.mkv`.
- `run-pc-validation.ps1` : `$Src = corpus_lossless.mkv` (+ `$CorpusSha256`) ;
  `Invoke-Prereqs` exige 900 frames et vérifie le sha256 (écart = WARN + note
  au rapport, pas un blocage — un corpus régénéré peut différer en octets) ;
  `takeKeys` = `expr:eq(n,300)+eq(n,600)` ; variante **M ajoutée** (`-g 300
  -sc_threshold 40`, critère « M = B ») ; K/L avec le nouvel addroi
  (`x=60:y=255:w=750:h=125:qoffset=-0.1`, + plein écran `+0.1` pour K) et
  critères v2 ; `Invoke-Report` : clés après-Take `"300"`/`"600"` (étaient
  `"75"`/`"150"`/`"225"`) ; `Invoke-Gop10` : attendu corrigé (IDR aux Takes
  sur coupes franches, M = B ; `[0]` seul seulement sans coupe détectée).
- `README-PC-PACK.md` : critères matrice réécrits (§ Critères), voie 0
  (débit −0,84 %, keyframes IDR aux Takes), ROI Solar A/B (+8,84 dB, débit
  ~0 %), ROI Prism (« +8,84 dB » au lieu de « +3,7 dB »), nouvelle section
  **§ Source** (transfert 402 Mo + sha256, ou régénération via
  `bench_phase5.py` + frames-60), durée matrice ~25 → ~30 min.
- `RESULTS-TEMPLATE.md` : §0 source v2 (900 frames, 30 s, sha256), §2 tableau
  (M ajoutée, H/I/J retirées, après-Take 300/600, attendus v2 par variante),
  §4 voie 0 (débit −0,84 %).

**Source 10 s retirée :** `pc-pack/source_lossless.mkv` (2 233 295 o, 300 frames,
Takes 75/150/225) supprimée du pack — suppression récupérable (trash_id
`20261209-092325-721e1b38cc5c47a2a5a115094baebe23`, expire 2027-01-08) —
régénérable via `bench_phase1.py`, et une copie reste dans `bench/`.
La branche ne l'a jamais contenu (vérifié : absent de l'arbre
`d4c762c8`), donc rien à supprimer côté branche.

## 4. Vérification des chiffres (re-calcul depuis les JSON phase 5)

Source : `phase5/results_phase5.json` + `phase5/results_vmaf.json`.
Tous les chiffres du pack (§3) sont exacts :

- A : 2 537,2 kbps / 36,89 / 35,53 / VMAF 96,85 / keyframes toutes les 60.
- B : 2 515,8 / 36,70 / 34,67 / 96,55 / [0, 300, 600].
- M : mêmes débit/PSNR/VMAF/keyframes que B (seuls `encode_fps` 41,9 vs 41,7
  et `encode_s` diffèrent — temps, pas métriques).
- K : 2 513,3 / 37,28 / 43,51 / VMAF 97,43 / VMAF min 90,82.
- L : 2 516,6 / 37,13 / 38,98 / VMAF 97,23.
- K−B texte : +8,84 dB ; L−B texte : +4,31 dB ; K−L texte : +4,53 dB,
  global +0,15 dB ; K débit vs B : −0,1 % ; L débit vs B : +0,03 % ;
  B vs A : −0,84 %.
- H après-Take (PSNR plein cadre) : 37,27/37,41 vs B 37,31/37,42 (−0,04 dB
  à la frame 300) ; H VMAF 96,48 ; J : 13,8 ips, 2 503,9 kbps.
- sha256 corpus dans `run-pc-validation.ps1` = celui de
  `phase5/corpus_manifest.json` : `c6d51001…af7df` (vérifié caractère par
  caractère).
- addroi pack = addroi phase 5 : texte `x=60:y=255:w=750:h=125:qoffset=-0.1`
  (`TEXT_ROI` de `bench_phase5.py`), fond `x=0:y=0:w=1280:h=720:qoffset=0.1`.

## 5. Vérifications des scripts

- **Syntaxe PowerShell :** parseur PowerShell 7.4.6 (téléchargé pour ce
  chantier, `/tmp/pwsh`, non installé en dur) sur les 4 fichiers —
  `measure_quality.ps1` (pack), `run-pc-validation.ps1`,
  `probe_keyframes.ps1` (inchangé), `bench/measure_quality.ps1` :
  **SYNTAX OK ×4** (0 erreur, avant et après les dernières retouches).
  C'est une vérification de syntaxe seulement : **aucun script n'a été
  exécuté sous Windows** (pas de PowerShell/ffmpeg/GPU ici), et ce n'est
  prétendu nulle part — les en-têtes des scripts le disent explicitement.
- **Relecture ligne par ligne :** `run-pc-validation.ps1` relu en entier
  (552 lignes) après retouches ; `measure_quality.ps1` relu en entier
  (128 lignes). Points vérifiés : chemins (`$Src`, `$PackRoot`, `Join-Path`),
  variables d'env des spawns (inchangées sauf les têtes Solar/Prism),
  `$takeKeys`/`-vf`/`-g` cohérents avec `bench_phase5.py`, `Get-FileHash`
  (PS 5.1 OK), `Invoke-Report` (clés `"300"`/`"600"`), `New-Item -Name`
  (tableau accepté), `Get-EncodeFpsFromLog` (source toujours 30 ips),
  fenêtre après-Take 301–310 cohérente avec `measure_vmaf.py`.
- **Grep de contrôle** (`H_take` / `vbv` / `4000k` / `5000k` / `75/150/225` /
  `f0b93b9d` / `3ed6d9aa` / `model_path=` dans le code) : 0 occurrence
  restante dans du code ; les restes sont des notes d'abandon / d'historique
  explicites (§1, §2).
- **Octet-identité local ↔ branche** vérifiée avant push pour les 5 fichiers
  du pack (git blob sha1) et pour `phase5/corpus-vmaf.md` ; re-vérifiée par
  relecture API après chaque push (§6).

## 6. Pushs (Git Data API, arrêt net au premier 403 — zéro 403 rencontré)

**Branche `Anaïs-Recherche-pulsar-encoder-validation`** (base phase 4
`d4c762c8`, main `66bff3f3` intacte) :
- Commit 1 (pack, 4 fichiers) : **`9d0203599ba042744d955594494e6f5219e1cd67`**
  — `docs/encoder-bench/phase4-validation/pc-pack/` : `README-PC-PACK.md`,
  `RESULTS-TEMPLATE.md`, `measure_quality.ps1`, `run-pc-validation.ps1`.
  Vérifié par relecture API : les 4 blobs sont octet-identiques aux locaux,
  parent `d4c762c8`, `probe_keyframes.ps1` inchangé, `source_lossless.mkv`
  absent de la branche (comme avant).
- Commit 2 (ce rapport) : poussé ensuite sur la même branche, sous
  `docs/encoder-bench/phase6/pack-pc-corrige.md` — tête finale vérifiée par
  relecture API après push (voir message de livraison).

**Branche `Anaïs-Recherche-pulsar-encoder-gop-av1`** (base phase 5
`d16b974f`, main intacte) :
- Commit (2 fichiers) : **`docs/encoder-bench/phase2/pc/measure_quality.ps1`**
  (correction `model=path=`, 1 ligne + commentaire) et
  **`docs/encoder-bench/phase5/corpus-vmaf.md`** (note « à vérifier » →
  « corrigé en Phase 6 »). Tête après push : voir message de livraison,
  vérifiée par relecture API (blobs octet-identiques aux locaux).

## 7. Ce qui n'a pas été fait (hors périmètre / restes)

- **Dispatcher IDR unifié (`c2a26c17`, Phase 5) non intégré au pack :** les
  phases Builds / IdrReconfigure / IdrPatch62 du pack ciblent encore les
  anciennes branches (`76a5b88c`, `2e854151`) et l'ancien log de boot
  (`reconfigure detour ARMED` ; le log unifié est `take IDR mode=…`).
  GO-LIVE pointe déjà vers `c2a26c17`. Refonte des phases IDR = chantier
  séparé (nouveaux spawns `PULSAR_TAKE_IDR_MODE=`, nouvelle check-list).
- **Pack non exécuté sous Windows :** aucune preuve d'exécution (matrice,
  builds, spawns) — inchangé, PC ce soir.
- **Corpus v2 non livré dans le pack :** 402 Mo, à transférer ou régénérer
  (README § Source). Aucun transfert effectué ici.
- **Documents non touchés :** `PHASE5-CONTINUATION-2026-12-09.md`,
  `phase5/go-live.md` (archives phase 5) ; `SYNTHESE-OBJECTIF-2.md`,
  `phase6/go-live-v2.md`, `phase6/work/` (chantier parallèle phase 6 du
  coordinateur — snapshots distants 09:21–09:22 CET, têtes de branches
  re-vérifiées inchangées `d4c762c8` / `d16b974f` avant mes pushs).
- **Fichiers de travail de ce chantier :**
  `phase6/push_pack_validation.py`, `phase6/push_report_gopav1.py`
  (scripts de push, réutilisables) ; PowerShell 7.4.6 en `/tmp/pwsh`
  (éphémère, non installé).
...[truncated 5044 chars]