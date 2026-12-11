# Concordia — identité média durable + frame store + relay moteur

Implémentation complète de [Concordia](../../docs/trinity/concordia.md)
(proposition Trinity du 11 août 2026). Décisions/preuves :
[docs/trinity/concordia-complet.md](../../docs/trinity/concordia-complet.md),
matériel : [concordia-hardware.md](../../docs/trinity/concordia-hardware.md),
sécurité : [concordia-security.md](../../docs/trinity/concordia-security.md).

Module isolé, Python 3 stdlib uniquement, aucun code partagé Pulsar
touché. Une source n'est pas « l'input 7 du processus A » : `source_id`
stable indépendant du PID/port/protocole, `epoch` sur discontinuité non
réconciliable, frames adressables `(source_id, epoch, essence,
media_time)`, gaps/drops/évictions explicites, audit zéro perte
silencieuse.

## Contenu

- `concordia/model.py` — contrats `SourceRef`, `MediaSample` (essence
  audio/vidéo, DTS), `FrameCursor`, `Gap`.
- `concordia/store.py` — registre + frame store SQLite durable,
  migration depuis le schéma MVP, éviction bornée explicite, `audit()`.
- `concordia/gateway.py` — gateway ffmpeg SRT (passphrase env) et RTMP,
  parser MPEG-TS/PES audio+vidéo (PTS/DTS réels), admission, santé/
  jitter, backpressure bornée, durcissement ingest.
- `concordia/tsmux.py` — muxer MPEG-TS de sortie (PAT/PMT/PES/PCR).
- `concordia/relay.py` — relay live : ingest → identité + frame store →
  egress TS/TCP lu depuis le store, qui alimente l'input
  `ffmpeg_source` du moteur Pulsar. Latence ajoutée mesurée par sample.
- `concordia/interfaces.py` + `include/concordia/interfaces.hpp` —
  contrats matériel SDI/NDI/ST 2110/PTP définis et compilés, refus
  explicite sans matériel, jamais simulés.
- `concordia/cli.py` — `ingest-srt`, `ingest-rtmp`, `relay-srt`,
  `relay-rtmp`, `sources`, `inspect`, `audit`, `interfaces` (JSON).
- `tests/` — 19 tests unittest + test C++ des interfaces.
- `scripts/prove_*.py` — preuves chiffrées : ingest, relay, moteur
  Pulsar réel, SRT (machine UDP), soak longue durée/reconnexions,
  interfaces.

## Tester

```bash
cd trinity/concordia
python3 -m unittest discover -s tests -v
python3 scripts/prove_relay.py --seconds 10
python3 scripts/prove_interfaces.py
# moteur Pulsar réel (tarball Linux requis, voir script) :
PULSAR_EXE=/path/to/pulsar python3 scripts/prove_engine.py --seconds 15
# SRT : machine où UDP passe (PC/VPS), ffmpeg avec libsrt :
python3 scripts/prove_srt.py --seconds 8
# longue durée ~10,5 min avec kills/reconnexions :
python3 scripts/prove_soak.py
```

Notes : SRT = UDP (sandbox VM de dev : `sendto` interdit,
`PermissionError: [Errno 1] Operation not permitted` ; prouvé sur VPS).
Mode probing ffmpeg : complet par défaut (rien perdu, livraison en
rafale après probing) ou `--low-latency` (livraison live, peut perdre
les frames de tête). SDI/NDI/ST 2110/PTP : matériel requis, voir
concordia-hardware.md.
