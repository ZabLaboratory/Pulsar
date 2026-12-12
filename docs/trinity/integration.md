# Trinité Pulsar — intégration Concordia + Theseus + Continuum (2026-12-11)

**État 2026-12-12 : mergé dans main (`ef2f3a08`) via l'intégration
trinité max — voir `max-integration.md` pour l'état courant
(egress frame-accurate, ZabAuth réel prouvé non déployé, vrai Orion).**
Branche d'origine `Anaïs-Recherche-trinite-integration` : merge commits des trois
branches composantes (`Anaïs-Recherche-trinite-concordia` `83c4c527`,
`Anaïs-Recherche-trinite-theseus` `ddbb46b1`,
`Anaïs-Recherche-trinite-continuum` `30d21bb9`) sur `main` `7343b719`.
Zéro fichier commun entre les trois branches (23 + 7 + 16 fichiers, 0
suppression vs main chacune) : les trois merges sont passés sans conflit.
Aucun fichier du build racine touché, plugin Continuum non câblé au build
racine et inerte sans `PULSAR_CONTINUUM_SOCKET` : le socle Linux et le
chemin live sont inchangés par construction.

## Architecture

```
caméras / émetteurs RTMP|SRT ──► Concordia (gateway + identité durable
                                  + frame store SQLite, egress TS/TCP
                                  lu depuis le store)
                                        │ tcp://127.0.0.1 (ffmpeg_source)
                                        ▼
                              Pulsar moteur gen1 ──► Theseus ingest ──► RTMPS plateforme
                              Pulsar moteur gen2 (hot standby) ──┘   ▲
                                        │ plugin pulsar-continuum   │ stream key
                                        ▼ (socket Unix, ack)         │ (mémoire seule)
                              continuum_writer ──► journal hash-chaîné
                                        ▲
                              Orion (intent/abort/marker seulement)
                              ZabAuth ── GET /api/v1/stream-key ──► Theseus
```

- **Concordia** (`trinity/concordia/`, doc `concordia-complet.md`) :
  continuité temporelle des médias. Identité durable par source logique,
  epochs explicites, gaps explicites, audit zéro perte silencieuse.
  Le store est dans le chemin : l'egress relit le store par curseur.
- **Theseus** (`trinity/theseus/`, doc `theseus-complet.md`) : continuité
  de publication. Une seule session plateforme, bascule hot standby
  automatique (kill ou moteur figé), stream key propriété de ZabAuth,
  jamais connue des moteurs.
- **Continuum** (`trinity/continuum/` + `plugins/pulsar-continuum/`,
  doc `continuum-complet.md`) : histoire causale du show. Journal
  append-only hash-chaîné, écrivain unique, frontière Orion enforced,
  ISO sidecar, replay qui pilote un moteur frais, rétention/compaction.

Frontières : Concordia ne décide rien du show ; le moteur ne connaît ni
la stream key ni Orion ; Orion émet des intentions, le moteur émet des
faits, Continuum les ordonne ; Theseus ne connaît que l'ingest local
authentifié et la clé ZabAuth en mémoire.

## Contrats externes

1. **ZabAuth stream-key** (à implémenter côté ZabAuth, contrat exact dans
   `theseus-complet.md`) : `GET /api/v1/stream-key?destination=…` avec
   service token à scope path → `{destination, stream_key, key_version,
   rotated_at}` + `Cache-Control: no-store` ; rotation opérateur
   `POST /api/v1/stream-key/rotate`, jamais par Theseus. Vérifié
   2026-12-11 : aucun endpoint stream-key n'existe dans ZabAuth/ZabGate
   réels. Client Theseus déjà branché (HTTPS obligatoire hors loopback,
   vérification TLS non désactivable), mock local conforme au contrat.
2. **Orion ↔ Continuum** (`continuum-orion-contract.md`) : orion =
   intent/abort/marker seulement, engine = take/mutation/output/
   discontinuity ; corrélation intent→take par le writer, expiry 30 s,
   doublon d'intent_id rejeté, token optionnel. Exercé par harnais
   fidèle au contrat, pas par le vrai Orion (repo séparé non modifié).
3. **Matériel SDI/NDI/ST 2110/PTP** (`concordia-hardware.md`) :
   descripteurs et contrats C++17/Python compilés, factories = refus
   explicite sans matériel, jamais de fausses frames. Backends à écrire
   le jour du matériel (carte + SDK, licence NDI, infra PTP/grandmaster).

## Preuves par composante (détail dans les docs *-complet.md)

| Composante | Preuve principale | Tests |
|---|---|---|
| Concordia | moteur réel 450/450 vidéo, 0 drop ; SRT sur VPS (mauvaise passphrase = 0 sample) ; soak 739 s, 18 012 frames, audit propre | 19/19 + C++ interfaces |
| Theseus | hot standby gap vidéo 34 ms (kill et figé) ; soak 625 s, 5 kill -9, 1 session, aucun gap > 100 ms ; RTMPS TLSv1.3, certifs invalides rejetés | 21/21 |
| Continuum | show moteur réel 25 événements, 0 perdu/dupliqué ; ISO dérive ≤ 0,3 ms ; replay piloté reproduit takes + couleurs PGM ; rétention 1 h testée | 34/34, CTest 1/1 |

## Vérification d'ensemble (arbre intégré, 2026-12-11)

- Tests des trois composantes rejoués sur l'arbre intégré :
  Concordia 19/19, Theseus 21/21, Continuum CTest 1/1 (34 checks,
  `prove.py` et `prove_complete.py` ALL PASS).
- CTest Pulsar socle Linux : **14/14** (build RelWithDebInfo existant,
  binaires préexistants ; l'arbre intégré ne touche aucun fichier du
  build racine). L'échec `pulsar-offline-probes-linux` vu dans d'autres
  builds sales (filtres linux-compat non enregistrés dans ces builds)
  n'apparaît pas dans ce build et est sans rapport avec la trinité.
- **Scénario bout en bout combiné** (`trinity/integration_e2e.py`,
  tout loopback, récepteur local dit comme tel) : sender RTMP →
  Concordia (store) → moteur gen1 (plugin Continuum actif) → Theseus →
  récepteur ; moteur gen2 en hot standby ; 2 intents Orion corrélés à
  2 takes ; **kill -9 de gen1 pendant la publication**. Résultats mesurés
  (run `~/workspace/trinite/integration-e2e-run1/`) :
  - 1 seule session plateforme, décodage ffmpeg exit 0, PTS monotones ;
  - failover Theseus : gap vidéo **33 ms**, 15 paquets rejoués ;
  - **gap audio 782 ms au failover** (mesuré, pas caché) : le standby
    gen2 était alimenté par un fichier local, pas par la même source
    Concordia que gen1 — les timelines audio des deux moteurs ne sont
    pas alignées. Correctif d'architecture : alimenter le standby
    depuis le même egress Concordia (egress multi-client ou second
    relay sur le même store) ; non implémenté ici ;
  - Concordia : 1 080 samples vidéo + 211 audio stockés,
    `unexplained_holes=0`, `hash_failures=0`, 0 gap ;
  - journal Continuum : 12 événements (2 intents, 4 takes, 2
    output_start, 1 output_end, 3 markers), seq sans trou, chaîne
    vérifiée (`torn_tail=0`), intents corrélés aux takes ;
  - reçu : 958 paquets vidéo / 1 549 audio, span 33,7 s ; les 11 gaps
    vidéo de 0,2 s sont le filler Theseus après l'arrêt volontaire de
    gen2, pas le failover ;
  - aucune stream key dans le log Theseus (mock ZabAuth, clé rédigée
    dans le log récepteur).

## Exploitation

```bash
# Concordia : relay ingest -> store -> egress pour le moteur
cd trinity/concordia
python3 -m concordia.cli --db /tmp/c.db relay-rtmp --name cam-07 \
  --port 1935 --egress-port 12001 --seconds 3600 --audio
# input moteur ffmpeg_source : tcp://127.0.0.1:12001

# Continuum : écrivain unique + journal
cmake -S trinity/continuum -B build-continuum && cmake --build build-continuum
CONTINUUM_WRITER_TOKEN=… build-continuum/continuum_writer \
  --journal /tmp/show.journal --socket /tmp/show.sock
# moteur : PULSAR_CONTINUUM_SOCKET=/tmp/show.sock PULSAR_CONTINUUM_TOKEN=…
build-continuum/continuum_tool verify /tmp/show.journal

# Theseus : egress persistant (clé via ZabAuth, jamais les moteurs)
cd trinity/theseus
THESEUS_ZABAUTH_TOKEN=… THESEUS_INGEST_ID=… python3 theseus.py \
  --ingest-port 1936 --platform-host <plateforme> --platform-port 443 \
  --platform-tls --zabauth-url https://<zabauth> --destination <dest>
# moteurs : stream RTMP vers rtmp://127.0.0.1:1936/ingest, key = ingest id
```

Tester chaque composante : commandes dans les docs *-complet.md.
Tester l'ensemble : `CONTINUUM_BUILD=$PWD/build-continuum
CONTINUUM_PLUGIN_SO=/path/pulsar-continuum.so python3
trinity/integration_e2e.py` (tarball Pulsar Linux sans-browser requis,
voir en-tête du script).

## Revue sécurité transversale

Recoupement des trois revues (`concordia-security.md`, section sécurité
de `theseus-complet.md`, section sécurité de `continuum-complet.md`).
Surface totale : ingest Concordia loopback par défaut (distant = opt-in
+ passphrase SRT par environnement), ingest Theseus loopback authentifié
(comparaison temps constant), egress RTMPS vérifié non désactivable,
ZabAuth HTTPS authentifié, journal 0600 écrivain unique flock, socket
writer locale + token. Rien d'autre n'écoute.

Findings restants, par sévérité :

| Sév. | Finding | État |
|---|---|---|
| Moyenne | Endpoint stream-key ZabAuth : **implémenté et prouvé contre le réel (29/29 E2E derrière ZabGate, RTMPS TLSv1.3 après rotation), non déployé** ; le mock ne doit jamais servir en prod | Reste : Go merge/déploiement + KEK + provision vraie clé ; refresh token Theseus ≤ 1 h |
| Moyenne | Standby non alimenté par la même source Concordia : gap audio 782 ms mesuré au failover combiné | **Corrigé** (branche `Anaïs-Recherche-trinite-max-egress`, `max-egress-frameaccurate.md`) : egress multi-client + bascule frame-accurate, gap audio max 22 ms mesuré sur 5 kill -9 |
| Faible | RTMP ingest Concordia sans auth (loopback/réseau de confiance assumé) ; passphrase SRT visible dans l'argv ffmpeg local | Documenté, assumé |
| Faible | Stream key en `str` Python (effacement non garanti), token ZabAuth en variable d'environnement | Documenté ; durcissement déploiement (credential file ACL/systemd, WER off sous Windows) |
| Faible | Journal sans chiffrement ni signature externe (hash-chain locale seulement) ; token writer bearer local | Documenté ; ancrage externe signé si l'audit l'exige |
| Faible | Constantes de test en dur dans les harnais E2E (loopback uniquement, aucun secret réel) | **Corrigé à l'intégration** : génération par run (`secrets.token_hex`) dans les 4 harnais |
| Info | Theseus ou writer en panne = publication/journal perdus (pas de redondance multi-machine) | Assumé, périmètre trinité |

Grep secrets sur l'arbre intégré (`trinity/`, `docs/trinity/`,
`plugins/pulsar-continuum/`) : 0 clé mock, 0 clé privée, 0 token réel ;
seuls hexadécimaux longs = vecteurs de test SHA-256.

## Limites restantes

- **Matériel** : SDI/PTP/NIC broadcast non prouvés ; NDI backend prêt,
  réel bloqué par la licence Vizrt (Mathias) ; PTP/ST 2110 prouvés en
  logiciel seulement (`concordia-ptp2110-soft.md`) ; GPU/encodeur
  matériel non prouvé ici.
- **Décision/implémentation** : déploiement ZabAuth + KEK (Go séparé,
  endpoint prouvé) ; refresh token Theseus ; plateforme RTMPS réelle
  (continuité VOD/transcodage non garantie par la continuité de
  socket) ; activation du plugin Continuum (mergé, inerte sans env).
  Vrai Orion branché : fait (émetteur inerte sans env, voir
  `max-integration.md`).
  (Egress Concordia multi-client + bascule frame-accurate : fait,
  voir `max-egress-frameaccurate.md`.)
- **Windows/MSVC** : code portable par construction (stdlib, gardes
  POSIX, cross-compilation MinGW pour le natif), **non testé sur
  Windows réel** — à valider sur le PC de Mathias, transport writer
  named pipe à porter.
- **Échelle** : 8/16/32 sources = N gateways + store partagé, non
  prouvé ; ISO in-engine par source vs sidecar actuel.
