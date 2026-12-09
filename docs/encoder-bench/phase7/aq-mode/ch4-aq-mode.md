# Pulsar objectif 2 — Phase 7, chantier 4 : exposition `aq-mode 3` comme knob Pulsar

**Date :** 2026-12-09. **Branche :** `Anaïs-Recherche-pulsar-aq-mode`
(ZabLaboratory/Pulsar), depuis main `66bff3f3e17279dbce4c4203bcfeb7f5fb337e22`.
**Tête poussée (commit 1, code + banc) :** `b578d93500b4e154468c6fd65d0f94379386679d` — tête finale après le
commit 2 (rapport) : voir le log de push / la branche.
**Contraintes respectées :** jamais main, jamais merge/release, zéro run CI
Lumencast, tests locaux uniquement, Blue / Grid non touchés, NVENC AV1 non
touché (projet long terme). **Note Pulsar : 14,5/20 inchangée** — code en
branche + mesures locales, rien livré, pas de preuve PC.

## 0. Contexte

Recherche initiale (§5.1, variantes B vs F) : `aq-mode 3` (AQ auto-variance
x264) = **+2,31 dB texte** (56,84 vs 54,53) pour **+12,6 % bits** à CBR 6000k,
corpus compteur 5 s 720p60. Jamais re-mesuré sur 30 s, jamais implémenté ni
exposé (SYNTHESE-OBJECTIF-2.md §3.1, §8 item 5). Ce chantier l'expose comme
knob boot, re-mesure l'A/B dans les conditions d'origine + sur le corpus
réel 30 s v2, et prépare la validation PC.

## 1. Le knob : `PULSAR_VIDEO_AQ_MODE`

| | |
|---|---|
| Nom | `PULSAR_VIDEO_AQ_MODE` |
| Valeurs | `0` none · `1` variance (défaut x264) · `2` autovariance · `3` autovariance-biased (noms exacts x264, vérifiés sur libx264 local, ffmpeg 8.1.2 : `ffmpeg -h encoder=libx264`) |
| Défaut | **Non défini = comportement actuel** : aucun `x264opts` posé, x264 applique son défaut (1). Spawn octet-identique au niveau settings quand le knob est absent. |
| Portée | **x264 uniquement**, boot-fixed (respawn pour changer, comme famille / preset / profile / keyint — ADR 004 §3.1-3.2). |
| Validation | Parse strict `strtol` + consommation complète + plage 0..3. Toute autre valeur (`4`, `-1`, `abc`, `3x`) → `LOG_WARNING` « rejected (0..3); using x264 default », défaut gardé. Écart volontaire au pattern `atoi` des autres knobs : `atoi("abc")` vaut 0, et 0 est ici une valeur valide — un `atoi` aurait sélectionné silencieusement `aq-mode 0`. |
| Application | Via le setting `x264opts="aq-mode=N"`. obs-x264 n'a **pas** de setting dédié aq-mode ; `x264opts` est parsé par `obs_parse_options` puis chaque entrée atteint `x264_param_parse` (obs-x264.c:544, :288 — vérifié sur le fork `obs-pristine`). Log `INFO` « x264 aq-mode=N (nom) » à l'application. |
| Non-x264 | `PULSAR_VIDEO_AQ_MODE=N` + NVENC/QSV/AMF → `LOG_WARNING` « ignored for encoder … (x264-only) », rien posé. NVENC a ses propres AQ spatiale/temporelle, hors scope. |
| Fallback x264 | Le repli ADR §3.2(3) reste **byte-identique** : `applyX264Defaults` inchangée (vérifiée octet-identique à main, AQ-8), AQ non appliquée, `LOG_WARNING` « not applied ». |
| Propriété | Aucun autre site du repo ne touche à `x264opts` (grep `plugins/` : 0 occurrence sur main) — le knob en est le seul propriétaire. Un futur knob `x264opts` devra fusionner, pas écraser. |

### Exposition

- **GetCapabilities** (`plugins/pulsar-multi-stream/src/plugin-main.cpp`,
  `on_get_capabilities`, bloc `encoder_families`) : l'entrée **x264 seule**
  publie `aq_modes: [{value:0}, {value:1}, {value:2}, {value:3}]`,
  `applicability: boot-fixed`, même forme que `presets` / `profiles` /
  `rate_controls`. Aucune propriété libobs ne liste aq-mode (`x264opts` est
  du texte libre) : la liste est statique et documentée comme telle dans le
  commentaire, jamais devinée depuis une autre famille.
- **GetVideoSettings** (`on_get_video_settings`, snapshot boot-fixed §3.4) :
  publie `video_aq_mode` (int), lu depuis les settings live de l'encodeur
  (`x264opts` → helper `aq_mode_from_x264opts`, `-1` = absent/malformé),
  **omis** quand non défini — miroir de `video_preset` / `video_profile`.
- **SetVideoSettings** : `video_aq_mode` rejoint le rejet boot-fixed
  (« respawn to change », même message étendu).

## 2. Code livré (commit 1)

| Fichier | Changement |
|---|---|
| `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` | +42 lignes : déclaration `aqMode = -1`, parse + validation, application `x264opts` branche `obs_x264`, warnings non-x264 et fallback |
| `plugins/pulsar-multi-stream/src/plugin-main.cpp` | +~40 lignes : `#include <cstdlib>`, helper `aq_mode_from_x264opts`, `video_aq_mode` dans GetVideoSettings, rejet live, `aq_modes` dans GetCapabilities (x264 seul) |
| `docs/encoder-bench/phase7/aq-mode/check_aq_mode.py` | Vérificateur statique, 30/30 (voir §3) |
| `docs/encoder-bench/phase7/aq-mode/aq-mode-harness.cpp` | Harnais g++ de la logique de décision, 14/14 (voir §3) |
| `docs/encoder-bench/phase7/aq-mode/bench_aq_mode.py` | Banc A/B (voir §4) |
| `docs/encoder-bench/phase7/aq-mode/results_aq_mode.json` | Résultats A/B (voir §4) |

Base vérifiée trois fois avant édition : tête main `66bff3f3` via API,
blob stub `a80a4c5b` / sha256 `908ca29b…`, copie locale = copie fraîche
téléchargée par le chantier 2 Phase 7 (`phase7/work/remote/main-stub.cpp`).

## 3. Vérification statique

**`check_aq_mode.py` — 30/30 PASS** (16 checks patché + AQ-8
`applyX264Defaults` identique à main + 13 contrôles négatifs prouvant
l'absence du knob sur main + accolades équilibrées pristine).
**Harnais g++ `aq-mode-harness.cpp` — 14/14 PASS** (logique copiée du patch,
fonctions libobs simulées) : unset → rien posé, 0/1/2/3 → `aq-mode=N` +
log INFO, 4 / -1 / `abc` / `3x` → rejetés (le piège `atoi("abc")==0` est
couvert), vide → absent, NVENC/QSV → ignoré, fallback → non appliqué,
unset + fallback → silencieux.

**Non vérifié ici (exige le PC) :** compilation MSVC du stub et de
multi-stream, `obs_video_encoder_create` réel avec `x264opts`, lecture
`GetCapabilities` / `GetVideoSettings` en live. La syntaxe C++ n'est
prouvée que par les accolades équilibrées + le harnais (logique) — pas par
une compilation du fichier entier (pas de SDK OBS/Qt ici, comme pour les
phases 3–6).

## 4. Mesure A/B locale

Banc `bench_aq_mode.py` (sorties : `out/*.mkv`, `results_aq_mode.json`).
ffmpeg système 8.1.2 pour les encodes (comme recherche §5 et Phase 5) ;
VMAF via ffmpeg statique 7.0.2 + modèle `vmaf_v0.6.1` (comparatif seulement).

### Paire R — conditions recherche initiale (B vs F)

Source `src720.mkv`, 720p60, 5 s, 300 frames. CBR 6000k
(minrate/maxrate/bufsize 6000k), veryfast, zerolatency, high, GOP 10 s,
scenecut 40. Méthode recherche : PSNR **agrégé** (moyenne des `mse_avg`).

| Variante | Débit | PSNR agrégé | PSNR texte agrégé | SSIM | VMAF | Keyframes | ips |
|---|---:|---:|---:|---:|---:|---|---:|
| R-B (aq défaut) | 3 464,1 | 64,22 (min 47,50) | 54,51 (min 37,42) | 0,999886 | 99,38 (min 96,19) | [0] | 31,6 |
| R-F (aq-mode 3) | 3 902,1 | 67,17 (min 50,12) | 56,87 (min 39,93) | 0,999926 | 99,39 (min 96,73) | [0] | 32,3 |
| **Δ F − B** | **+12,6 %** | **+2,95** | **+2,36** | +0,000040 | +0,01 | — | — |
| Recherche initiale (B / F) | 3 449,2 / 3 891,2 | 64,20 / 67,18 | 54,52 / 56,84 | 0,999886 / 0,999927 | — | 1 / 1 | — |

**Reproduction quasi exacte** : B à +0,4 % débit / +0,02 dB / −0,01 dB texte
de la recherche, F à +0,3 % / −0,01 dB / +0,03 dB. Les chiffres historiques
(+12,6 % bits, +2,31 dB texte) sont confirmés : **+12,6 % bits,
+2,36 dB texte** ici. VMAF quasi identique (+0,01) — le contenu compteur
est déjà saturé en VMAF (99,4), la métrique ne discrimine rien ici.

### Paire V2 — corpus réel 30 s Phase 5 (M vs M + aq-mode 3)

Corpus `corpus_lossless.mkv`, 720p30, 900 frames, Takes 300/600. CBR 2500k
(BASE Phase 5, maxrate/bufsize 2500k), veryfast, zerolatency, high,
GOP 10 s, scenecut 40. Méthode Phase 5 : PSNR **moyenne par frame**
(ne pas comparer aux agrégés R — SYNTHESE §9 D1).

| Variante | Débit | PSNR | PSNR texte | PSNR fond* | SSIM | VMAF | Keyframes | ips |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| V2-AQ0 (aq défaut = M Phase 5) | 2 515,8 | 36,70 | 34,67 | 37,47 | 0,923347 | 96,55 (min 92,36) | 0, 300, 600 | 16,0 |
| V2-AQ3 (aq-mode 3) | 2 513,0 | 35,90 | 32,52 | 37,25 | 0,921896 | 95,21 (min 92,49) | 0, 300, 600 | 19,7 |
| **Δ AQ3 − AQ0** | **−0,1 %** | **−0,80** | **−2,15** | **−0,22** | −0,001451 | **−1,34** | — | — |

\* Fond : crop `300:200:950:150` (fond jeu seul, ni texte ni PiP ni titre),
mesuré en supplément pour tester le mécanisme (voir lecture).
Texte après Take : AQ0 37,49 / 37,93 ; AQ3 35,26 / 35,56 (**−2,23 / −2,37 dB**).
PSNR après Take (global) : AQ0 37,31 / 37,42 ; AQ3 36,76 / 36,85 (−0,55 / −0,57).

**Contrôle** : V2-AQ0 reproduit la variante M Phase 5 à 2 décimales près
sur toutes les métriques (2 515,8 / 36,70 / 0,92335 / 34,67 / 96,55) — le
banc est fidèle, l'écart AQ3 est un effet du knob, pas du banc.

### Lecture

**Renversement (famille D4/D5) : sur contenu réel saturé, aq-mode 3 nuit —
−2,15 dB texte, −0,80 dB global, −1,34 VMAF, à débit égal (−0,1 %).**
Le gain compteur (+2,36 dB texte) ne se généralise pas ; il s'inverse.

Explication la plus cohérente avec les chiffres : sur le compteur, le
budget CBR est largement inutilisé (3,46 Mb/s consommés sur 6 Mb/s
consignés) — AQ3 dépense +12,6 % de bits en plus et achète du texte. Sur
le corpus réel, le CBR 2500k est saturé (2,5 Mb/s utilisés) : AQ3 ne peut
pas dépenser plus (−0,1 %) et ne fait que **redistribuer à budget
constant — et la redistribution est perdante partout** : texte −2,15 dB,
global −0,80 dB, et le fond ne gagne pas non plus (−0,22 dB, mesuré pour
tester l'hypothèse « biais scènes sombres → bits vers le fond » : elle
est **réfutée** — le fond perd aussi). Le mécanisme fin au niveau
macrobloc (cartes AQ x264) n'est pas prouvé ici ; il exigerait les stats
x264, hors scope.

**Conséquence opérateur : ne pas activer `aq-mode 3` sur le live sans
re-mesure sur vraie scène.** Le défaut « non défini » du knob est le bon
choix par défaut. Le knob reste utile comme outil d'expérimentation
(il est exposé, mesuré, et son coût est connu) — pas comme réglage live
recommandé. À re-tester éventuellement à CBR 6000k sur vraie scène (budget
non saturé : AQ3 pourrait y retrouver de la marge), et en combinaison
avec la ROI (non mesurée ici).

## 5. Ce qui attend le PC (Desktop-6DJBJGG, RTX 3070)

1. **Build MSVC** du stub patché + multi-stream patché (risque n° 1 pour
   tout chantier : le SDK OBS du PC ; `x264opts` est une clé de settings
   standard obs-x264, aucun symbole nouveau à résoudre).
2. **Spawn x264 `PULSAR_VIDEO_AQ_MODE=3`** : vérifier dans les logs
   `[pulsar-frontend-stub] x264 aq-mode=3 (autovariance-biased)` et, via
   obs-websocket, `GetVideoSettings.video_aq_mode == 3` et
   `GetCapabilities.capabilities.encoder_families[x264].aq_modes == [0,1,2,3]`.
3. **Spawn sans le knob** : `video_aq_mode` absent de GetVideoSettings,
   settings octet-identiques au spawn main (défaut = actuel).
4. **Spawn `PULSAR_VIDEO_AQ_MODE=9`** : warning « rejected (0..3) »,
   spawn OK en défaut x264.
5. **Spawn NVENC `PULSAR_VIDEO_AQ_MODE=3`** : warning « ignored
   (x264-only) », encodeur NVENC non perturbé.
6. **Re-mesure x264 sur vraie scène** : débit / PSNR texte / VMAF à
   CBR 2500k (conditions live), 100 Takes si combiné à la voie IDR —
   l'AQ ne change rien aux keyframes, mais le coût bits (+12,6 % mesuré
   sur compteur) doit être confirmé sur contenu réel avant activation live.
7. **Validation NVENC** : l'AQ NVENC (spatial/temporal) reste un knob
   séparé à exposer si besoin — `aq-mode` ne s'y applique pas, ne pas
   confondre les deux dans les décisions live.
8. **SetVideoSettings `video_aq_mode` en live** : erreur « fixed at
   boot … restart pulsar.exe », pas de mutation à chaud.

## 6. Limites et décisions ouvertes

- L'AQ 3 coûte des bits (+12,6 % compteur) pour du texte plus lisible
  (+2,36 dB) sur contenu trivial — mais **nuit sur contenu réel saturé**
  (−2,15 dB texte à débit égal, §4). C'est un arbitrage opérateur fondé
  sur la re-mesure, pas un défaut à activer aveuglément — d'où le défaut
  « non défini » et la recommandation de ne pas l'activer sur le live
  sans re-mesure sur vraie scène.
- Le repli x264 byte-identique n'applique pas l'AQ même si demandée
  (décision documentée §1 + warning) : l'opérateur qui a demandé un
  encodeur GPU et obtient le repli x264 obtient le x264 stock, pas un
  x264 modifié.
- `aq-mode 3` est « autovariance-biased » (biais vers les scènes sombres),
  pas « auto-variance » simple (qui est le mode 2) : la recherche initiale
  l'appelait « auto-variance » par raccourci — le nom exact est rétabli ici.
- Combinaison AQ 3 + ROI non mesurée dans ce chantier : la recherche
  initiale notait que ROI et AQ se cumulent dans x264 (offsets ROI
  s'ajoutent à l'AQ) — à mesurer sur le PC si les deux sont activés ensemble.
