# Pulsar — reste à faire

> **Date : 2026-12-12. Tête main vérifiée par API : `ef2f3a08`.**
> **État : Pulsar 16/20 ; Concordia 15/20, Theseus 16/20, Continuum
> 15,5/20.** Mergés dans main : socle Linux (build-linux.sh réel,
> patches-linux 0066–0071, tarball vérifié, RTMP local prouvé),
> trinité Concordia/Theseus/Continuum (rien activé par défaut, plugin
> Continuum inerte sans env), encodeur objectif 2 rebasé/testé
> Linux (GOP Take, ROI, dispatcher IDR défaut off, CTest 14/14).
> Rien déployé ; aucun run CI volontaire.
> **Échéance : live vendredi 15 janvier 2027, 3 000 spectateurs, charge vidéo
> sur Twitch.**
> Docs uniquement — aucun code modifié par ce document. Zéro CI volontaire
> (Lumencast non payé, CI hors service).

Chaque entrée indique quoi, pourquoi, qui bloque (Mathias / PC / décision) et
la preuve ou le rapport de référence. Rien n'est inventé : chaque item vient
des rapports cités ; ce qui est incertain est marqué « à confirmer ».

## Fait — ne plus refaire

### F-01 — Preuve affichage 144 Hz livrée par Jarvis ✅ FAIT

- **Quoi :** Pulsar affiche Programme à 144 Hz ; Vision publie à 144 Hz.
- **Preuve :** PR #307 (`8dfb2d99`, patch libobs 0065, file de présentation
  Program opt-in, latence 2, 3 tampons) et PR #308 (`9554b73c`, FFmpeg épinglé,
  `.secrets.baseline` régénéré, 0 secret réel, SEC-P0-7 propre), mergées en
  main 2026-12-10. Programme 2 × 30 s, **4 320/4 320 présentés /
  rafraîchissements DXGI**, P95 69,5 ms (rafales) / 59,0 ms (continu) ;
  Vision 3 × 10 s, 4 320/4 320 sorties, 0 période manquée, draft 100 enfants.
- **Portée — à ne pas sur-vendre : sortie RVB locale de Programme
  uniquement, pas le flux encodé.** Non couverts : retour DirectShow/NV12,
  lecteur Prism, diffusion encodée, temps de réponse optique de la dalle.
- **Référence :** `~/workspace/obs-refonte-analysis/CODEX-SYNC-2026-12-10.md`.

## Reste à faire — bloqué sur le PC (Jarvis / Codex)

### R-01 — Pack encodeur PC : toujours sans chiffres

- **Quoi :** builds MSVC (fork OBS + stub Pulsar), **100 Takes × 3 modes**
  du dispatcher IDR unifié (`patch62` / `reconfigure` / `off`, keyframes vs
  `frameId` ±1, latence Take p95 ≤ 78 ms), **round-trips ROI vraie scène**
  (Solar puis Prism, un seul émetteur actif à la fois), **VMAF** Windows,
  **ingest Twitch ≥ 10 min** (GOP 10 s hors recommandation Twitch 2 s :
  0 warning / 0 drop, sinon NO-GO live — rester GOP 2 s), zéro-copie en
  mesure seulement.
- **Pourquoi :** tout ce qui pouvait être prouvé sans GPU Windows l'a été
  (Linux : ROI combinée +8,84 dB texte à débit −0,1 %, ROI texte seule
  +4,31 dB à +0,03 %, GOP 10 s + scenecut −9,1 % débit sur compteur et
  M = B sur corpus réel 30 s). Le verdict final tient à une soirée sur le PC.
- **Qui bloque : PC** (Desktop-6DJBJGG, RTX 3070, MSVC, scène live réelle).
  Point d'entrée : `docs/encoder-bench/phase4-validation/pc-pack/run-pc-validation.ps1`
  (jamais exécuté — pas de PowerShell dans la VM).
- **État code : mergé dans main** (`ef2f3a08`, rebase Linux 34/34
  patches, CTest 14/14, banc x264 corpus 30 s reproduit, RTMP local
  GOP 10 s exact) ; pack PC dans
  `docs/encoder-bench/phase4-validation/pc-pack/`. Dispatcher défaut
  `off`, ROI carte défaut opt-in off, GOP défaut 2 s.
- **Références :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md` (§7,
  liste fermée), `~/workspace/obs-refonte-analysis/CODEX-SYNC-2026-12-10.md`
  (« pack encodeur Pulsar : toujours aucun chiffre »).

### R-02 — Patch libobs IDR 0066 : renommé et mergé, build Windows + preuve restants

- **Fait :** le patch IDR (`obs_encoder_request_keyframe()`) est entré
  comme `patches-linux/0066-feat-libobs-encoder-request-keyframe.patch`
  (file `docs/linux-port/NUMEROTATION-PATCHES.md` : 0066 IDR, 0067 ROI
  QSV, 0068 présentation, 0069 smq POSIX, 0070 ROI VAAPI, 0071 audio),
  mergé dans main, compilé et prouvé Linux (encodeur froid refusé
  proprement, RTMP local). Le 0065 Jarvis (présentation Program) est
  inchangé. Reste : build MSVC + preuve 100 Takes sur PC (R-01), et le
  déplacement formel `patches-linux/0066–0071 → patches/` avec entrée
  `docs/LIBOBS-CHANGES.md`.
- **Précision : il n'y a jamais eu de trou de numérotation.** Les patches
  0063 (`0063-add-nvidia-video-denoise-and-comparison.patch`) et 0064
  (`0064-add-nvidia-ar-effects-and-demand-processing.patch`, Nvidia denoise
  + AR effects, ClodoCapeo, 2026-10-10) existent en main, appliqués et
  documentés. Numérotation 0006 → 0065 continue en main.
- **Compteurs :** `patches/` compte 62 patch files (jusqu'à 0065) ;
  la série Linux applique 34 patches dont 0066–0071. Les compteurs
  « 61 » historiques de `patches/README.md` / `docs/LIBOBS-CHANGES.md`
  décrivent la 3.0.0 ; à aligner lors du déplacement formel ci-dessus.
- **Qui bloque : PC** (build MSVC, preuve 100 Takes — R-01).
- **Référence :**
  `~/workspace/pulsar-encoder/LIBOBS-PATCHES-63-64-2026-12-10.md`,
  `~/workspace/obs-refonte-analysis/FIX-TRAITABLE-2026-12-10.md` (§4).

### R-03 — Publier npm (3.0.3), puis aligner Prism — à confirmer

- **Quoi :** Pulsar est en **3.0.3** (fichier `VERSION`, release v3.0.3) ;
  l'état de publication npm 3.0.3 et l'alignement Prism sont **à
  confirmer** (au 2026-12-10 : npm 3.0.2 jamais publiée, Prism épinglait
  `pulsar-bundle-full@3.0.1`). Publier/aligner sur PC (un bump de lockfile seul ne prouve pas
  que l'exécutable embarqué a changé : vérifier le manifeste SHA-256 et la
  version rapportée par le binaire).
- **Qui bloque : PC** (publication + alignement Prism sur le poste).
- **Références :** `~/workspace/obs-refonte-analysis/CODEX-SYNC-2026-12-10.md`
  (« Publier npm Pulsar 3.0.2 : toujours non fait »), README § Version et
  § Risques connus (drift P1).

## Reste à faire — décision de Mathias

### R-04 — Stream key ZabAuth : tranché, implémenté, déploiement en attente

- **Fait :** propriété tranchée (ZabAuth), endpoint stream-key implémenté
  et prouvé contre le réel (29/29 E2E, RTMPS TLSv1.3 après rotation),
  trinité mergée dans main. **Reste : Go merge/déploiement ZabAuth +
  KEK avant déploiement (Go séparé), provision vraie clé, refresh token
  Theseus (≤ 1 h).** Historique de la décision : propriété de
  Position documentée dans la Trinité : Theseus possède la stream key et
  exécute une seule fois le handshake/publish RTMPS ; les producteurs ne
  doivent jamais recevoir les stream keys (« les stream keys deviennent un
  actif critique de Theseus »). Côté switch, la décision appartient déjà à
  Orion (`scene-intent` : `take-on-air` / `prepare-preview`), Pulsar
  exécute — voir `docs/architecture/switch-authority.md`.
- **Qui bloque : Mathias** (Go déploiement + KEK).
- **Références :** `docs/trinity/theseus.md`,
  `~/workspace/obs-refonte-analysis/FIX-TRAITABLE-2026-12-10.md`
  (hors scope : « décision stream key Trinité »).

### R-05 — Décisions opérateur après les preuves PC (mode IDR, ROI, obs-websocket)

- **Quoi :** choisir le **mode IDR par défaut pour le live** (`off` /
  `reconfigure` / `patch62`) — `off` par défaut aujourd'hui ; la voie 3 ne
  s'active en live que si ses 10 critères PC passent (un seul échec =
  abandon, retour voie 0) ; la voie 1 (patch 62) est la solution de fond,
  GO avant le live seulement si build + 100 Takes passent sans retarder la
  préparation. Choisir la **carte ROI par défaut** pour le 15 janvier
  (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`, opt-in, bande du banc Phase 1) —
  par défaut off, à activer seulement après test séparé sur vraie scène.
  **Fournir URL + mot de passe obs-websocket à Solar** (l'émetteur Solar en
  a besoin pour se connecter ; non tranché). Confirmer : émetteur sur la
  lane Program seulement en v1 ; un seul émetteur actif à la fois
  (Solar OU Prism, jamais les deux).
- **Qui bloque : Mathias** (décisions, après les preuves PC du R-01).
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§10, décisions 1–7 ; §7.3).

## Reste à faire — faisable sans PC (non fait)

### R-06 — `GO-LIVE-15-JANVIER.md` : bandeau d'état ajouté 2026-12-12, critères inchangés

- **Quoi :** le document go-live est périmé sur au moins 5 points :
  scenecut « NON aligné » (renversé : M = B sur coupes franches), VBV
  « à re-considérer » (abandonné Phase 5), ROI Solar « +3 à +5 dB attendus,
  resolveChangedRects non écrite, câblage non appliqué » (écrite et câblée,
  +8,84 dB mesurés Linux), ROI Prism « fond seul » (textes déclarés depuis
  Phase 5), QSV tête `cfd72892` et patch 62 sans dispatcher unifié. Les
  critères go/no-go du GO-LIVE restent valables.
- **Qui bloque :** personne. Le document vit dans ce repo
  (`docs/encoder-bench/GO-LIVE-15-JANVIER.md`) ; son bandeau 2026-12-12
  reflète le merge encodeur, les critères go/no-go restent valables et
  attendent les chiffres PC (R-01).
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§8 #1, §9 D11).

### R-07 — Fusion GOP 10 × dispatcher unifié ✅ FAIT (mergé)

- **Fait :** fusion finale rebasée sur main Linux et mergée
  (`ef2f3a08`) : GOP10 12/12, ROI 11/11, harnais dispatcher 26/26,
  CTest 14/14, RTMP local keyframes 0,021 s / 10,021 s (GOP 10 s
  exact). Détail : `docs/encoder-bench/REBASE-LINUX-2026-12-11.md`.
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§8 #3, §9 D20).

### R-08 — Exposer `aq-mode 3` comme knob Pulsar

- **Quoi :** `PULSAR_VIDEO_AQ_MODE`, même pattern que les knobs existants,
  + vérification statique. Gain mesuré +2,31 dB texte / +12,6 % bits à
  CBR 6000k (recherche initiale) — **renversé sur contenu réel** : aq-mode 3
  perd le texte 10/10 paires (−2,08 à −2,86 dB), abandonné pour le live.
  Ne pas activer sans nouvelle mesure.
- **Qui bloque :** personne — code stub seul, jamais implémenté ni exposé.
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§8 #5) ; mémoire : aq-mode 3 renversé sur contenu réel.

### R-09 — Corriger `model_path=` → `model=path=` dans les scripts PC

- **Quoi :** ffmpeg 7.0.2 Linux rejette `model_path=` (`Option not found`) ;
  l'option valide sur ce build est `model=path=…`. Corriger dans
  `measure_quality.ps1` (et `run-pc-validation.ps1` si concerné), à valider
  sur le PC avant la matrice VMAF (§7.4 du R-01).
- **Qui bloque :** validation sur le PC (édition faisable sans PC).
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§8 #6, §7.4).

### R-10 — AV1 logiciel re-tourné sur le corpus 30 s (VOD seulement)

- **Quoi :** remplacer la borne 1 s par une mesure 30 s (SVT-AV1 / libaom
  screen-content). Verdict VOD inchangé en attendant : libaom
  screen-content lag 25, CRF 32 (v2 : 199 kbps / texte 53,23 dB, VMAF
  99,58 ; v3 : 1 885,6 kbps — marges à citer par corpus) ; lag 20
  alternative équivalente ; ne jamais descendre à lag 15 ou moins quand le
  texte compte. Budget VOD fond dur ~1,5–2,3 Mbps à 720p30.
- **Qui bloque :** personne — lent (3–6 fps) mais faisable en VM ; ne change
  rien au live.
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§8 #4, §5.9, Phase 10).

## Long terme — pas pour le live du 15 janvier

### R-11 — NVENC AV1 impossible sur RTX 3070

- **Quoi :** NVENC AV1 matériel exige RTX 40 (Ada, NVENC 8e gén.) ou
  Blackwell RTX 50. La RTX 3070 (Ampere) ne fait que H.264/HEVC ; aucun
  pilote ne peut l'ajouter. Projet compatibilité matériel long terme :
  NVENC AV1 preset p7, tune hq, `-cq 30`, 10-bit, repli H.264 obligatoire
  (ingest AV1 Twitch en déploiement progressif) ; alternative QSV AV1
  (Arc / Core Ultra). **Aucune commande NVENC AV1 dans aucun pack PC** —
  seule la preuve d'absence.
- **Qui bloque :** matériel (pas une décision à prendre avant le live).
- **Référence :** `~/workspace/pulsar-encoder/SYNTHESE-OBJECTIF-2.md`
  (§0, §5.9).

## Abandons actés (ne pas rouvrir sans nouvelle mesure)

- **Réserve VBV 4000k :** abandonnée (aucun effet sur contenu réel,
  Phase 5). À re-mesurer seulement si une IDR affamée se mesure sur le PC.
- **Preset medium comme levier de débit :** gain évaporé (−1,3 % sur
  contenu réel, 13,8 ips) — candidat record/VOD seulement.
- **Recréation d'encodeur au Take (voie 2) :** rejetée pour le live
  (swap à chaud impossible, secondes de blackout).
- **aq-mode 3 :** abandonné pour le live (voir R-08).
- **ROI QSV v1 :** entré comme `patches-linux/0067-fix-obs-qsv11-roi-cap-v1.patch`
  (renommé 0066→0067, hunks octet-identiques), mergé, `obs-qsv11.so`
  construit, 8/8 infos déclarent le cap ; preuve runtime après le live
  sur machine Intel, PC sans QSV.

## Hors scope Pulsar (rappel, ne pas traiter ici)

- **WI-04 Blue** (fidélité vs référence) : toujours sans chiffres — c'est
  Blue, pas Pulsar.
- **Identifiants obs-websocket pour Solar** : en attente (voir R-05).
- Trinité : implémentée, prouvée et mergée (voir en-tête) ; restent
  licence NDI Vizrt (Mathias), KEK ZabAuth (R-04), refresh token
  Theseus, matériel SDI/PTP/NIC, GPU Linux, preuves PC Windows.
- Linux : job CI `linux-native` bloqué 403 scope workflows (diff dans
  `docs/linux-port/pipeline-linux-native.patch`), tarball non signé,
  `.deb`/AppImage non faits.

## Historique de ce document

- **2026-12-12 :** revue phase 3 — état mergé (Linux, trinité,
  encodeur), notes 16/15/16/15,5, restes ouverts ci-dessus.
- **2026-12-10 19:35 CET :** création, ordre de Mathias (docs sur main).
  Sources : `CODEX-SYNC-2026-12-10.md`,
  `FIX-TRAITABLE-2026-12-10.md`, `LIBOBS-PATCHES-63-64-2026-12-10.md`,
  `SYNTHESE-OBJECTIF-2.md` (Phases 0–5 + 10). Tête main `9554b73c`.
