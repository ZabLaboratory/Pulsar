# Continuum MVP — journal causal, replay, EDL

**Archive MVP — complété puis mergé dans main (`ef2f3a08`), plugin
inerte sans env.** Statut d'origine : MVP implémenté, puis complété le 2026-12-11 — voir [continuum-complet.md](continuum-complet.md) et [continuum-orion-contract.md](continuum-orion-contract.md). MVP d'origine : implémenté sur branche de recherche (`Anaïs-Recherche-trinite-continuum`),
module isolé `trinity/continuum/`, **non câblé** au build Pulsar (ni Windows ni
socle Linux touchés). Proposition d'origine : [continuum.md](continuum.md).

## Frontière Orion / Continuum (tranchée pour ce MVP)

- **Orion décide.** L'intention, l'admission et l'exécution du Take restent chez
  Orion / le moteur. Continuum ne décide jamais, ne refuse jamais un Take, ne
  pilote aucune sortie.
- **Continuum journalise et rejoue.** Il enregistre, dans l'ordre causal :
  l'intention reçue, l'exécution constatée, et le lien aux frames/sorties
  (temps média, source, sortie). Il peut relire cette histoire à l'identique
  (replay), la reprendre après crash, et en exporter un EDL.
- Continuum ne dépend pas du code Orion : l'interface est le schéma
  d'événement ci-dessous. Tout émetteur (Orion, moteur Pulsar, automation,
  outil de test) qui produit ces événements peut alimenter le journal.

## Interface d'ingestion (émetteur → Continuum)

Un événement par fait causal. L'émetteur fournit :

| Champ | Type | Sens |
|---|---|---|
| `media_time_ns` | int64 | temps média du show (ns), non décroissant |
| `wall_time_ns` | int64 | horloge murale unix (ns) au moment du fait |
| `type` | enum | `take`, `mutation`, `marker`, `output_start`, `output_end`, `discontinuity` |
| `intent_id` | string | identifiant de la décision d'Orion à l'origine (vide si sans objet) |
| `output_id` | string | sortie concernée, ex. `PGM` |
| `source_id` | string | source concernée, ex. `CAM07` (identité durable Concordia à terme) |
| `payload` | string | libre, défini par l'émetteur, ex. `transition=cut;frame=1234` |

Continuum ajoute : `seq` (monotone, sans trou, dès 0), `prev_hash`, `hash`
(SHA-256 chaîné sur l'encodage canonique de l'événement). Un `take` doit
porter `intent_id`, `source_id`, `output_id` et, dans le payload, la frame
programme cible : c'est ce qui répond à « quelle décision, sur quelle frame,
pour quelle sortie ? ».

## Garanties du MVP

- **Append-only, atomique par événement** : une ligne par événement, un seul
  `write()` sur fichier `O_APPEND`, `fsync` par append (désactivable).
- **Reprise après kill** : une queue tronquée (append interrompu) est détectée
  (ligne non terminée), tronquée à la réouverture, et signalée
  (`recovered_torn_bytes`). Aucun événement acquitté (append retourné) n'est
  perdu si `fsync` est actif. Une corruption au milieu du journal est
  **rejetée** (rupture de chaîne de hash), jamais silencieusement absorbée.
- **Replay déterministe** : relecture vérifiant séquence, monotonie média et
  chaîne de hash ; curseurs par `seq` et par temps média ; la séquence relue
  est byte-identique à l'originale, `sequence_hash` à l'appui.
- **EDL** : export CMX3600 (non-drop, fps paramétrable, 25 par défaut), un
  segment par `take` jusqu'au take suivant de la même sortie ; commentaire
  `* CONTINUUM source=… output=… take_seq=…` pour un aller-retour exact
  (source, sortie, frames in/out, seq du take). Temps média arrondis à la
  frame la plus proche ; timecode source = timecode record (horloge source
  supposée alignée sur le temps média — Concordia fournira les vrais TC).

## Ce que Continuum ne fait pas

- Décider, admettre ou exécuter un Take (Orion / moteur).
- Conserver les médias : pas d'ISO réel, pas de frame store. L'ISO exige
  Concordia (sources adressées, epochs, buffers) et le matériel associé ;
  Continuum sait seulement *référencer* source/frame/sortie. Documenté hors
  périmètre MVP.
- Piloter une sortie, tenir une publication (Theseus), ni promettre de
  retirer une frame déjà envoyée à une plateforme.
- Multi-sorties indépendantes avancées, transactions d'antenne, résurrection
  Pulsar : étapes 2–3 du MVP recommandé d'origine, hors ce MVP.

## Périmètre MVP livré / hors périmètre

Livré : journal causal typé + chaîné + persistant, reprise crash, replay à
curseurs, export/lecture EDL, CLI `continuum_tool`, tests unitaires, preuve
scriptée (`tools/prove.py` : scénario 600 événements, kill -9 en pleine
écriture, replay comparé, EDL aller-retour, latence d'append p50/p95).

Hors périmètre : câblage au moteur/à Orion (aucun émetteur réel branché),
ISO/frame store (Concordia), portage Windows du module (POSIX uniquement,
build standalone), segments keyframe-aligned, snapshots, multi-writer
(un seul processus écrivain par journal).

## Tester

```bash
cmake -S trinity/continuum -B build-continuum
cmake --build build-continuum
ctest --test-dir build-continuum --output-on-failure
python3 trinity/continuum/tools/prove.py build-continuum/continuum_tool
```
