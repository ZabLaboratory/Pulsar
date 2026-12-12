# Concordia MVP — décisions, périmètre, preuves

**Archive MVP (2026-12-11) — supersédé par `concordia-complet.md` et
mergé dans main (`ef2f3a08`).** Branche d'origine `Anaïs-Recherche-trinite-concordia`, basée sur `main`
`7343b719b8b998e88e128d25fdd467bc44afbdf8` (vérifiée le 2026-12-11).
Implémente le plus petit Concordia qui prouve la fonction de
[concordia.md](concordia.md). Aucun code partagé touché : module nouveau
isolé `trinity/concordia/`, ni Windows ni socle Linux impactés, zéro CI.

## Décisions

1. **Langage : Python 3 stdlib** pour le MVP (SQLite intégré, `unittest`,
   ffmpeg en sous-processus). Le repo est C++17, mais brancher du C++ dans
   le CMake racine risquait le socle Linux/Windows pour un prototype dont
   la question est sémantique (identité/epoch/gaps), pas la performance.
   Le contrat (`model.py`) est la spécification à porter en C++ si le MVP
   est adopté ; les payloads et PTS sont réels, rien n'est simulé.
2. **Registre + frame store : un fichier SQLite** (WAL,
   `synchronous=NORMAL` : durable au redémarrage du processus, le contrat
   Concordia ; seul un crash OS peut perdre les dernières transactions).
   Index primaire `(source_id, epoch, media_time_us)`, payload en blob,
   `payload_locator = sqlite://samples/<source>/<epoch>/<media_time>`.
3. **Identité** : `register_source(logical_name, …)` est idempotent.
   Même nom logique depuis un autre worker/port/protocole → même
   `source_id`. Changement de format (`format_hash` différent) → epoch+1,
   même identité. Reconnexion après session précédente → gap
   `transport_loss` explicite sur l'ancien epoch, epoch+1 (`resync`) :
   le trou entre sessions est inconnaissable, donc non réconciliable.
4. **Discontinuités en flux** : régression PTS, saut PTS > 1 s, rupture de
   continuity counter TS → epoch+1 + gap enregistré. Saut de séquence
   (delta > 1,5× durée nominale) → gap `sequence_skip` avec
   `missing_count` mesuré, pas d'epoch (réconciliable).
5. **Backpressure** : file bornée reader→writer ; plein = drop compté et
   gap, jamais de mémoire non bornée, jamais de drop silencieux.
6. **Éviction** : bornes frames/octets par source, plus ancien d'abord,
   gap `eviction` + watermark `evicted_up_to_media_time_us` : un lecteur
   distingue « évincé » de « jamais existé ».
7. **Admission** : codec hors liste autorisée → `admission_state=rejected`
   et refus explicite. Santé : `ok/degraded/lost` + jitter (écart-type
   des deltas PTS) persistés dans le registre.

## Périmètre MVP / hors périmètre

Dans le MVP : modèle complet (`SourceRef`/`MediaSample`/`FrameCursor`/
`Gap`), registre durable, epochs, frame store indexé + lecture par
curseur/range, éviction bornée, gaps explicites, admission, santé/jitter,
backpressure, gateway ffmpeg SRT **et** RTMP (listener), parser
MPEG-TS/PES maison (PTS 90 kHz réels, payloads Annex B stockés tels quels).

Hors périmètre, et pourquoi :

- **SDI / NDI / ST 2110 / PTP / genlock** : exigent du matériel absent de
  la VM. Documentés comme tels, jamais simulés. `clock_domain` est déjà
  porté par `SourceRef` (`rtmp-mpegts-pts-90k`, `srt-mpegts-pts-90k`,
  demain `ptp:<domaine>`).
- **Audio** : essence vidéo seule au MVP ; `essence_set` accepte déjà
  d'autres essences, le parser ne retient que les PES vidéo (0xE0–0xEF).
- **Redondance de legs** : champ `redundant_legs` porté, pas de logique
  de sélection/failover (étape pilote 16 sources du README Trinity).
- **Frame store compressé/distribué, quotas multi-tenant** : blob SQLite
  local ; suffisant pour prouver l'adressage, pas pour 32 sources ISO.
- **Intégration libobs/Pulsar** : aucune. Concordia prouve d'abord que
  l'identité survit au worker ; le branchement production est une décision
  séparée (le falsificateur libobs de l'étape 0 reste ouvert).

## Interface exposée à Continuum / Theseus

Concordia expose, en lecture comme en écriture :

- `register_source(logical_name, clock_domain, essence_set, transport)`
  → `SourceRef` stable ; `get_by_name`, `list_sources`, `epoch_history`.
- `put_sample(MediaSample, payload)`, `get_sample(FrameCursor)`,
  `read_range(source_id, epoch, from_us, to_us)`, `next_cursor`,
  `count_samples` : **c'est l'interface Continuum** — un commit peut
  référencer des `FrameCursor` et retrouver les frames exactes, ou
  prouver leur absence (gap/éviction explicites via `gaps(source_id)`).
- `bump_epoch(source_id, reason)`, `record_gap`, `update_health` :
  **c'est l'interface Theseus/gateways** — une génération candidate
  s'enregistre sous le même nom logique, hérite de l'identité, et sa
  discontinuité est un epoch, pas une nouvelle source.
- CLI JSON : `ingest-srt`, `ingest-rtmp`, `sources`, `inspect`.

`ProductionCommit` reste côté Continuum : Concordia fournit les curseurs
et la preuve média, pas la décision.

## Preuves mesurées (VM, CPU uniquement, 2026-12-11)

Tests : **10/10** (`python3 -m unittest discover -s tests`) — identité
stable après redémarrage + changement de transport, epoch sur changement
de format, lecture curseur/range, doublon rejeté, éviction bornée
explicite, gap de séquence, backpressure comptée, discontinuité gateway
→ epoch+gap, admission refusée, parser TS/PES.

Ingest réel RTMP (`scripts/prove_ingest.py --seconds 6`, ffmpeg
testsrc2 640×360@30 → libx264 → RTMP → gateway processus séparé) :

| Mesure | Session 1 | Session 2 (autre port) |
|---|---|---|
| Frames reçues / stockées | 180 / 180 | 60 / 60 |
| Drops backpressure | 0 | 0 |
| Gaps | 0 | 1 (`transport_loss`) |
| Epoch | 0 | 1 (même `source_id`) |
| Span média | 5 967 000 µs | 1 967 000 µs |
| Delta PTS moyen / min / max | 33 335 / 33 000 / 34 000 µs | 33 339 / 33 000 / 34 000 µs |
| Écart-type delta (jitter PTS) | 472 µs | 473 µs |
| PTS monotones | oui | oui |

Relecture par un autre processus : 180/180 frames relues par curseur,
hashes SHA-256 vérifiés, séquences contiguës, 1 498 375 octets de payload.
Identité stable à travers processus et port : **oui**. Epoch avancé à la
reconnexion : **oui**.

Limites honnêtes de la preuve :

- **SRT non prouvé dans cette VM** : UDP interdit par le sandbox
  (`PermissionError: [Errno 1] Operation not permitted` au bind UDP ;
  caller ffmpeg SRT : `Connection to srt://… failed: Input/output
  error`). Le listener SRT est implémenté (même gateway, même parser) et
  doit être re-prouvé sur une machine où UDP passe. RTMP/TCP est le
  fallback prévu.
- **Dérive média vs horloge murale non significative via ce gateway** :
  le listener RTMP ffmpeg bufferise puis livre en rafale (span d'arrivée
  mesuré 0,70 s pour 5,97 s de média). Les PTS média sont cohérents et
  monotones — c'est le contrat Concordia — mais la relation
  source↔production devra être mesurée avec un gateway sans buffering
  (SRT/UDP ou natif).
- Quantification delta 33/34 ms : timestamps FLV à la milliseconde,
  pas un défaut Concordia.
- Une seule source, 640×360, 6 s : aucune prétention d'échelle
  (8/16/32 sources = étapes suivantes du README Trinity).
