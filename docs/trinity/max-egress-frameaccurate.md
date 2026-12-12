# Trinité Pulsar — egress Concordia multi-client + bascule frame-accurate (2026-12-11)

**État 2026-12-12 : mergé dans main (`ef2f3a08`), rien activé par défaut.**
Branche d'origine `Anaïs-Recherche-trinite-max-egress`, base
`Anaïs-Recherche-trinite-integration` `13291b07`. Ferme le principal
enseignement de l'intégration : le gap audio de **782 ms** au failover
combiné, causé par un standby alimenté par une autre source que le
primaire. Aucun fichier du build racine touché, rien activé par
défaut, zéro CI volontaire.

## Concordia : egress multi-client, une seule timeline

`RelayEgress` servait un seul client à la fois (`listen(1)`, accept
séquentiel) : le standby ne pouvait pas être alimenté par la même
source. Maintenant :

- **Thread par client**, borné (`max_clients=8` par défaut, refus
  comptés), isolation des clients lents (timeout d'envoi 2 s, seul le
  client fautif est déconnecté), `TCP_NODELAY`.
- **Horloge de playout partagée par epoch** : l'ancre
  (mur d'origine / média d'origine) est posée une fois, par le premier
  client qui voit l'epoch, à l'arrivée du sample + jitter buffer.
  Chaque client envoie donc le même sample au même instant mural avec
  le même PTS — primaire et standby encodent les mêmes frames sur la
  même timeline, même identité `source_id`.
- **Jonction `live-keyframe`** (défaut du relay) : un client qui
  rejoint en cours de flux démarre au prochain IDR, audio antérieur à
  cet IDR jeté et compté (`join_dropped`). `beginning` (replay) et
  `live` (legacy) restent disponibles.
- **Audio frame-accurate à l'egress** : le store garde un sample par
  PES (~8 trames AAC, 170 ms, regroupées par ffmpeg à l'ingest).
  L'egress découpe en trames ADTS individuelles, un PES par trame à
  cadence 21,333 ms, pacing par trame. Un PES audio toutes les 170 ms
  désynchronisait l'audio OBS de plusieurs secondes (mesuré).
- Stats par client (`clients_detail` : forwarded A/V, join_dropped,
  join_media_time) en plus des agrégats historiques.

## Theseus : bascule frame-accurate, offsets par essence

Ancien comportement : replay du GOP standby à `last_egress+33`.
Continuité PTS, mais la timeline aval recule en latence de l'âge du
GOP à **chaque** remplacement (~2 s avec keyint 60), et tout skew
A/V du moteur standby devient un trou.

Nouveau comportement, quand primaire et standby portent le même temps
média au même instant mural (même source Concordia) :

- **Corrélation murale médiane** des arrivées vidéo standby récentes
  (1 s) contre la référence active : cible IDR = instant équivalent
  du GOP standby sur la timeline aval existante. L'audio déjà entendu
  est jeté, la vidéo est rejouée depuis l'IDR (chaîne de référence)
  avec PTS clampés monotones. La timeline ne dérive pas : les
  remplacements répétés n'accumulent plus de latence.
- **Offset par essence** : un moteur peut timestamp son audio avec
  des secondes de skew vs sa vidéo à la jonction (mesuré jusqu'à
  3,0 s). L'audio standby est aligné par sa propre corrélation
  (`audio_shift_ms` journalisé), ce qui restaure la synchro A/V aval
  au lieu de jeter des secondes d'audio comme périmé.
- **Repli legacy explicite** si la corrélation est invalide (source
  standby non alignée, filler actif) : replay à `last+33`, mode
  journalisé à chaque bascule (`alignment`, `timeline_shift_ms`,
  `dropped_audio_replay`, `clamped_video_replay`).
- **Audio standby périmé** : un paquet audio hors fenêtre est jeté
  seul, il ne détruit plus le GOP vidéo pré-bufferé.
- **Filler de trou audio en régime établi** : si la vidéo active
  continue mais l'audio décroche > 500 ms, silence AAC injecté à
  cadence jusqu'à la timeline vidéo (remplissage rétroactif en PTS) ;
  l'audio actif qui reprend en retard est jeté, pas compressé. Seuil
  500 ms parce que l'audio moteur arrive en rafales (~150 ms de
  silence d'arrivée, PTS continus) : remplir plus tôt remplacerait du
  vrai audio par du silence (117 déclenchements mesurés à 150 ms).

Limite physique : la continuité audio est à la trame AAC près
(1024 échantillons, 21,333 ms à 48 kHz). Le sous-échantillon
exigerait décodage/ré-encodage dans Theseus, hors périmètre. Le
replay vidéo répète le contenu du GOP en PTS compressés (clamp
+1 ms/frame) : pas de trou, mais une répétition brève à l'écran,
bornée par l'âge du GOP au moment du kill.

## Preuve bout en bout (`trinity/max_e2e.py`)

Sender RTMP → Concordia (store, egress multi-client) → **deux moteurs
Pulsar sur le même egress** (actif + standby) → Theseus → récepteur
RTMP local. Kill -9 de l'actif en pleine publication, remplacement
par un nouveau moteur alimenté par le même egress, répété. Journal
Continuum vérifié, audit Concordia propre, 1 session plateforme.

Résultats et chiffres : voir le rapport
`TRINITE-MAX-EGRESS-FRAMEACCURATE-2026-12-11.md` (workspace) —
gap audio max **22 ms** (avant : 782 ms), gap vidéo max **34 ms**,
bascules toutes `frame-accurate`.

## Comment tester

```bash
(cd trinity/concordia && python3 -m unittest discover -s tests -v)  # 21
(cd trinity/theseus && python3 -m unittest test_theseus -v)          # 28
# bout en bout (tarball Pulsar Linux sans-browser + plugin Continuum) :
MAX_CYCLES=5 MAX_STEADY_SECONDS=8 python3 trinity/max_e2e.py /tmp/max-e2e
# soak >= 10 min avec pannes injectées :
MAX_CYCLES=5 MAX_SOAK_SECONDS=540 python3 trinity/max_e2e.py /tmp/max-soak
```
