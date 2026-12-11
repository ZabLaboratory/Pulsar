# Concordia MVP — identité média durable + frame store

Implémentation MVP de [Concordia](../../docs/trinity/concordia.md)
(proposition Trinity du 11 août 2026). Décisions, périmètre et preuves :
[docs/trinity/concordia-mvp.md](../../docs/trinity/concordia-mvp.md).

Module isolé, Python 3 stdlib uniquement (aucune dépendance, aucun code
partagé avec le reste de Pulsar touché). Une source n'est pas « l'input 7
du processus A » : `source_id` est stable et indépendant du PID, du port
et du protocole ; `epoch` change à chaque discontinuité non réconciliable ;
les frames sont adressables par `(source_id, epoch, media_time)` ;
gaps/drops/évictions sont explicites.

## Contenu

- `concordia/model.py` — contrats `SourceRef`, `MediaSample`,
  `FrameCursor`, `Gap`, états d'admission/santé, discontinuités.
- `concordia/store.py` — registre durable + frame store SQLite
  (survit au redémarrage du processus), éviction bornée explicite.
- `concordia/gateway.py` — gateway ffmpeg (SRT ou RTMP listener),
  parser MPEG-TS/PES (PTS réels 90 kHz), admission, santé/jitter,
  backpressure bornée à drops comptés.
- `concordia/cli.py` — `ingest-srt`, `ingest-rtmp`, `sources`, `inspect`.
- `tests/test_concordia.py` — 10 tests stdlib `unittest`.
- `scripts/prove_ingest.py` — preuve d'ingest réel chiffrée (JSON).

## Tester

```bash
cd trinity/concordia
python3 -m unittest discover -s tests -v
python3 scripts/prove_ingest.py --seconds 6 --port 12010
python3 -m concordia.cli --db /tmp/concordia.db sources
```

Note : SRT est en UDP. Dans la VM de développement, les sockets UDP sont
interdites par le sandbox (`PermissionError: [Errno 1] Operation not
permitted`), la preuve d'ingest y est donc faite en RTMP/TCP. Le listener
SRT est implémenté et doit être re-prouvé sur une machine où UDP passe.
SDI/NDI/ST 2110/PTP matériel : hors MVP, exigent du matériel, jamais
simulés.
