# Concordia complet — décisions, preuves, limites (2026-12-11)

Branche d'origine `Anaïs-Recherche-trinite-concordia`, sur le MVP `f2a919bf`
(base `main` `7343b719`). Ordre Mathias : « va vraiment au bout et pas
que des MVP ». Module isolé `trinity/concordia/`, aucun code partagé
Pulsar touché. **État 2026-12-12 : mergé dans main (`ef2f3a08`) via
l'intégration trinité max, rien activé par défaut ; Concordia 15/20,
52/52 tests. Suite : `max-integration.md`, `concordia-ndi.md`,
`concordia-ptp2110-soft.md`.**

## Ce qui est complet

1. **Intégration moteur** : relay live ingest → identité durable +
   frame store → egress MPEG-TS/TCP lu depuis le store (live-follow
   par curseur d'insertion) → input `ffmpeg_source` de Pulsar.
   Le store est dans le chemin, pas une archive à côté.
2. **SRT prouvé** sur VPS (UDP interdit en VM de dev), passphrase
   incluse : mauvaise passphrase refusée, 0 sample.
3. **Audio + vidéo** sous une identité (essences, DTS conservé,
   migration du schéma MVP en place).
4. **Interfaces SDI/NDI/ST 2110/PTP** définies et compilées (Python +
   header C++17 g++/MinGW), exigences matériel écrites
   (concordia-hardware.md), refus explicite sans backend.
5. **Reconnexion/epoch durcis + longue durée** : soak multi-sessions
   avec kills, redémarrages gateway, changements de port, audit
   zéro perte silencieuse.
6. **Portabilité Windows** : aucune API POSIX dans le code Concordia
   (grep), header C++ sans API OS, cross-compilation MinGW OK ;
   MSVC non disponible en VM, à vérifier sur le PC.
7. **Revue sécurité ingest** : concordia-security.md, findings corrigés
   + résidus documentés.

## Décisions tranchées en autonomie

- **Egress vers Pulsar en MPEG-TS/TCP loopback** plutôt qu'un plugin
  libobs : zéro risque pour le socle/live du 15 janvier, le moteur
  consomme Concordia comme une source média normale. Un plugin natif
  reste possible derrière le même contrat.
- **Probing ffmpeg** : mode complet par défaut (aucune frame perdue,
  livraison en rafale après probing, latence ajoutée mesurée ~1,5 s
  RTMP) ; `--low-latency` optionnel (livraison live, drift 31 ms en
  SRT, mais ~1 s de frames de tête perdues pendant la détection).
  La latence propre Concordia (store put) est ~0,2 ms p50 : le reste
  est buffering ffmpeg/transport, mesuré et dit comme tel.
- **Saut avant ≤30 s = gap explicite, pas epoch** : la perte ne doit
  pas causer une tempête d'epochs (trouvé par le premier soak sous
  charge : 9 epochs, corrigé). Epoch = régression, discontinuité TS,
  saut >30 s, reconnexion, changement de format.
- **Rate-limit fenêtre 5 s** : les transports bufferisés livrent en
  rafale ; un plafond murale 1 s droppait du média légitime.
- **Audio nominal appris du flux** : le PES AAC ffmpeg packe ~8 frames
  par PES ; la durée nominale audio est apprise du premier delta.

## Preuves mesurées

Tests : **19/19** unittest + test C++ interfaces (g++ run OK, MinGW
cross-compile OK). CTest Pulsar socle Linux : **14/14** (build existant,
module isolé donc non impacté).

Relay sans moteur (RTMP A/V 10 s, mode complet) : vidéo 300/300,
audio 59 PES → 470 frames AAC reçues, 0 drop, 0 gap, audit
`unexplained_holes=0`, décodage ffmpeg exit 0, latence ajoutée
p50 1 492 ms / p95 1 603 ms (buffering ffmpeg inclus, jitter buffer
egress 300 ms inclus), store put p50 ~0,2 ms.

Moteur Pulsar réel (tarball Linux, Xvfb/llvmpipe, 640×360@30 x264,
15 s, sender RTMP → Concordia → Pulsar → RTMP local) : Concordia
450/450 vidéo + 88 audio stockés et forwardés, 0 drop/gap, audit
propre ; Pulsar `outputSkippedFrames=0`, congestion 0, sortie
473 paquets vidéo / 738 audio, span 15,73 s, PTS monotones, gap max
34 ms, audio réel −21,3 dB moyen, décodage exit 0.

SRT sur VPS (ffmpeg BtbN statique, source TS pré-générée en `-c copy`,
loopback, ports de test, nettoyage complet après) : mauvaise
passphrase → sender exit 251, 0 sample ; session relay low-latency
8 s : 206 vidéo + 44 audio stockés/forwardés (tête ~1 s perdue au
probing, dit), 0 drop, jitter PTS 0,47 µs, drift média/murale 31 ms,
latence ajoutée p50 1 119 ms ; reconnexion autre port : même
`source_id`, epoch 0→1, gap `transport_loss` explicite, audit propre.
Note : le build statique johnvansickle segfault en caller SRT
(exit 139, mesuré) ; le build BtbN fonctionne.

Soak longue durée (4 sessions RTMP A/V, gateway redémarré et port
changé à chaque session, sender SIGKILL à 150 s sessions 1–2) :
739 s murales, 18 012 frames vidéo + 3 518 PES audio stockés
(600 s de média), même `source_id`, epochs 0→1→2→3 (`resync`),
3 gaps `transport_loss` explicites, 0 drop backpressure/rate-limit,
jitter PTS 471 µs, audit `unexplained_holes=0`, `hash_failures=0`.

## Limites honnêtes / reste matériel

- SDI/NDI/ST 2110/PTP : aucun matériel, aucun backend, jamais simulé.
  Exigences exactes dans concordia-hardware.md.
- MSVC non testé (VM Linux) ; MinGW cross-compile du header OK,
  Python stdlib portable, scripts de preuve gardés POSIX/Windows.
- Essence déclarée non re-mesurée (pas de parsing SPS) ; passphrase
  SRT visible dans l'argv ffmpeg local ; RTMP sans auth (loopback /
  réseau de confiance). Détail : concordia-security.md.
- Une source par gateway/listener ; échelle 8/16/32 sources = N
  gateways + store partagé, non prouvée à cette échelle.
- Frame store SQLite local : suffisant régie mono-machine, pas un
  store distribué ISO 32 sources.
