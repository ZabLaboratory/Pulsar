# Pulsar objectif 2, chantier 3/4 — IDR au Take : trois voies en parallèle

**Date :** 2026-12-09. **Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`
(ZabLaboratory/Pulsar), jamais main, jamais merge/release. **Zéro run CI
Lumencast, tests locaux uniquement. Aucun patch appliqué ni compilé dans
Pulsar. Rien poussé par cet agent** — fichiers préparés localement, le
coordinateur fera un seul push groupé.

**Rappel du fait vérifié en phase 1 :** AUCUNE API de forçage IDR dans le
fork — `obs_encoder_request_keyframe` 0 occurrence, NVENC `forceIDR` un
seul endroit (`nvenc.c:110`, chemin reconfigure lors d'un changement de
bitrate, pas par frame). Point d'ancrage : `takeCommitted()` (stub
:4014-4080), callback dual-lane `OnDualLaneCutCommitted` (stub :5914,
appel vendor :6022-6031), `frameId`/`ptsNs` connus.

**Voie par défaut (inchangée) : GOP long + scenecut (chantier 1), zéro
code.** Le scenecut a détecté seul les coupes du banc ; le GOP 10 s +
IDR aux Takes donne −6,3 % de débit à qualité égale (phase 1, A vs B).
Les trois voies ci-dessous ne se justifient que si l'on veut une IDR
**exactement** sur le Take (seek par Take, reprise décodeur propre,
zéro pollution du GOP suivant) — un raffinement, pas un prérequis.

## 0. Ce que ce chantier a vérifié (nouveau, 18/18)

Script `bench/check_idr_voies.py` (nouveau) : **18/18 checks PASS** sur
les fichiers lus via Github Direct (branche par défaut — même caveat
qu'en phase 1 : le contenu au pin `bd73b922` n'est pas vérifié, seules
l'existence des fichiers au pin et les lignes sur la branche par défaut
le sont). Faits nouveaux établis :

- **Amont OBS non plus :** `libobs/obs-encoder.h` amont 32.2.2 lu
  intégralement (669 lignes) — aucun callback `request_keyframe` dans
  `obs_encoder_info`. Le patch 62 n'est donc **pas un backport**, c'est
  une API nouvelle propre à Pulsar. (Un callback `request_keyframe` a
  existé en 2014, commit `ff1afac5`, puis a été retiré d'OBS.)
- **Voie 3, timing exact :** `obs_encoder_update()` actif → déféré
  (`reconfigure_requested = true`, `obs-encoder.c:561`), consommé au
  début du prochain `do_encode()` (`:1406-1409`), avant `info.encode()`.
  Le reconfigure + `forceIDR` s'applique donc à la **prochaine frame
  encodée : 0 à 1 frame après le Take**.
- **Voie 2, verrou libobs :** `obs_output_set_video_encoder2` refuse
  si la sortie est active (`obs-output.c:1024-1030`, log warning +
  return) ; idem `obs_output_remove_encoder` (`:995-996`). Le swap à
  chaud est impossible : il faut arrêter les 3 sorties.
- **Correction majeure du DRAFT phase 1 [C2] :** le DRAFT écrivait
  `if (videoEncoder_)` dans `OnDualLaneCutCommitted` (stub :6022). Or
  `videoEncoder_` est un membre de `PulsarRuntimeTelemetry` (stub
  :2770), **pas** de `PulsarFrontendAPI` (classe :2927). Tel quel, le
  DRAFT **ne compile pas**. De plus la télémétrie ne retient
  l'encodeur que si le traçage `PULSAR_TRACE_*` est activé (retour
  anticipé stub :787). Les deux patchs de ce chantier ajoutent le
  membre non-possédant à `PulsarFrontendAPI` (posé au setup :6390,
  effacé au teardown avant release :7154).

## 1. Voie 1 — Patch libobs n° 62 (recommandée comme solution propre)

**Fichier :** `bench/take-idr-voie1-patch62-REFINED.patch` (raffiné à
partir du DRAFT phase 1, 5 corrections [C1]-[C5] documentées en en-tête).

**Design.** Nouvelle API publique `obs_encoder_request_keyframe()` :
dispatch libobs vers un callback **optionnel ajouté en fin** de
`obs_encoder_info` (`request_keyframe`, après `get_priming_samples` —
append-only, précédent documenté dans `docs/LIBOBS-CHANGES.md` ;
NULL = non supporté, l'API retourne false, **pas de nouveau bit de
cap**). Le drapeau vit dans chaque plugin (`struct obs_x264`,
`struct nvenc_data`), écrit sur le thread du Take, lu sur le thread
d'encodeur (`volatile bool` + `os_atomic_*`, idiome
`obs-encoder.c:22`), consommé une seule fois : x264
`pic.b_keyframe = 1` dans `obs_x264_encode` (après `init_pic_data`,
avant `x264_encoder_encode`, `:790-795`) ; NVENC
`params.encodePicFlags |= NV_ENC_PIC_FLAG_FORCEIDR` dans
`nvenc_encode_base` (avant `nvEncEncodePicture`, `:1320`). Hook stub
dans `OnDualLaneCutCommitted` après `vendor->takeCommitted` (:6022),
via le membre `self->videoEncoder_`. QSV/AMF : non couverts en v1
(aucun chemin de forçage trouvé dans `obs-qsv11.c`) → retour false,
Take non bloqué, GOP + scenecut prend le relais.

**Fichiers touchés :** `libobs/obs-encoder.h`, `libobs/obs.h`,
`libobs/obs-encoder.c`, `plugins/obs-x264/obs-x264.c`,
`plugins/obs-nvenc/nvenc.c` (+ `nvenc.h` pour le champ),
`plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`. ~120
lignes au total.

**Coût de maintenance au rebase (fork : pin `bd73b922`, OBS 32.1.2,
61 patches, `build-win.ps1` trie lexicalement) :** patch 62 = 62e
fichier (`0062-*`). Risque de divergence **moyen** : les hunks
touchent `obs.h` / `obs-encoder.h` (fichiers à fort churn amont —
l'API ROI elle-même est récente) et `obs-x264.c` / `nvenc.c`
(réécritures fréquentes côté OBS). Risque spécifique : si OBS amont
ajoute un jour sa propre API de forçage IDR sous un autre nom ou une
autre signature, conflit au rebase à résoudre à la main. Coût estimé :
~30 min par rebase sans conflit, 2-4 h avec conflit sur les hunks
libobs. Atténuation : callback en fin de struct (pas de décalage des
champs existants), nom d'API au style OBS (pas de préfixe Pulsar, pour
pouvoir un jour converger avec l'amont), documentation dans
`docs/LIBOBS-CHANGES.md` à mettre à jour. **ABI :** tous les modules
livrés sont compilés contre la même libobs patchée (avertissement
déjà dans LIBOBS-CHANGES.md : ne pas mélanger `obs.dll` stock et
modules patchés) ; vérifier que `obs_register_encoder_s` ne lit pas
au-delà de la taille déclarée par les modules stock.

## 2. Voie 2 — Recréation d'encodeur au Take (rejetée pour le live)

**Fichier :** `bench/take-idr-voie2-recreation-NOTE.md` (dossier seul,
aucun patch — il n'y a rien à appliquer).

Un encodeur neuf émet une IDR sur sa première frame, sans patch
libobs. Mais libobs **interdit** le swap sur sortie active
(`obs-output.c:1024-1030`, `:995-996`) : il faut arrêter les trois
sorties (stream, record, replay — encode-once / fan-out, stub
:6380-6388), détruire l'encodeur, en créer un neuf, ré-attacher,
redémarrer. Coût : **blackout de l'ordre de la seconde minimum**
(poll d'arrêt jusqu'à 1 s par sortie via `stop_output_and_wait`,
stub :3621-3632 ; création NVENC ; reconnexion RTMP 1-3 s) +
**enregistrement splitté** (nouveau fichier) + **replay buffer vidé**
+ frames en vol perdues + risque A/V désync à la reprise. Pour une
opération censée être invisible, la « solution » coûte plus cher que
le problème. **Seul usage légitime : entre deux lives** (changer de
famille/résolution au démarrage — chemin qui existe déjà, setup
:6357 / teardown :7154). Alternative « recréation seulement si GOP
long insuffisant » : **non** — on ne remplace pas un échec doux (IDR
décalée de quelques frames) par un échec dur (secondes de coupure).

## 3. Voie 3 — Détour reconfigure NVENC (solution tactique, zéro libobs)

**Fichier :** `bench/take-idr-voie3-nvenc-reconfigure-DRAFT.patch`
(stub seul, ~25 lignes + membre `videoEncoder_`).

Au Take : `obs_encoder_update(videoEncoder_, settings_vides)`.
`obs_data_apply` fusionne (rien ne change), l'encodeur actif défère
(`reconfigure_requested`), `do_encode` consomme au prochain encode et
appelle `nvenc_update()`, qui reconfigure avec `resetEncoder = 1` +
`forceIDR = 1` (`nvenc.c:109-110`). **Timing identique à la voie 1 :
0 à 1 frame.** Aucun changement de bitrate nécessaire — c'est le
détour : on déclenche un reconfigure sans rien changer.

**Limites (toutes vérifiées, effets [E1]-[E5] dans le patch) :**
NVENC seulement (sur x264, `update()` ne force aucune IDR — le hook
doit tester la famille, sinon on croit forcer une IDR qui n'arrive
jamais) ; **mort en CQP** (`can_change_bitrate = false`,
`nvenc.c:366`) ; `resetEncoder = 1` jette les références et
probablement les frames en vol (lookahead/B-frames) — avec
`tune=ull` / `bf=0` (profil live) la file ≈ 0-1 frame, à mesurer ;
état de rate-control réinitialisé — le réservoir VBV est-il vidé ?
(l'IDR post-Take serait alors affamée comme la variante B du banc) ;
un reconfigure à **chaque** Take (Takes rapprochés = resets répétés) ;
échec silencieux si le driver refuse le reconfigure (le bool est
perdu dans le déféré — le test doit vérifier la keyframe par
`ffprobe`, pas par le code de retour).

## 4. Tableau comparé

| Critère | Voie 0 (défaut) GOP long + scenecut | Voie 1 Patch libobs n° 62 | Voie 2 Recréation encodeur | Voie 3 Détour reconfigure NVENC |
|---|---|---|---|---|
| **Code** | Zéro | ~120 lignes (libobs + 2 plugins + stub) | ~80-120 lignes (stub seul) | ~25 lignes (stub seul) |
| **Patch fork** | Aucun | 62e patch, 6 fichiers | Aucun | Aucun |
| **Encodeurs couverts** | Tous (détection aveugle) | x264 + NVENC (H.264/HEVC/AV1) ; QSV/AMF non (v1) | Tous (par construction) | NVENC seul, CBR/VBR seul (pas CQP) |
| **Latence ajoutée par Take** | 0 ms ; IDR décalée de quelques frames (détection scenecut, non garantie) | **0-1 frame** (0-17 ms @60 fps) | **Secondes** de blackout | **0-1 frame** + durée du reconfigure (à mesurer, estimée < 5 ms) |
| **Frames perdues / Take** | 0 | 0 | Dizaines à centaines + en vol | 0-1 (file ull) à mesurer ; plus si lookahead/B-frames |
| **Coupure visible** | Non | Non | Oui (RTMP reconnect, split record, replay vidé) | Non (à confirmer par mesure) |
| **Effet de bord bitrate** | Aucun | Aucun (IDR seule ; VBV : même creux que variante B, mitigé par réserve VBV chantier 1) | Reset complet (nouveau VBV, nouveaux timestamps) | Reset encodeur : VBV à vérifier ([E2]) |
| **Risque** | Faible (faux positifs/négatifs scenecut) | Moyen (fork, ABI, rebase) | Élevé (live) | Moyen (hack, NVENC seul, reset) |
| **Maintenance** | Nulle | ~30 min/rebase sans conflit ; 2-4 h avec conflit | Faible (stub seul) mais code mort en live | Faible (stub seul) ; dette : dépend d'un comportement non documenté comme API |
| **Encode-once / fan-out** | Préservé | Préservé | Brisé pendant l'opération | Préservé (même encodeur) |
| **Conditions de succès** | — (déjà prouvé banc A/B) | Build Windows du fork + stub ; keyframes aux Takes ±1 sur 100 Takes ; p95 latence Take ≤ 78 ms ; QSV → false sans crash | Stream arrêté (hors-live) | PC Windows + NVENC ; keyframes aux Takes ±1 ; 0 frame perdue mesurée ; IDR non affamée (PSNR après Take ≥ variante H) ; CQP → no-op vérifié |

## 5. Recommandation argumentée

1. **Voie 1 comme solution de fond.** C'est la seule voie propre :
   timing exact, zéro coupure, zéro effet de bord bitrate, tous
   encodeurs couverts à terme, API réutilisable (autres déclencheurs
   qu'un Take : reprise après drop, seek). Son coût est de la
   maintenance de fork, pas du runtime — et Pulsar vit déjà avec 61
   patches, un 62e ne change pas la nature du problème. À condition
   d'accepter ce coût explicitement.
2. **Voie 3 comme tactique immédiate, en attendant la voie 1 (ou à la
   place si la voie 1 est refusée).** Zéro patch libobs, implémentable
   et mesurable dès le test PC de ce soir (RTX 3070, NVENC H.264/HEVC)
   : si les mesures confirment 0 frame perdue et une IDR non affamée,
   elle peut tenir le live du 15 janvier. Si les mesures montrent une
   perte ou une IDR affamée, on l'abandonne et on retombe sur la voie 0
   en attendant la voie 1. Ne pas la considérer comme définitive sans
   ces mesures : c'est un détour sur un `resetEncoder` non documenté
   comme API de forçage.
3. **Voie 2 : rejetée pour le live.** Ne pas l'implémenter au Take.
   Garder la recréation pour ce qu'elle est déjà : un mécanisme de
   démarrage / entre-deux-lives.
4. **Voie 0 reste le filet.** Tant qu'aucune voie n'est validée sur le
   PC, le GOP long + scenecut (chantier 1) est ce qui tourne — et il
   tourne déjà (banc A/B : −6,3 % de débit, keyframes proches des
   Takes). Aucune voie ne doit retarder le live du 15 janvier.

## 6. Tests de validation (tous sur PC Windows, RTX 3070)

Communs : 100 Takes (sonde #253), `ffprobe` keyframes vs `frameId`
du Take (tolérance ±1 frame acceptable, ±0 idéal — le hook court
après la validation de la coupe, la première frame de la nouvelle
scène peut déjà être soumise à l'encodeur), débit/PSNR vs variante B,
latence Take p95 ≤ 78 ms (réf. 73-78 ms logiciel), 1080p60 sans
régression.

- **Voie 1 :** build fork patché + stub ; x264 + NVENC H.264 + NVENC
  HEVC ; QSV → `false` + log, pas de crash ; vérifier l'ABI (modules
  stock + libobs patchée : refus propre ou fonctionnement) ; rebase à
  blanc sur le pin (le patch s'applique sans conflit).
- **Voie 2 (si Mathias exige la preuve du rejet) :** mesurer durée
  stop→restart par sortie, frames perdues, temps de reconnexion RTMP
  vu par le lecteur, fichiers d'enregistrement produits, état du
  replay buffer, refs encodeur (fuite ?). Critère live : blackout
  < 1 frame — **échec attendu**.
- **Voie 3 :** NVENC CBR puis VBR ; durée du reconfigure (log autour
  de l'appel) ; frames perdues (compteur encodeur + sortie) ;
  PSNR 10 frames après Take vs variante H (réserve VBV 4000k) ;
  débit instantané à l'IDR (maxrate respecté ?) ; Takes rapprochés
  (toutes les 2 s) : PSNR global vs GOP 10 s ; CQP → no-op vérifié
  (aucune keyframe forcée, aucun log d'erreur).

## 7. Décision attendue de Mathias (3 questions)

1. **Patch 62 (voie 1) : go / no-go ?** Accepte-t-il un 62e patch
   libobs + le build Windows complet + la maintenance au rebase ?
2. **Voie 3 en attendant : autorise-t-il l'implémentation + mesure
   sur le PC** (stub seul, zéro libobs) comme solution tactique avant
   le 15 janvier ?
3. **Voie 2 : confirme-t-il le rejet pour le live** (recréation
   réservée au démarrage / entre deux lives) ?

Tant que ces décisions ne sont pas prises : **rien n'est appliqué,
rien n'est compilé dans Pulsar, rien n'est poussé.**

## 8. Fichiers préparés (chemins exacts, locaux uniquement)

- `~/workspace/pulsar-encoder/bench/take-idr-voie1-patch62-REFINED.patch`
  — patch 62 raffiné (libobs + x264 + NVENC + stub), corrections
  [C1]-[C5] du DRAFT phase 1, non appliqué, non compilé.
- `~/workspace/pulsar-encoder/bench/take-idr-voie2-recreation-NOTE.md`
  — dossier de faisabilité voie 2 (rejet live démontré), sans patch.
- `~/workspace/pulsar-encoder/bench/take-idr-voie3-nvenc-reconfigure-DRAFT.patch`
  — détour NVENC, stub seul, non appliqué, non compilé.
- `~/workspace/pulsar-encoder/bench/check_idr_voies.py`
  — vérification des ancres des trois voies, **18/18 PASS** sur les
  fichiers lus (branche par défaut ; usage :
  `python3 check_idr_voies.py --pulsar-dir <checkout> --obs-dir <checkout>`).
- `~/workspace/pulsar-encoder/CHANTIER3-IDR-TAKE-2026-12-09.md`
  — ce rapport.
- Inchangé : `~/workspace/pulsar-encoder/bench/take-idr-roi-hook-DRAFT.patch`
  (DRAFT phase 1 — sa partie ROI reste du chantier ROI ; sa partie IDR
  est remplacée par le patch raffiné voie 1, corrections [C1]-[C5]).

## 9. Caveats honnêtes

- Toutes les lignes citées sont celles de la **branche par défaut**
  GitHub (vérifiées par `gh.py get` + `check_idr_voies.py` 18/18).
  Le contenu au pin `bd73b922` (OBS 32.1.2) n'est pas vérifié — les
  numéros de ligne sont à re-vérifier avant application (chaque
  fichier préparé le dit en en-tête).
- Les latences sont des **estimations** (0-1 frame = mécanique du
  code, pas une mesure) ; les durées de reconfigure NVENC et de
  création d'encodeur sont à mesurer sur le PC.
- `NV_ENC_PIC_FLAG_FORCEIDR` est le flag par-frame documenté par
  NVIDIA ; `pic.b_keyframe = 1` est l'API x264 documentée pour forcer
  une IDR. Ni l'un ni l'autre n'a été compilé ni testé ici.
- Le hook voie 3 contient deux `TODO` explicites (branchement de la
  famille d'encodeur et du rate-control dans `OnDualLaneCutCommitted`)
  : les valeurs sont connues au setup (`:6298`, `:6340`), leur
  accessibilité depuis le callback est à vérifier à l'implémentation —
  volontairement laissé en `false` plutôt que deviné.
