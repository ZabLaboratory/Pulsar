# Theseus MVP — egress persistant, remplacement moteur prouvé en local

**Archive MVP (2026-12-11) — supersédé par `theseus-complet.md` et
mergé dans main (`ef2f3a08`) ; le mock ZabAuth ci-dessous est remplacé
par l'endpoint réel prouvé (non déployé, KEK due).**
Statut d'origine : MVP de recherche, branche `Anaïs-Recherche-trinite-theseus`, basé sur
`main` `7343b719`. Implémente le plus petit sous-ensemble de la proposition
`docs/trinity/theseus.md` (11 août 2026) qui prouve la fonction : **une seule
publication RTMP survit au remplacement brutal du moteur de production**.

## Décision stream key : propriété de ZabAuth

Décision de Mathias, 2026-12-11 : « StreamKey propriété de ZabAuth i guess ? »

- **ZabAuth est l'autorité qui détient la stream key.** Ni Pulsar ni Theseus
  ne la possèdent.
- Theseus la **récupère par demande authentifiée au moment de publier**
  (`GET /v1/stream-key?destination=…`, Bearer credential propre à Theseus),
  la garde **en mémoire uniquement** le temps d'établir la publication, ne
  la logge jamais, ne la persiste jamais.
- **Rotation côté ZabAuth** : Theseus re-demande la clé à chaque
  (re)publication ; une rotation entre deux publications est absorbée sans
  redémarrage ni reconfiguration.
- Le moteur Pulsar **ne reçoit jamais la stream key** : il publie en local
  vers Theseus (`rtmp://127.0.0.1:<ingest>/ingest`) avec un identifiant
  d'ingest local sans valeur hors de la machine.
- En VM, ZabAuth réel est inaccessible : `zabauth_mock.py` reproduit le
  contrat (authentification, refus 401 sans auth, rotation) en local,
  documenté comme mock. Aucune clé réelle n'a été utilisée ; la clé mock
  est générée en mémoire, inconnue du harnais de test, rédigée dans les
  artefacts où le récepteur la logge côté plateforme.

Cela tranche le conflit historique noté dans la recherche trinité
(`docs/trinity/theseus.md` « Theseus possède la stream key » vs
`docs/PROTOCOL.md` bearer côté Pulsar/Prism) : **aucun des deux — ZabAuth**.
La migration du modèle actuel (clé détenue côté Pulsar/Prism) vers ce
modèle reste à faire côté produit ; ce MVP prouve le mécanisme d'egress,
pas la migration.

## Interface moteur ↔ Theseus

| | Moteur (Pulsar) | Theseus |
|---|---|---|
| Publie vers | `rtmp://127.0.0.1:11935/ingest`, identifiant local | plateforme, stream key ZabAuth |
| Connaît la stream key | **non** | mémoire seule, le temps du publish |
| Contrat média | H.264 + AAC, paramètres constants pendant le show | vérifie sequence headers AVC/AAC, commit au premier IDR |
| Remplacement | peut mourir (`kill -9`) et redémarrer | maintient la publication, filler pendant le trou, admet le successeur sur frontière de GOP |

Admission d'une génération candidate : sequence headers comparés au contrat
de la première génération (hash SHA-256 tronqué dans les logs), commit au
premier IDR (keyframe NALU), paquets pré-commit droppés et comptés, ancienne
génération supplantée dès le commit. Mode `--strict-contract` : rejet si le
contrat diffère ; par défaut, changement de contrat accepté avec renvoi des
sequence headers avant l'IDR et événement loggé.

Timeline aval monotone : offset par génération, cible de handoff =
dernier timestamp aval + 33 ms ; clamp monotone par type de média.

## Comportement pendant le trou : freeze + silence

Choix implémenté et mesuré, pas prétendu :

- **Vidéo : freeze de la dernière keyframe** — le dernier IDR reçu est
  répété à 2 fps (timestamps aval continus, pas de trou > 500 ms).
- **Audio : silence AAC** — trame AAC-LC 48 kHz stéréo silencieuse répétée
  à cadence normale (1024/48000 s ≈ 21,33 ms).
- Le spectateur voit une image figée et entend du silence ; la session
  plateforme ne tombe pas, aucun reconnect.

## Périmètre MVP / hors périmètre

Dans le MVP : ingest RTMP local H.264/AAC, une génération active, admission
sur GOP, filler freeze+silence, timeline monotone, clé ZabAuth par demande
authentifiée, stats JSON par événement.

Hors périmètre (assumé, comme dans la proposition) : RTMPS/TLS réel et
plateforme réelle (preuves sur récepteur RTMP local, dit comme tel),
changement de codec/résolution/framerate/audio à chaud, panne de Theseus
lui-même, redondance multi-machine, dashboard, relay générique, bonded
RTMP, Data Messages AMF privés `prepare/commit/abort` (le commit est
déclenché par l'IDR + contrat, pas par un protocole de contrôle — à ajouter
si un orchestrateur doit piloter le handoff), continuité VOD/transcodage
côté Twitch/YouTube (exige la preuve plateforme réelle).

## Fichiers

- `trinity/theseus/theseus.py` — cellule d'egress (stdlib Python uniquement)
- `trinity/theseus/zabauth_mock.py` — mock ZabAuth local (VM uniquement)
- `trinity/theseus/test_theseus.py` — 12 tests unitaires
- `trinity/theseus/e2e_theseus.py` — preuve E2E : moteur Pulsar réel
  (tarball Linux), `kill -9`, redémarrage, récepteur plateforme local, 2 runs

## Comment tester

```bash
cd trinity/theseus
python3 -m unittest test_theseus -v          # 12 tests, aucun réseau
python3 e2e_theseus.py                       # 2 runs E2E, 127.0.0.1 uniquement
```

Le harnais E2E exige le tarball Pulsar Linux
(`~/workspace/pulsar-linux/dist-integration/…sans-browser.tar.gz`) et ses
prérequis système (`docs/linux-port/INSTALL.md` + `libavdevice60
libavfilter9 libspeexdsp1 libmbedtls14 libxcb-xinerama0 libxcb-composite0
libpci3`). Artefacts : `run/run{1,2}/` (FLV reçu, logs rédigés, summary.json).
