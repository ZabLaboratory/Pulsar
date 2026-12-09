# Pulsar objectif 2 — Chantier 4/4 : check-list PC Windows finale
# Date : 2026-12-09 ~07:00 CET. Statut : LIVRÉ, prêt à exécuter ce soir.
# Zéro run CI Lumencast, rien dans main Pulsar, RIEN POUSSÉ par ce chantier :
# les fichiers ci-dessous sont locaux, le coordinateur fera un seul push groupé.

## Livrables de ce chantier

| Fichier | Contenu |
|---|---|
| `bench/PC-WINDOWS-CHECKLIST.md` | Check-list finale, commandes exactes copiables-collables, ordre d'exécution (§0–§11) |
| `bench/measure_quality.ps1` | Script de mesure PSNR/SSIM/keyframes/VMAF + agrégation `results_pc_windows.json` (même méthode que `bench_phase1.py`) |
| `CHANTIER4-PC-WINDOWS-2026-12-09.md` | Ce rapport |

## Ce qui est prêt

- **Vérifications préalables (§1)** : commandes exactes (nvidia-smi, ffmpeg
  -version/-encoders/-filters, CPU), sorties attendues, consignation dans
  `logs\prerequis.txt`, version Pulsar 3.0.2 / libobs pin bd73b922 à noter
  depuis le log de démarrage.
- **Preuve d'absence NVENC AV1 (§2)** : commande + consigne de copier-coller
  l'erreur exacte, et conduite à tenir si l'encode réussissait contre toute
  attente (STOP, prévenir le coordinateur).
- **Source (§3)** : `source_lossless.mkv` identifiée (2 233 295 octets, 300
  frames, 10 s, 720p30, Takes 75/150/225), commande ffprobe de vérification,
  et avertissement explicite sur le crop texte du banc synthétique
  (1160:180:60:470) — à ne pas confondre avec la bande du vrai compteur
  Vision (x 248-808, y 256-376).
- **Matrice ffmpeg (§4, 11 encodes + 2 optionnels)** : A stock, B Take-aware
  CBR (AJOUTÉE — la v1 n'avait que A/H/J, B manquait alors que c'est la
  référence de H), H VBV 4000k, I VBV 5000k (optionnel), J medium, L ROI
  texte, K ROI combinée, NVENC H.264 **p5 ll (AJOUTÉ — c'est le défaut réel
  Pulsar)** / p7 ll / p7 hq, NVENC HEVC p7 ll, NVENC p7 ll 6000k (optionnel,
  diagnostic). Tous les encodes x264 et NVENC à **2500k CBR pour être
  comparables** (la v1 mettait NVENC à 6000k, ce qui faussait la comparaison
  avec x264) ; le 6000k n'est plus qu'un diagnostic optionnel.
- **Mesures qualité (§5 + script)** : méthode identique à `bench_phase1.py`
  (PSNR par frame via stats file, moyenne + 10 frames après chaque Take,
  PSNR bande texte, SSIM All, keyframes, débit depuis la taille) ; table de
  référence Linux complète (§5.2) avec les enseignements à confirmer/infirmer.
- **VMAF (§5.1)** : procédure exacte — test de présence, installation build
  full via `winget install --id Gyan.FFmpeg` (fallback gyan.dev manuel),
  téléchargement des 3 fichiers modèle (`.json` + `.pkl` + `.pkl.model`,
  URLs `raw.githubusercontent.com/Netflix/vmaf/master/model/...` vérifiées
  par recherche web), commande via le script. Fallback explicite : si
  l'installation échoue, VMAF = absent, PSNR/SSIM seulement, à déclarer.
- **Spawns Pulsar (§6, 5 spawns)** : blocs d'env exacts par spawn, avec
  vérification GetCapabilities + preset réellement appliqué (piège
  preset/preset2) + preuve keyframes live (§6.5, commande ffprobe corrigée).
- **Latence Take p95 (§7)** : protocole exact — 1080p60, RTMP loopback,
  décodage LOGICIEL, 100 Takes de chauffe + 100 mesurés, premier repère
  décodé, p50/p95, référence 73–78 ms, règle "gain < 10 ms = bruit".
- **Zéro-copie (§8, mesure seulement)** : télémétrie patch 0016, mesure CPU
  par delta `Get-Process` (indépendante de la locale Windows, contrairement
  à `typeperf`), logging GPU `nvidia-smi -l 5` avec champs encodeur, gate
  futur −10 ms p95 (aucune décision ce soir).
- **ROI (§9)** : split net — §9.1 ffmpeg (L/K) prêt ce soir, §9.2 Pulsar
  EN ATTENTE avec la procédure de validation exacte pour quand le
  chantier 2 livrera (carte fond −0.3 / texte +0.3 du DRAFT, bornes
  |priorité| ≤ 0,3, log add_roi, QSV refusé = normal).
- **Go / no-go (§10)** : un critère chiffré par mesure (keyframes exactes,
  seuils PSNR/débit/ips/VMAF/latence), avec les valeurs Linux comme
  référence de sens.
- **Rapport attendu (§11)** : liste exhaustive des fichiers de sortie avec
  noms exacts (`logs\`, `metrics\`, `out\`, `results_pc_windows.json`).

## Corrections apportées à la v1 de la check-list (erreurs trouvées en relisant)

1. **Nom de fichier de la sonde #253** : la v1 citait
   `docs/issue-253-latency-study.md` — le fichier est
   `docs/issue-253-nvenc-chain-study.md`. Corrigé (§7).
2. **`PULSAR_NVENC_LOW_LATENCY=1` ne donne pas tune `ll`** : vérifié par
   lecture du stub (main, sha a80a4c5b, lignes ~6335-6352) — `=1` force tune
   **`ull`** (ultra-low-latency), `=0` préserve le profil qualité (aucun
   tune forcé), et **non défini = activé (ull)** par défaut. La v1 laissait
   croire à un tune `ll` côté Pulsar ; le tune `ll` n'existe qu'en ffmpeg
   (§4h/4i). Corrigé (§6c/6d + note).
3. **Preset NVENC par défaut = p5, pas p7** : vérifié dans le stub
   (`presetsForFamily`, ~4974-4984 : défaut `p5` famille, encodeur 31.0+ et
   shims compat `preset2`). La v1 disait "p7 est le défaut" et ne testait
   que p7 : la matrice teste maintenant p5 ll (§4h) et un spawn NVENC
   sans PRESET (§6e) pour vérifier le défaut réel.
4. **Variante B manquante** : la v1 passait de A à H sans B (Take-aware CBR
   sans réserve VBV), alors que B est la référence qui isole l'effet de la
   réserve VBV. Ajoutée (§4b).
5. **NVENC à 6000k vs x264 à 2500k** : comparaison faussée dans la v1.
   Matrice unifiée à 2500k CBR ; 6000k relégué en diagnostic optionnel (§4l).
6. **Mesures qualité vagues** : la v1 donnait des filtres psnr/ssim sans
   stats file ni PSNR après-Take — non reproductibles avec la méthode du
   banc. Remplacées par `measure_quality.ps1` (§5), même méthode que
   `bench_phase1.py`.
7. **Commande keyframes live (§6.5)** : la v1 contenait une ligne
   `Select-String | ForEach-Object` incohérente. Remplacée par un
   comptage d'index propre avec sortie dans `logs\keyframes_<spawn>.txt`.

## Ce qui dépend des autres chantiers

- **Chantier 2 (ROI/IDR) — EN ATTENTE** : la validation ROI côté Pulsar
  (§9.2) exige le hook `obs_encoder_add_roi()` depuis le stub, qui
  n'existe pas aujourd'hui (stub : 0 occurrence de `roi`). Le patch DRAFT
  existe (`bench/take-idr-roi-hook-DRAFT.patch`) mais n'est PAS appliqué et
  ne doit pas l'être tel quel (il appelle `obs_encoder_request_keyframe`,
  API à créer — patch libobs n° 62). La partie ffmpeg (L/K) ne dépend de
  rien et se fait ce soir.
- **Décision Mathias en attente (IDR)** : patch libobs n° 62, recréation
  d'encodeur au Take, détour reconfigure NVENC, ou GOP long + scenecut sans
  forçage. Le §6.5 (ce que le scenecut seul fait déjà) fournit la donnée
  d'entrée de cette décision. Sans décision, aucune IDR forcée au Take
  n'est mesurable ce soir — la check-list le dit explicitement, elle ne
  simule pas un forçage.
- **Test Vision ce soir** : la check-list s'exécute APRÈS le test Vision
  (branche `Anaïs-Recherche-vision-144fps`, e35be22) pour ne pas perturber
  sa mesure ; l'ordre est écrit en tête de check-list (§0 + intro).

## Hors scope (ne pas mesurer ce soir, ne pas annoncer)

- **NVENC AV1** : impossible sur RTX 3070 (Ampere, NVENC 7e gén.,
  H.264/HEVC seulement ; AV1 exige RTX 40 Ada, 8e gén.). Prouvé par
  l'erreur au §2. Mesures NVENC AV1 ailleurs (machine RTX 40 ou VM cloud
  GPU) — pas sur ce PC. **Aucune commande NVENC AV1 dans la check-list.**
- **QSV** : pas d'iGPU Intel sur ce PC (Ryzen 7 3800X) ; ROI QSV
  inatteignable de toute façon (cap non déclaré, `obs-qsv11.c:1299`).
- **Zéro-copie** : mesure seulement (§8). Aucun knob, aucune bascule, aucun
  gain à annoncer ce soir ; surfaces possédées / fences = piste P3, travail
  distinct non fait.
- **VMAF comme décision** : sur ce contenu quasi statique les scores
  saturent ; VMAF est une confirmation comparative entre variantes, pas
  un critère de bascule seul (§10).
- **Preset medium en live 1080p60** : la matrice mesure J à 720p30 ; un
  GO live 1080p60 exigerait une re-mesure à 1080p60 (Linux : 23,6 ips
  à 720p30 — sous 30 ips sur VM, non viable en live sans validation PC).

## Limites connues de ce livrable (à signaler, pas à masquer)

- **`measure_quality.ps1` non exécuté sous Windows ici** : cette VM Linux
  n'a ni PowerShell ni GPU. Le script est écrit avec soin (constructions
  simples, chemins en slashs dans les graphes de filtres, `.Replace()`
  plutôt que regex pour l'échappement du chemin VMAF) et relu, mais pas
  testé. La check-list demande de le lancer une fois sur la variante A
  avant le batch et de signaler toute erreur telle quelle au coordinateur.
- **Commande exacte de la sonde #253 non recopiée** : elle doit être reprise
  telle quelle depuis `docs/issue-253-nvenc-chain-study.md` dans le
  checkout Pulsar ; l'inventer aurait été pire que la déléguer. Le
  protocole (conditions, effectifs, métrique, référence, gates) est en
  revanche exact et complet au §7.
- **Chemin de lancement de `pulsar.exe` non connu ici** : la check-list
  demande de le compléter sur place et de noter la ligne de commande
  exacte utilisée ; aucun chemin deviné.
- **Champs `encoder.stats.*` de nvidia-smi** : `sessionCount`,
  `averageFps`, `averageLatency` sont les champs documentés de
  `--query-gpu` ; si l'un est rejeté sur ce pilote, la check-list dit de
  le retirer et de relancer (les autres champs restent valides).
- **`winget install --id Gyan.FFmpeg`** : paquet connu du dépôt winget
  (build full, libvmaf inclus) ; si winget échoue, fallback téléchargement
  manuel gyan.dev prévu, puis VMAF = absent déclaré.
- **Ordre des spawns et fatigue** : 5 spawns × (100 + 100 Takes) à 1080p60
  ≈ 30 min ; si le temps manque, priorité 6a/6b/6c (stock, Take-aware,
  NVENC live), 6d/6e ensuite — la check-list ne le dit pas explicitement,
  c'est une recommandation de ce rapport, pas une consigne de la check-list.

## Références utilisées (toutes relues pour ce chantier)

- `PHASE1-AVANCEMENT-2026-12-09.md` (tête de branche 3380083e, résultats
  H/I/J/K/L, ROI 11/11, IDR absente) ; `results_phase1.json` (chiffres
  exacts repris au §5.2, y compris L : 1 380,1 kbps / 62,86 / 60,14).
- `PULSAR-ENCODER-INNOVATION.md` (§4.1–4.3, §5, sonde #253 : 73–78 ms
  logiciel, 153–163 ms NVDEC, gate zéro-copie −10 ms p95).
- `vision-144fps/pulsar-encoder-research.md` (§5.4 ROI, §2 bande texte
  réelle Vision, §3.2 contrat de hints).
- `bench/bench_phase1.py` (méthode PSNR par frame + après-Take, crop texte,
  commandes exactes H/I/J/K/L reprises à l'identique au §4).
- `bench/take-idr-roi-hook-DRAFT.patch` (ancres vérifiées, priorités ROI
  du DRAFT : fond −0.3 / texte +0.3, ordre fond puis texte).
- Stub Pulsar relu via gh.py (main, sha a80a4c5b) : `PULSAR_NVENC_LOW_LATENCY`
  ~6335-6352 (ull / défaut activé), `presetsForFamily` ~4974-4984 (défaut
  NVENC p5, QSV TU4, AMF balanced, x264 veryfast), tune x264 zerolatency
  forcé ~6353-6355.
- Modèle VMAF : URLs vérifiées par recherche web (raw.githubusercontent.com/
  Netflix/vmaf/master/model/vmaf_v0.6.1.{json,pkl,pkl.model}).
