# Voie 2 — Recréation d'encodeur au Take : dossier de faisabilité

**Date :** 2026-12-09. **Statut :** analyse seule, aucun code écrit, aucun
patch. **Verdict : rejetée pour le live** (démonstration ci-dessous) ;
conservée uniquement comme option « entre deux lives » (recréation au
démarrage, qui existe déjà).

## 1. Principe

Au `TakeCommitted` : détruire l'encodeur vidéo courant et en créer un
neuf avec les mêmes réglages. Un encodeur neuf émet une IDR sur sa
première frame — l'IDR « au Take » est obtenue par construction, sans
aucun patch libobs (zéro code dans le fork, stub seul).

## 2. Pourquoi c'est impossible en cours de live — preuve par le code

Trois verrous libobs, tous vérifiés le 2026-12-09 sur la branche par
défaut (ZabLaboratory/obs-studio) :

### Verrou A — on ne peut pas changer d'encodeur sur une sortie active

`libobs/obs-output.c:1024-1030` (`obs_output_set_video_encoder2`) :

```c
if (active(output)) {
    blog(LOG_WARNING,
         "%s: tried to set video encoder on output \"%s\" "
         "while the output is still active!",
         __FUNCTION__, output->context.name);
    return;
}
```

Même garde pour `obs_output_remove_encoder` (`:995-996` : `if
(active(output)) return;`). Le swap à chaud est **refusé
silencieusement** par libobs. Il n'y a pas de chemin « remplacer
l'encodeur sans arrêter la sortie ».

### Verrou B — il faut donc arrêter les TROIS sorties

L'encodeur unique est attaché aux trois sorties (stub :6380-6388) :
`recordOutput`, `streamOutput`, `replayOutput` — encode-once / fan-out.
Les trois doivent être arrêtées avant le swap, puis redémarrées :

| Étape | Coût estimé (à mesurer sur PC) | Conséquence visible |
|---|---|---|
| `obs_output_stop` × 3 + attente d'inactivité | Le stub possède déjà `stop_output_and_wait` (:3621-3632) : poll 20 ms × 50 = **jusqu'à 1 s par sortie**, `force_stop` au-delà (perd le fragment final du muxer) | Trou dans le flux |
| `obs_encoder_release` + `obs_video_encoder_create` | x264 : `x264_encoder_open` ~10-100 ms ; NVENC : session + textures D3D11 ~100 ms-1 s (à mesurer) | Trou dans le flux |
| Ré-attache aux 3 sorties + `obs_output_start` × 3 | RTMP : reconnexion **1-3 s** ; enregistrement : **nouveau fichier** (split) ; replay buffer : **reset** (historique perdu) | Coupure visible par les viewers, VOD coupée, replay vidé |
| Premier paquet | libobs n'envoie rien avant la première keyframe (`obs-encoder.c:1272` « always wait for first keyframe ») — bon point : la reprise est propre, mais elle part d'un état neuf (timestamps, VBV, références) | Re-buffering côté lecteur |

**Bilan : blackout de l'ordre de la seconde au minimum, plus
reconnexion RTMP ; perte = toutes les frames de l'intervalle
(dizaines à centaines à 60 ips) + coupure visible + split
d'enregistrement + perte du replay buffer.** Pour un Take — une
opération censée être invisible — c'est un non-sens : la « solution »
coûte plus cher que le problème (une IDR décalée de quelques frames).

### Verrou C — l'audio et la synchro ne suivent pas gratuitement

Les encodeurs audio (N pistes, issue #168, stub :6393-6400) ne sont
pas touchés, mais la vidéo repart d'un encodeur neuf : nouveaux
timestamps, nouvel état d'interleaving. L'interleaver libobs
re-synchronise sur la première keyframe vidéo, mais le décalage
A/V pendant la coupure et la reprise est à mesurer — un risque de
plus, sans bénéfice.

## 3. Séquence exacte (si jamais implémentée hors-live)

```
TakeCommitted (ou mieux : entre deux lives, stream arrêté)
  1. stop_output_and_wait(streamOutput)   // existe, stub :3621
  2. stop_output_and_wait(recordOutput)
  3. stop_output_and_wait(replayOutput)
  4. obs_encoder_release(videoEncoder)    // ref setup, stub :7154
  5. videoEncoder = obs_video_encoder_create(encoderId, "PulsarVideoEnc",
                                             vEncSettings, nullptr)  // :6357
     (+ repli x264 si échec, :6358-6372 — à dupliquer)
  6. obs_output_set_video_encoder(record/stream/replay, videoEncoder)
  7. obs_output_start(stream/record/replay) // + gestion des refus (:7536…)
  8. vérifier : première keyframe reçue, PTS cohérents, pas de fuite
     (l'ancien encodeur doit être à refcount 0, sinon fuite mémoire)
```

Points de vigilance : le `videoEncoder_` non-possédant (voie 1, hunk
6) doit être effacé avant le release et reposé après le create ;
`obs_encoder_set_video(videoEncoder, encoderVideo)` (:6628) doit être
rejoué sur le nouvel encodeur ; les réglages `vEncSettings` doivent
être conservés (ils sont `obs_data_clear`és sur le chemin de repli
x264, :6369) ; la télémétrie (`g_runtimeTelemetry`, `videoEncoder_`
:2770) doit être mise à jour ou elle échantillonnera un encodeur mort.

## 4. Coût / risque / latence

| Critère | Voie 2 |
|---|---|
| Code | Stub seul (~80-120 lignes : stop/start × 3, create, ré-attache, gestion d'erreurs, mise à jour télémétrie). Zéro patch libobs. |
| Coût runtime par Take | **Secondes** de blackout (voir §2) — pas des ms. |
| Frames perdues | Toutes celles de l'intervalle stop → restart (dizaines à centaines) + frames en vol dans l'ancien encodeur (flush EOS jamais joué : `nvenc_destroy` :1029-1034 envoie EOS seulement à la destruction propre, pas en cas de `force_stop`). |
| Risque | Élevé : RTMP reconnect (viewers), split d'enregistrement, perte replay buffer, fuite de ref si le release est mal ordonné, A/V désync à la reprise, crash si un callback (télémétrie, multi-stream) touche l'ancien encodeur. |
| Maintenance | Faible (stub seul, pas de fork), mais le code ne servirait jamais en live : du code mort en pratique. |
| Encode-once / fan-out | Préservé *in fine* (un seul encodeur à la fois), mais **brisé pendant** l'opération : `pulsar-multi-stream` partage l'encodeur ; pendant le swap il n'y a plus d'encodeur du tout. |
| Conditions de succès | Stream arrêté. C'est-à-dire : hors-live uniquement. |

## 5. Alternative : recréation seulement si GOP long insuffisant

Non. Le GOP long + scenecut (chantier 1, voie par défaut) échoue
« doucement » : une IDR décalée de quelques frames, ou un faux
positif de scenecut. La recréation échoue « durement » : secondes de
coupure. On ne remplace pas un échec doux par un échec dur. Si le GOP
long s'avère insuffisant sur le PC, la réponse est la voie 1 (patch
62) ou la voie 3 (détour NVENC), pas la voie 2.

**Seul usage légitime de la recréation : au démarrage / entre deux
lives** — par exemple pour changer de famille d'encodeur ou de
résolution entre deux segments. Ce chemin existe déjà (setup :6357,
teardown :7154) ; il n'y a rien à construire pour le Take.

## 6. Test de validation (pour confirmer le rejet, si Mathias l'exige)

Sur PC Windows, stream RTMP local + enregistrement + replay actifs :
100 Takes avec recréation, mesurer (a) durée stop→restart par sortie,
(b) frames perdues (compteur de frames du flux), (c) temps de
reconnexion RTMP vu par le lecteur, (d) nombre de fichiers
d'enregistrement produits, (e) état du replay buffer après chaque
Take, (f) fuites (refs encodeur). Critère d'acceptation live :
blackout < 1 frame — **attendu : échec**, ce qui clôt la voie.

## Ancres vérifiées

- `libobs/obs-output.c:1024-1030` set_video_encoder refuse si actif ;
  `:995-996` remove_encoder idem ; `:967-989` remove internal.
- `libobs/obs-encoder.c:1272` « always wait for first keyframe ».
- Stub : `stop_output_and_wait` :3621-3632 ; create :6357 ; attache
  :6380-6388 ; release :7154-7156 ; `obs_encoder_set_video` :6628 ;
  audio N pistes :6393-6400.
- `plugins/obs-nvenc/nvenc.c:1029-1034` EOS au destroy propre.
