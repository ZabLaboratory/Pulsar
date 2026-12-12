# Pulsar objectif 2 — Document de décision go-live, 15 janvier 2027

**Date :** 2026-12-09 (mise à jour Phase 6 ; bandeau d'état 2026-12-12)
**Statut :** document de décision. **Depuis : encodeur rebasé/testé
Linux/mergé dans main (`ef2f3a08`), dispatcher IDR défaut `off`, ROI
carte défaut opt-in off, GOP défaut 2 s — rien activé, rien déployé.
Les critères go/no-go ci-dessous restent la règle ; ils attendent les
chiffres PC (MSVC, reconfigure NVENC, 100 Takes, VMAF, Twitch GOP 10).
Voir `REBASE-LINUX-2026-12-11.md`.**
**Live :** vendredi 15 janvier 2027, 3 000 spectateurs, charge vidéo sur Twitch, ingest H.264 CBR.
**PC live :** Desktop-6DJBJGG, RTX 3070 (Ampere, NVENC 7e gén. : H.264/HEVC seulement).
**Règle de lecture :** tout ce qui n'est pas prouvé sur Windows reste **non prouvé**. Aucun chiffre de ce
document n'est une mesure Windows — les mesures citées sont Linux (VM sans GPU) ou des vérifications
statiques. La preuve Windows attend le pack Phase 4 (`~/workspace/pulsar-encoder/pc-pack/`,
branche d'intégration `Anaïs-Recherche-pulsar-encoder-validation`, tête `80284309`).
**Main Pulsar :** `66bff3f3` à la rédaction ; `ef2f3a08` au 2026-12-12 (encodeur mergé). Zéro run CI volontaire.
**NVENC AV1 :** hors scope live — projet compatibilité matériel long terme (décision Mathias 2026-12-09).
La RTX 3070 ne peut pas encoder AV1.
**Phase 6 :** mise à jour avec les mesures Phase 5 (corpus 30 s v2 + VMAF, dispatcher IDR unifié,
émetteurs ROI Solar/Prism câblés, patch QSV 0066). 10 des 12 décisions §6 tranchées sur mesures ;
2 restent à Mathias (§6.2). Détail des motifs : `~/workspace/pulsar-encoder/phase6/go-live-v2.md`.

## 1. État des lieux — ce qui est prouvé, ce qui ne l'est pas

| Fait | Statut |
|---|---|
| GOP 10 s + scenecut : −9,1 % débit (1 157,3 vs 1 273 kbps, variante M) | Prouvé Linux (banc Phase 2, corpus compteur) — **gain évaporé sur corpus réel : −0,84 %** (2 515,8 vs 2 537,2 kbps, Phase 5) |
| GOP 10 s : alignement IDR sur les Takes | **PROUVÉ sur coupes franches** (corpus 30 s v2, Phase 5) : keyframes `0, 300, 600`, métriques identiques à B à 2 décimales (M = B). La conclusion Phase 2 « aucun seuil n'alignera les IDR » était un artefact du corpus quasi statique (Takes ~2 % pixels sous seuil). Scenecut muet sur contenu Vision-like quasi statique = résultat attendu, pas un échec |
| Piège `applyX264Defaults` (keyint 2 codé en dur en repli) | Prouvé, correctif écrit (branche `pulsar-gop10`, tête `31f63b67`, vérificateur 12/12) — **patch non appliqué au stub dans la branche** : le stub y est octet-identique à main, à appliquer sur le PC avant tout build |
| Voie 3 reconfigure NVENC : IDR 0–1 frame | Estimé par lecture du code libobs, **jamais mesuré** ; harnais g++ OK, vérificateur 16/16 ; compilation MSVC impossible ici. **Rôle redéfini Phase 6 : garantie, pas voie principale** — M = B, l'IDR forcée ne reste utile que comme garantie sur les Takes sans coupe franche |
| Voie 1 patch libobs 62 : IDR exacte au Take | Patch écrit (fichier `0065`, **v2 Phase 5** : `#define OBS_ENCODER_REQUEST_KEYFRAME 1` dans `libobs/obs.h`, +6 lignes — lève le blocage « hook incompilable contre libobs stock »), `git apply` OK, vérificateur 30/30, harnais C11 11/11 ; **jamais compilé** ; risque de build ouvert : `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans les en-têtes du SDK NVENC vendu (absents du repo) |
| Dispatcher IDR unifié (Phase 5) | **Conflit patch62 × reconfigure résolu** : branche `Anaïs-Recherche-pulsar-idr-unified`, tête `c2a26c17`, `check_idr_unified.py` **30/30** (30/30 contrôle négatif main), harnais g++ **28/28** (fork) / **27/27** (stock). Un seul site d'appel, `PULSAR_TAKE_IDR_MODE=patch62\|reconfigure\|off` (défaut `off`), alias `PULSAR_TAKE_IDR_RECONFIGURE=1` conservé, **une seule IDR par Take par construction** (garde-fou atomique `takeIdrServedFrameId`) |
| ROI Solar : +3 à +5 dB texte attendus | **DÉPASSÉ ET MESURÉ sur corpus réel (Phase 5) : variante K texte +8,84 dB vs B à débit −0,1 %, VMAF 97,43 (meilleure)** ; L (texte seul) +4,31 dB à débit +0,03 %. Émetteur câblé dans `NativeLsdpRuntime`, `resolveChangedRects` écrite (Solar `6cc11ca0`, tests 611/611, couverture 100/100/100 sur mes fichiers) — **reste la preuve vraie scène sur le PC** |
| ROI Prism : fond seul | Mesuré −2,6 dB texte / −29 % bits en CRF sur corpus compteur (pas sur vraie scène, pas en CBR live) ; typecheck tsc 0 erreur, vitest non exécuté. **Phase 5 : `textRegions` déclarées + interlock un-seul-émetteur** (Prism `5b5d9e40`, harnais 18/18) — Prism peut désormais émettre fond + textes déclarés, régions statiques à placer avec soin |
| ROI QSV v1 | Fonctionne déjà sans patch (cap déclaré au pin `bd73b922`) ; patch **0066** (63e fichier) prêt, vérifié **8/8** pristine et patché (branche `ece1fc2f`) ; **non applicable sur ce PC** (Ryzen 7 3800X, pas d'iGPU Intel, pas de QSV) — **pas un prérequis live (décision tranchée Phase 6)** |
| Réserve VBV 4000k (variante H, Phase 1) | **ABANDONNÉE Phase 6, retirée du document** : sur corpus réel H ≈ B (−0,04 dB après Take, débit 2 503,1 vs 2 515,8 kbps) — aucun effet. La variante H reste dans le tableau §2.4 comme mesure historique, pas comme voie |
| Latence Take p95 ≤ 78 ms | Référence sonde #253 : 73–78 ms ; **jamais re-mesurée avec les voies activées** |
| VMAF | **Installé et mesuré ici (Phase 5)** : ffmpeg statique 7.0.2 + modèle `vmaf_v0.6.1.json`, 7 variantes, script `phase5/measure_vmaf.py`. **Piège levé :** `model_path=` rejeté par ffmpeg 7.0.2 (`Option not found`) ; l'option valide est `model=path=…` — `measure_quality.ps1` du pack PC corrigé Phase 6 (`model=path=`). VMAF 720p = comparatif entre variantes seulement (modèle calibré 1080p) |
| Ingest Twitch sous GOP 10 s | **Jamais testé** ; GOP 10 s hors recommandation Twitch (2 s) |
| Zéro-copie D3D11 | Mesure seulement, aucun knob, aucune décision — gate futur : −10 ms p95 minimum |
| Voie 2 (recréation d'encodeur au Take) | **Rejetée pour le live** : secondes de blackout, RTMP reconnect, split record, replay vidé |

**Conséquence directe :** le soir du live, aucune voie n'est activable « parce que le rapport le dit ».
Chaque voie s'active sur ses critères chiffrés (§3), mesurés sur le PC, sinon elle reste éteinte et le
filet prend le relais (§4).

## 2. Matrice des voies

### 2.1 IDR au Take

| Voie | Ce qu'elle fait | Branche / tête | Coût live | Latence IDR | Risque |
|---|---|---|---|---|---|
| **0 — GOP 10 s + scenecut (filet, RECOMMANDÉE Phase 6)** | `PULSAR_VIDEO_KEYINT_SEC=10` ; GOP 600 frames @60 ips ; scenecut x264 seuil 40 (implicite, sans knob). **Sur coupes franches, les IDR tombent exactement aux Takes (M = B, keyframes 0, 300, 600, corpus v2)** | `Anaïs-Recherche-pulsar-gop10` / `31f63b67` | 1 env, rollback 1 respawn | — (alignement par scenecut, pas forcé) | Twitch GOP 10 s non testé ; sinon faible. Gain débit réel −0,84 % seulement — ne pas activer pour le débit, activer pour l'alignement IDR gratuit |
| **3 — Reconfigure NVENC (garantie)** | Au Take commité, `obs_encoder_update()` settings vides → libobs défère → `nvenc_update()` reconfigure `resetEncoder=1` + `forceIDR=1` ; IDR 0–1 frame, sans patch libobs, sans arrêter les sorties. **Désormais via le dispatcher unifié : `PULSAR_TAKE_IDR_MODE=reconfigure`** (alias `PULSAR_TAKE_IDR_RECONFIGURE=1` conservé) | `Anaïs-Recherche-pulsar-idr-unified` / `c2a26c17` (remplace `Anaïs-Recherche-pulsar-idr-reconfigure` / `76a5b88c`) | Stub ~95 lignes, 0 libobs | 0–1 frame (0–17 ms @60 fps) + reconfigure | Détour sur comportement NVENC non documenté comme API ; risques E1–E5 (références/frames en vol, VBV réinitialisé ⇒ IDR affamée possible, resets répétés, course ⇒ glissement d'une frame, échec silencieux driver) — inexistants quand désarmé |
| **1 — Patch libobs 62 (fond)** | Nouvelle API publique `obs_encoder_request_keyframe()` + callback `request_keyframe` en fin de `struct obs_encoder_info` (append-only, ABI prouvée) ; câblage x264 (`pic.b_keyframe = 1`, consommation unique) et NVENC (`NV_ENC_PIC_FLAG_FORCEIDR`, unique funnel) ; **patch 0065 v2** (`#define OBS_ENCODER_REQUEST_KEYFRAME 1` dans `libobs/obs.h`) ; hook via le dispatcher unifié (`PULSAR_TAKE_IDR_MODE=patch62`) | `Anaïs-Recherche-pulsar-idr-unified` / `c2a26c17` (patch 0065 v2 ; branche d'origine `Anaïs-Recherche-pulsar-idr-patch62` / `2e854151`, patch v1) | 62e patch fork, ~30 min/rebase sans conflit, 2–4 h avec conflit | 0–1 frame | Build SDK NVENC à lever ; runtime faible (sans appel, encode inchangé) |

**Conflit d'ancre résolu (Phase 5) :** le dispatcher unifié (`c2a26c17`) remplace les deux anciens
blocs à l'ancre `@@ -6030` par un seul site d'appel ; la voie 1 n'est plus exclue de l'intégration
pour conflit d'ancre. Elle reste **en réserve** pour deux motifs mesurés : build MSVC jamais prouvé
(`NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre) et redondance IDR — une seule IDR par Take par
construction (garde-fou atomique), les deux mécanismes ne cohabitent pas. **La voie 1 ne doit pas
retarder le live : la voie 0 tient le 15 janvier sans elle (M = B).**

**Voie 2 — recréation : rejetée pour le live** (voir §1). Réservée au démarrage / entre deux lives.

### 2.2 ROI / hints de scène

| Voie | Ce qu'elle fait | Branches / têtes | Gain mesuré (corpus v2) | Risque |
|---|---|---|---|---|
| **ROI Solar (principale)** | Émetteur Solar `src/engine/scene-hints-emitter.ts` : `buildSceneHint()` pur (fond plein cadre −0,1 + max 15 changées à +0,1, tri par aire, max 16 régions, côtés ≥ 16 px), `CallVendorRequest` op 9 obs-websocket v5, heartbeat 250 ms pour TTL Pulsar 500 ms, fail-open total ; **`resolveChangedRects` ÉCRITE Phase 5** (`src/engine/scene-hints-resolver.ts` : marche LSML, classification texte = nœud texte ou bbox texte dominante > 50 %, sinon background, déduplication et bornage au viewport, fail-open strict : ancêtre plaçable sinon rien) ; **câblage appliqué** dans `NativeLsdpRuntime` (chemins scalaire + complet, `cut: isSceneCut(rendering)`, gate opt-in `MountOptions.sceneHints`) ; côté Pulsar vendor `pulsar:SetSceneHints` + `obs_encoder_add_roi()` / `clear_roi()` à chaque Take | Pulsar `Anaïs-Recherche-pulsar-roi-solar` / `ad18b4b7` ; Solar `Anaïs-Recherche-pulsar-roi-solar` / **`6cc11ca0`** (était `f0b93b9d`) | **K texte +8,84 dB vs B, débit −0,1 %, VMAF 97,43** (meilleure des 7 variantes) ; L texte seul +4,31 dB, débit +0,03 %. Réserve : K a le VMAF min le plus bas (90,82, fond affamé) | ROI mal placée si rects faux — désormais couverte par `resolveChangedRects` testée (36/36 résolveur, 611/611 suite) ; reste la preuve vraie scène PC. Fail-open des deux côtés, pire cas = absence de gain |
| **ROI Prism (filet)** | Émetteur Prism `pulsar-scene-hints.ts` : émet `SetSceneHints` après chaque Take vérifié, `frame_id` exact du `TakeCommitted`, gate `PRISM_SCENE_HINTS_EMIT=1` défaut off ; fond plein cadre (−0,1) **+ désormais `textRegions` déclarées** (env `PRISM_SCENE_HINTS_TEXT_REGIONS`, JSON `[{top,bottom,left,right}]`, 15 max, côtés ≥ 16 px, classe forcée `text`, priorité forcée +0,1, entrée invalide droppée seule) ; **interlock un-seul-émetteur** `PRISM_SCENE_HINTS_SOLAR_ACTIVE=1` → zéro appel obs-ws | Pulsar `Anaïs-Recherche-pulsar-roi-prism` / `dc6483d7` ; Prism `Anaïs-Recherche-pulsar-roi-prism` / **`5b5d9e40`** (était `3ed6d9aa`) | Débit en baisse, PSNR texte en légère baisse (−2,6 dB mesuré en CRF sur corpus compteur) pour le fond seul ; avec `textRegions` : `applied_regions: 2` attendu (vs 1 sans) — **preuve vraie scène non faite**, régions déclarées statiques : une région mal placée boosterait la mauvaise zone | Ne pas vendre la variante Prism comme le gain +8,84 dB : ce gain exige l'émetteur Solar (rects réels du document) |

**Règle v1, sans exception : un seul émetteur actif à la fois.** Solar OU Prism, jamais les deux
(deux cartes concurrentes, `clear_roi` à chaque Take → résultats invalides). Le pack PC teste
Solar d'abord, puis Prism après arrêt complet de l'émetteur Solar. L'interlock Prism
(`PRISM_SCENE_HINTS_SOLAR_ACTIVE=1`) fait respecter cette règle côté Prism.

**Carte ROI par défaut** (opt-in, défaut off) : `PULSAR_SCENE_HINTS_DEFAULT_MAP=1` —
priorités libobs texte **+0,1** / fond **−0,1** (qoffset ffmpeg texte −0,1 / fond +0,1, signe
opposé, piège documenté). **Décision Phase 6 : off par défaut, activation seulement après test
séparé sur vraie scène** (§6) — la carte n'a pas été re-mesurée sur le corpus v2 et la ROI texte
seule L (+4,31 dB, +0,03 % débit) rend inutile un pis-aller non validé.

### 2.3 Autres

| Voie | Statut live |
|---|---|
| **Cap ROI QSV v1** (`Anaïs-Recherche-pulsar-roi-qsv` / **`ece1fc2f`**, patch `0066-fix-obs-qsv11-roi-cap-v1.patch`, 63e fichier) | Rien à faire pour le live : v2 déclare déjà le cap, le PC n'a pas de QSV. **Décision tranchée Phase 6 : pas un prérequis live** ; fermeture propre après le live, sur machine Intel (build fork au pin + 0066, preuve `add_roi` accepté sur v1). Numérotation tranchée : IDR = 62e patch (fichier `0065`), QSV = 63e (fichier `0066`) |
| **Preset medium (variante J, Phase 1)** | Meilleur qualité/débit sur corpus compteur (−16 % vs A, texte 58,53 dB) mais **gain évaporé sur corpus réel : −1,3 % débit, +0,11 dB, 13,8 ips sur la VM** : NO-GO live, candidat record/VOD seulement, sauf ips ≥ 60 mesurés sur le PC |

### 2.4 Références de mesure — corpus 30 s v2 (Phase 5, remplace le tableau corpus compteur)

Corpus : 1280×720 @30 fps, 900 frames, 2 Takes (frames 300 et 600). Mouvement mesuré :
**5,18 % de pixels changés** en moyenne, **88,7 % / 88,8 % aux Takes** (contre ~2,5 % / ~2 %
sur le corpus compteur). Sources : fond « jeu » synthétique, caméra PiP 320×180 synthétique
(stand-in), **overlay compteur Vision RÉEL** (bande 750×125 extraite des 60 vraies frames
`frames-60`, compteur 0001→0060). Encodes x264 CBR 2500k. PSNR 36,7–37,3 dB / SSIM 0,923 :
le contenu réel est ~20 dB plus dur que le corpus compteur saturé (56–63 dB / 0,9997).
**Comparer le sens, pas les chiffres absolus** (Linux, VM sans GPU).

| Variante | Débit | PSNR / texte | VMAF | Keyframes |
|---|---|---|---|---|
| A stock | 2 537,2 kbps | 36,89 / 35,53 | 96,85 | toutes les 60 |
| B Take-aware (IDR forcée, réf.) | 2 515,8 kbps | 36,70 / 34,67 | 96,55 | 0, 300, 600 |
| M GOP 10 s + sc40 | **2 515,8 kbps (−0,84 % vs A)** | 36,70 / 34,67 | 96,55 | **0, 300, 600** |
| H Take + VBV 4000k | 2 503,1 kbps | 36,70 / 34,66 | 96,48 | 0, 300, 600 |
| J H + preset medium | 2 503,9 kbps | 37,00 / 35,04 | 97,11 | 0, 300, 600 |
| K ROI combinée | 2 513,3 kbps | 37,28 / **43,51** | **97,43** | 0, 300, 600 |
| L ROI texte seule | 2 516,6 kbps | 37,13 / 38,98 | 97,23 | 0, 300, 600 |

M = B à 2 décimales près : **le scenecut met les IDR exactement aux Takes sur des coupes
franches** ; l'IDR forcée ne reste utile que comme garantie. B vs A : −0,84 % débit seulement
(contre −6,3 % sur le corpus compteur) ; VMAF B −0,30 vs A en global, mais +0,25/+0,42 juste
après les Takes. H ≈ B (−0,04 dB après Take) : **la réserve VBV 4000k n'a aucun effet sur
corpus réel → abandonnée**. J : gain évaporé (−1,3 % débit, +0,11 dB), 13,8 ips → NO-GO live.
K vs B : **texte +8,84 dB à débit −0,1 %, meilleure VMAF** ; L quasi gratuit (+4,31 dB texte,
débit +0,03 %). Réserve K : VMAF min le plus bas (90,82, fond affamé). K vs L : les deux ROI
honorées dans ce build (K texte +4,53 dB vs L, global +0,15 dB) ; la ROI texte est une
**redistribution**, pas une économie.

## 3. Critères go / no-go mesurables par voie

Tous mesurés sur le PC (Desktop-6DJBJGG, RTX 3070), sur vraie scène (jeu + caméra + overlay
texte, 2 Takes minimum), avec le pack Phase 4 (`run-pc-validation.ps1`, `probe_keyframes.ps1`,
`measure_quality.ps1`). **Un seul critère obligatoire en échec = voie abandonnée pour le live,
retour au filet.** Les verdicts s'écrivent dans `logs\verdicts.json` et dans
`RESULTS-PC-2026-12-09.md` (modèle `RESULTS-TEMPLATE.md`).

### 3.1 Voie 0 — GOP 10 s (filet, RECOMMANDÉE)

- Spawn x264 `PULSAR_VIDEO_KEYINT_SEC=10` : log x264 `keyint: 600` (@60 ips) / `keyint: 300`
  (@30 ips). Si `keyint: 120` → env non pris → NO-GO, investiguer, ne pas moyenner.
- Keyframes sur vraie scène : **`[0, 300, 600]`-type sur coupes franches** (IDR aux Takes,
  attendu depuis M = B) ; `[0]` seul sur contenu Vision-like quasi statique (scenecut muet =
  **résultat attendu, pas un échec**).
- Preuve du correctif repli : spawn famille GPU indisponible + `KEYINT_SEC=10` → log
  `x264 fallback: keyint_sec=10` ET `keyint: 600` (au lieu de 120 sans correctif).
- Débit ≈ −0,84 % vs GOP 2 s sur même scène (corpus v2 : 2 515,8 vs 2 537,2 kbps) —
  le gain débit n'est plus l'argument, l'alignement IDR gratuit l'est.
- **Ingest Twitch sous GOP 10 s ≥ 10 min : 0 warning / 0 drop côté ingest, sinon NO-GO live —
  rester GOP 2 s** (le GOP 10 s est hors recommandation Twitch 2 s ; le gain −0,84 % ne vaut
  pas un risque d'ingest — décision tranchée Phase 6).
- Latence Take p95 ≤ 78 ms (réf. 73–78 ms ; gain < 10 ms = bruit ; p95 > 78 ms = régression).

### 3.2 Voie 3 — reconfigure NVENC, via dispatcher unifié (10 critères, tous obligatoires sauf 8/9 si non applicables)

1. Build MSVC OK (stub unifié `c2a26c17`).
2. Log boot `[pulsar-take-idr] take IDR mode=reconfigure ...` (le log de mode remplace
   l'ancien log `reconfigure detour ARMED`).
3. **100 Takes : keyframes aux `frameId` des Takes, tolérance ±1 (idéal ±0)** — comptage par
   `probe_keyframes.ps1`.
4. **0 frame perdue / Take** (compteur encodeur + sortie).
5. Durée reconfigure < 5 ms (estimée, log autour de l'appel).
6. PSNR 10 frames après Take ≥ variante B ; débit instantané à l'IDR ≤ maxrate.
7. Takes rapprochés (toutes les 2 s) : PSNR global vs GOP 10 s sans reconfigure
   (pas de dégradation > 0,5 dB).
8. CQP : no-op vérifié — aucune keyframe forcée, log `skipped (CQP)`.
9. x264 : no-op vérifié — log `skipped (encoder is not NVENC)`.
10. **Latence Take p95 ≤ 78 ms** (réf. 73–78 ms).
11. **Mode `patch62` sur libobs stock : warning au boot + no-op sans crash** (garantie du
    patch 0065 v2 — le stub compile contre stock dans tous les modes).

**Si un seul critère échoue : détour ABANDONNÉ, retour voie 0.** La voie 3 est une garantie,
pas une obligation : si M = B se confirme sur vraie scène, le live tient sans elle.

Pièges à ne pas confondre pendant la mesure : `PULSAR_NVENC_LOW_LATENCY=1` force tune
**`ull`**, pas `ll` ; preset NVENC par défaut **p5**, pas p7. Le spawn de validation est
p5/ull (défaut réel).

### 3.3 Voie 1 — patch libobs 62 (v2, via dispatcher unifié)

1. `0065-feat-libobs-encoder-request-keyframe.patch` **v2** copié dans `patches/`, `git am`
   rejoue les 62 patches sans conflit ; entrée `LIBOBS-CHANGES-0065-entry.md` collée
   (compteurs 61→62).
2. `build-win.ps1` (éventuellement `-RefreshPatches`) : 0 erreur, **`NV_ENC_PIC_FLAG_FORCEIDR`
   résout dans le SDK NVENC vendu** — si le build échoue là-dessus, STOP, noter l'erreur
   exacte, prévenir le coordinateur (pas de contournement dans le patch).
3. **100 Takes par encodeur** (x264, NVENC H.264, NVENC HEVC) : keyframes vs `frameId` ±1,
   idéal ±0. QSV → `false` + log sans crash (non applicable sur ce PC : pas de QSV).
4. Débit/PSNR vs variante B (IDR affamée attendue ; **la réserve VBV 4000k n'existe plus
   comme mitigation — abandonnée Phase 6**).
5. Latence Take p95 ≤ 78 ms, 1080p60 sans régression.
6. Test ABI : module stock (struct courte) face à la libobs patchée → enregistrement normal,
   `request_keyframe` NULL (pas de refus, pas de lecture hors bornes).
7. **Une seule IDR par Take** : double commit / double dispatch = no-op (garde-fou atomique
   `takeIdrServedFrameId`, vérifié 30/30).

**Si build ou mesures échouent : abandon pour le live, retour voie 0.** La voie 1 ne doit pas
retarder le live ; elle peut attendre une session dédiée après le 15 janvier (décision tranchée
Phase 6 : GO comme solution de fond après le live si la voie 3 tient le 15 janvier).

### 3.4 ROI Solar

- Préalables : `npm test` + `typecheck` + `lint` verts dans le repo Solar (branche Solar
  **`6cc11ca0`** — câblage émetteur appliqué, `resolveChangedRects` écrite ; **le lint complet
  échouera sur 1 erreur pré-existante `bench.mjs:49`, reproduite sur main pristine, hors
  périmètre** ; attendre 611/611 (flake `native-state` non reproduit en Phase 6, 26/26 isolé).
- Round-trip : hint nominal → `{"accepted": true, "applied_regions": 2, "reason": "ok"}`,
  log `[pulsar-scene-hints] applied=2/2 frame_id=...`, snapshot `valid=true, applied_regions=2`.
- Rejets fail-open 2a–2k (cf. `PC-WINDOWS-CHECKLIST-ROI.md`) : `accepted=false`,
  `applied_regions=0`, encodeur strictement inchangé, puis renvoi nominal accepté.
- TTL 500 ms : hint expiré après 600 ms sans envoi → `expired=1`, Take n'applique rien.
- **Preuve A/B vraie scène (x264 ET NVENC H.264, 30 s min, mêmes Takes) : attendu PSNR texte
  +3 à +5 dB, débit +10 à +16 %, global pas plus de −3 dB — ces bornes sont celles du corpus
  compteur ; sur corpus réel la ROI fait mieux (K +8,84 dB texte, débit −0,1 %, VMAF 97,43).
  Valider sur vraie scène que le sens se confirme, chiffres absolus non comparables.**
- `clear_roi` à chaque Take : ancienne carte ne survit pas (PSNR fond après Take identique
  au sans-hint ±0,2 dB).
- Carte par défaut (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`) : à tester séparément ; noter si la
  bande par défaut correspond à la scène réelle ou alloue des bits au mauvais endroit.
  **Par défaut : off (décision tranchée Phase 6).**
- Latence Take p95 ≤ 78 ms avec l'émetteur actif.
- **Identifiants obs-websocket (URL + mot de passe) à fournir à Solar avant le round-trip —
  décision restante à Mathias (§6.2).**

### 3.5 ROI Prism

- Préalables : build Prism (Electron), `npm run typecheck` et
  `vitest run src/main/runtime/pulsar/_test/pulsar-scene-hints.test.ts` verts.
- Gate off : 2 Takes, **aucun** appel `SetSceneHints`, p95 inchangé (73–78 ms).
- Gate on (`PRISM_SCENE_HINTS_EMIT=1`) : journal `prism.antenna` « Hints de scène émis »,
  `accepted=true, appliedRegions=1, reason=ok, frameId` = frame du TakeCommitted
  (**`appliedRegions=2` si `textRegions` déclarées**) ;
  log Pulsar `[pulsar-scene-hints] applied=1/1` (ou `2/2`) ; snapshot `valid=true, applied_regions=1`
  (ou 2) ; un seul `GetVideoSettings` par runtime (cache viewport).
- **Interlock : `PRISM_SCENE_HINTS_SOLAR_ACTIVE=1` → zéro appel obs-ws, raison
  `solar emitter active`** (vérifié harnais 18/18).
- **Preuve A/B fond seul (x264 ET NVENC H.264, 2500k CBR, 60 s, 2 Takes min) : débit en
  baisse attendue, PSNR texte en légère baisse** (−2,6 dB en CRF sur corpus compteur —
  sur vraie scène, noter si visible ou négligeable). **Ne pas vendre la variante Prism
  comme le gain +8,84 dB : ce gain exige l'émetteur Solar.** Avec `textRegions` déclarées :
  preuve A/B fond + texte à jouer séparément avant toute activation live.
- Respawn Pulsar (nouveau `runtimeInstanceId`) : nouveau `GetVideoSettings`, puis
  `SetSceneHints` accepté.
- Latence Take p95 ≤ 78 ms avec l'émetteur actif.

### 3.6 Matrice ffmpeg (référence de sens, avant les spawns Pulsar — chiffres corpus v2)

- **B** : keyframes EXACTEMENT `0, 300, 600`, sinon NO-GO (forçage non fonctionnel).
- **M vs B** : si M ≈ B (±0,05 dB PSNR/texte, débit ±0,5 %) → scenecut aligne les IDR sur
  coupes franches, GO voie 0 (corpus v2 : identiques à 2 décimales).
- **H vs B** : **critère supprimé Phase 6 — réserve VBV abandonnée** (H ≈ B, −0,04 dB après
  Take). H ne sert plus que de mesure historique.
- **J** : ips ≥ 60 à 720p30 ET PSNR texte ≥ B +1 dB ET débit ≤ B → GO live. Si ips < 60 :
  NO-GO live, GO record/VOD seulement (corpus v2 : 13,8 ips, +0,11 dB, −1,3 % débit).
- **K vs L** : si K texte ≥ L texte +0,5 dB avec global ≥ L global −3 dB → les deux ROI
  honorées (corpus v2 : +4,53 dB / +0,15 dB). Si K ≈ L : 2e addroi ignoré (à trancher sur PC).
- **NVENC p7 vs p5** (ll, même débit) : p7 doit gagner ≥ +0,5 dB PSNR texte, sinon garder p5.
- **NVENC vs x264 B** (même débit 2500k) : NVENC à moins de 1 dB texte sous B → GO NVENC live ;
  > 2 dB sous B → rester x264 pour la qualité.
- **VMAF** (si dispo) : confirmation seulement — GO si aucun candidat ne perd > 1 point vs A
  à débit égal ; ne pas décider sur VMAF seul. **Option ffmpeg : `model=path=…`, pas
  `model_path=`** (rejeté par ffmpeg 7.0.2).

## 4. Plans de rollback par voie

Toutes les variables d'env du pack ne vivent que dans la fenêtre PowerShell du spawn
(elles meurent avec elle) : **aucun changement d'env permanent, jamais**. Le rollback
est toujours : retirer la variable (ou la valeur) + respawn, puis vérifier le log.

| Voie | Rollback exact | Vérification après rollback |
|---|---|---|
| **0 — GOP 10 s** | Retirer `PULSAR_VIDEO_KEYINT_SEC` (ou remettre `2`) + respawn | Log x264 `keyint: 120` (@60 ips) |
| **3 — Reconfigure** | Retirer `PULSAR_TAKE_IDR_MODE` (et l'alias `PULSAR_TAKE_IDR_RECONFIGURE`) + respawn (défaut `off`, le code est inerte) | Log mode `off` (ou absence de `mode=reconfigure`) ; encodeur bit-identique à main |
| **1 — Patch 62** | Rebuilder sans le patch 0065 v2 : retirer le fichier `0065-feat-libobs-encoder-request-keyframe.patch` de `patches/`, rebuild (`build-win.ps1`) | Le patch ne touche pas le chemin nominal sans appel (drapeau `false` = encode octet-identique) ; si build ou mesures échouent : abandon pour le live, retour voie 0 |
| **ROI Solar** | Émetteur Solar arrêté + respawn Pulsar sans hint | Comportement main ; aucun hint appliqué (`applied_regions=0` ou absence de log `[pulsar-scene-hints]`) |
| **ROI Prism** | Retirer `PRISM_SCENE_HINTS_EMIT` + respawn Prism | Comportement main bit-identique ; aucun appel `SetSceneHints` sur 2 Takes |
| **Carte ROI par défaut** | Retirer `PULSAR_SCENE_HINTS_DEFAULT_MAP` + respawn | Aucune ROI appliquée sans hint entrant |
| **QSV v1** | Non applicable sur le PC live ; sur machine Intel : retirer le patch `obs-qsv11-roi-cap-v1.patch` (fichier `0066`), rebuild | `add_roi` refuse sur v1 (comportement d'origine), v2 inchangé |

**Rollback d'urgence le soir du live (toute voie) :** tuer le spawn, relancer avec la
configuration de référence validée (voie 0 GOP 2 s, aucun hint, aucun détour — c'est-à-dire
le comportement main `66bff3f3`), vérifier `keyint: 120` et l'absence de log `mode=reconfigure` /
`[pulsar-scene-hints]` avant de reprendre l'antenne. Le live ne s'arrête pas pour une voie :
il continue sur le filet.

## 5. Ordre d'activation le soir du live

**Principe :** activer du plus prouvé vers le moins prouvé, une voie à la fois, avec un
point de contrôle chiffré entre chaque. Ne jamais activer deux nouveautés en même temps
(si quelque chose casse, on ne sait pas quoi couper).

1. **Base (obligatoire, avant tout) :** test Vision d'abord (`e35be22`), puis spawns Pulsar.
   Configuration de référence : NVENC H.264 CBR (p5, défaut réel Pulsar — pas p7), GOP 2 s
   (`keyint: 120`), aucun hint, aucun détour. Vérifier : ingest Twitch stable, 0 frame
   perdue, latence Take p95 ≤ 78 ms. C'est le filet : si tout le reste échoue, le live
   tient sur cette base.
2. **Voie 0 — GOP 10 s (RECOMMANDÉE) :** activer `PULSAR_VIDEO_KEYINT_SEC=10` **seulement si**
   l'ingest Twitch ≥ 10 min est prouvé sans warning ni drop (§3.1). Sinon rester GOP 2 s — le gain
   débit n'est plus que −0,84 %, mais l'alignement IDR sur les coupes franches est gratuit.
   Vérifier `keyint: 600` dans le log avant l'antenne.
3. **Voie 3 — reconfigure NVENC (garantie) :** activer `PULSAR_TAKE_IDR_MODE=reconfigure`
   **seulement si** les 10 critères PC sont passés (§3.2). Vérifier le log de mode au boot,
   puis surveiller les 100 premiers Takes en live : keyframes ±1, 0 frame perdue. Au premier
   écart : rollback immédiat (§4), retour voie 0, le live continue. **Optionnelle si M = B
   se confirme sur vraie scène** — la voie 0 suffit alors.
4. **ROI Solar (voie principale) :** activer **seulement si** le round-trip et la preuve A/B
   vraie scène sont passés (§3.4) **et** les identifiants obs-websocket sont fournis (§6.2).
   Un seul émetteur actif. Si la carte par défaut est activée, la tester séparément avant
   (§3.4) — jamais en même temps que l'émetteur.
5. **ROI Prism (filet) :** activer `PRISM_SCENE_HINTS_EMIT=1` **seulement si** Solar est
   indisponible ou a échoué **et** les critères §3.5 sont passés. Jamais en même temps que Solar.
   Attendu : baisse de débit, pas de gain texte — à annoncer comme tel, pas comme le +8,84 dB.
   Avec `textRegions` déclarées, la preuve A/B fond + texte doit être jouée séparément.
6. **Voie 1 — patch 62 :** **en réserve, pas pour le 15 janvier sauf décision explicite de
   Mathias** (§6). Elle ne s'active que si : build Windows OK (dont `NV_ENC_PIC_FLAG_FORCEIDR`
   qui résout), 100 Takes par encodeur passés (§3.3), et décision go/no-go prise. Si elle
   est activée, la voie 3 se désactive (redondance IDR — une seule IDR par Take par
   construction dans le dispatcher).
7. **QSV v1 :** rien à activer pour le live (PC sans QSV).

**Si le temps manque le soir du test PC :** priorité spawns stock / GOP 10 / NVENC, puis
voie 3, puis ROI Solar. Le patch 62 peut attendre une session dédiée (il ne doit pas
retarder le live).

## 6. Décisions

### 6.1 Tranchées en autonomie, Phase 6 — motif mesuré, pas une opinion

| # | Décision | Tranchée | Motif mesuré |
|---|---|---|---|
| 1 | Patch libobs 62 : go / no-go | **GO comme solution de fond APRÈS le live** si la voie 3 tient le 15 janvier ; GO avant le live seulement si build + 100 Takes passent sans retarder la préparation | M = B (corpus v2) : l'IDR forcée n'est plus qu'une garantie, l'urgence disparaît ; dispatcher unifié 30/30 lève le conflit d'ancre ; build MSVC jamais prouvé (`NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre) |
| 2 | Voie 3 comme tactique avant le 15 janvier | **Mesure autorisée ; activation live seulement si 10/10 critères passent ; rôle = garantie, optionnelle si M = B confirmé sur vraie scène** | M = B : la voie 0 aligne déjà les IDR sur coupes franches ; la voie 3 ne couvre plus que les Takes sans coupe franche |
| 3 | Émetteur des hints : Solar vs Prism | **Solar voie principale, Prism filet, un seul actif à la fois** (interlock Prism `PRISM_SCENE_HINTS_SOLAR_ACTIVE=1`) | ROI K +8,84 dB texte vs B à débit −0,1 %, VMAF 97,43 ; Solar fournit les rects texte réels du document (`resolveChangedRects`, 36/36) ; Prism ne connaît que des régions déclarées statiques |
| 4 | Carte ROI par défaut pour le 15 janvier | **Off par défaut ; activation seulement après test séparé sur vraie scène** | Carte non re-mesurée sur corpus v2 ; ROI texte seule L quasi gratuite (+4,31 dB, +0,03 % débit) — aucun motif d'activer une bande non validée |
| 6 | Rects sans projection native | **Géométrie lue dans le document LSML, projection = borne seulement, fail-open strict** (position improuvable → ancêtre plaçable, sinon rien) | Implémenté dans `resolveChangedRects` (Solar `6cc11ca0`), 36/36 tests résolveur, 611/611 suite ; l'appariement §4.5 Phase 3 était faux (`ownerPath` ne porte jamais de segments LSML) |
| 7 | Classification texte vs autre ; lanes A/B | **Program seulement en v1 ; texte = nœud texte ou bbox texte dominante > 50 %, sinon background** | Implémenté et testé (résolveur 36/36, suite 611/611) |
| 8 | GOP 10 s vs GOP 2 s si l'ingest Twitch échoue | **Rester GOP 2 s** | Gain débit réel −0,84 % seulement (corpus v2 : 2 515,8 vs 2 537,2 kbps) — ne vaut pas un risque d'ingest |
| 9 | Réserve VBV 4000k si une voie IDR est activée | **ABANDONNÉE, retirée du document** | H ≈ B sur corpus réel : −0,04 dB après Take, débit 2 503,1 vs 2 515,8 kbps — aucun effet |
| 10 | Numérotation des patches (62e vs 63e) | **IDR = 62e patch, fichier `0065` (v2) ; QSV = 63e, fichier `0066`** | Patch 0066 appliqué Phase 5 (branche `ece1fc2f`, 8/8 pristine et patché), entrée `LIBOBS-CHANGES-0066` (compteurs 62→63) |
| 11 | Cap ROI QSV v1 : appliquer ou non | **Pas un prérequis live ; fermeture propre après le live, sur machine Intel** | v2 déclare déjà le cap (pin `bd73b922`), PC sans QSV, patch 0066 vérifié 8/8 — rien à prouver sur le PC live |
| — | GOP 10 s comme voie 0 | **RECOMMANDÉE comme voie 0** | M = B, keyframes 0, 300, 600 sur coupes franches (88,7 % / 88,8 % pixels changés aux Takes, corpus v2) — alignement IDR gratuit, sans patch libobs |
| — | Voie 2 (recréation d'encodeur) | **Rejet confirmé** | Secondes de blackout, RTMP reconnect, split record (Phase 4, inchangé) |

### 6.2 Restent à Mathias — exigent vraiment une décision ou une valeur de sa part

| # | Décision | Contexte | Ce qui manque |
|---|---|---|---|
| 5 | **Qui fournit URL + mot de passe obs-websocket à Solar** | L'émetteur Solar (câblé, `6cc11ca0`) a besoin des identifiants obs-websocket de Pulsar pour se connecter ; sans eux, pas de round-trip, pas d'activation live | La valeur elle-même — ne peut pas être tranchée par une mesure, ni devinée |
| 12 | **3e domaine de preuve / langue des docs** | Hors chantier Pulsar, rappelé pour mémoire (décisions Blue en attente) | Décision Mathias, hors périmètre de ce document |

## 7. Ce qui n'est pas prouvé — rappel honnête

- **Rien n'est prouvé sur Windows.** Builds MSVC, 100 Takes par voie, round-trips ROI,
  VMAF, ingest Twitch, latence p95 avec voies activées : tout attend le PC.
- **Branches à stub octet-identique à main** (patchs à appliquer sur le PC avant tout build) :
  `gop10` (`31f63b67`) et `idr-patch62` d'origine (`2e854151`) — leurs patchs existent comme
  **documents non appliqués**. **Ne plus compter `roi-qsv`** : la branche `ece1fc2f` contient
  le fichier patch `0066` appliqué. **Nouveau :** la branche unifiée `c2a26c17` contient le
  dispatcher patché (stub +224/−1 vs main, md5 `a40486ac…`) — c'est elle qu'il faut builder
  pour les modes `reconfigure` et `patch62` (ce dernier exige en plus le fork rebuildé avec
  le patch 0065 **v2**).
- La cross-compilation Linux → Windows est **prouvée impossible ici** (mingw OK mais pas de
  SDK OBS/Qt, seul MSVC sur le PC peut compiler) ; la simulation Windows complète est
  impossible aussi (pas de `/dev/kvm`, pas de GPU, ni QEMU ni Wine).
- Les scripts du pack PC n'ont **jamais été exécutés** (pas de PowerShell dans la VM) ;
  accolades 95/95, crochets 41/41 vérifiés ; à lancer une fois sur la variante A avant le batch.
- Le script refuse de mesurer la latence sans la commande exacte de la sonde #253 (lue dans
  le checkout, rien inventé).
- **VMAF sur le PC :** `measure_quality.ps1` corrigé Phase 6 (`model=path=…`,
  `model_path=` rejeté par ffmpeg 7.0.2).
  Installer ffmpeg full (winget `Gyan.FFmpeg` ou gyan.dev), modèles depuis
  `raw.githubusercontent.com/Netflix/vmaf/master/model/`, vérifier
  `ffmpeg -filters | Select-String "libvmaf"`.
- **Note Pulsar : 14,5/20 inchangée** — recherche + bench + code en branche, rien livré en
  production. Le 15 janvier ne changera cette note que si les preuves Windows existent.

## 8. Sources

- Phase 1 : `~/workspace/pulsar-encoder/PHASE1-AVANCEMENT-2026-12-09.md`
- Phase 2 : `~/workspace/pulsar-encoder/PHASE2-AVANCEMENT-2026-12-09.md`,
  `PHASE2-GOP-SCENECUT-2026-12-09.md`
- Phase 3 : `~/workspace/pulsar-encoder/PHASE3-TOUTES-SOLUTIONS-2026-12-09.md`
  (6 chantiers, branches et têtes)
- Phase 4 : `~/workspace/pulsar-encoder/PHASE4-VALIDATION-2026-12-09.md`,
  pack PC `~/workspace/pulsar-encoder/pc-pack/` (README, `run-pc-validation.ps1`,
  `probe_keyframes.ps1`, `measure_quality.ps1`, `RESULTS-TEMPLATE.md`)
- Phase 5 : `~/workspace/pulsar-encoder/PHASE5-CONTINUATION-2026-12-09.md` ;
  `phase5/corpus-vmaf.md` (corpus 30 s v2 + VMAF), `phase5/idr-unified.md`
  (dispatcher, `c2a26c17`), `phase5/qsv-v1.md` (patch 0066, `ece1fc2f`),
  `phase5/solar-emitter.md` (émetteur câblé, `6cc11ca0`),
  `phase5/prism-emitter.md` (`textRegions` + interlock, `5b5d9e40`)
- Phase 6 : `~/workspace/pulsar-encoder/phase6/go-live-v2.md` (décisions tranchées / restantes)
- Cross-compilation : `~/workspace/pulsar-encoder/CROSSCOMPILE-2026-12-09.md`
