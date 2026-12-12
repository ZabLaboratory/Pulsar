# Continuum — complet (2026-12-11) : émetteur moteur, Orion, ISO, replay, rétention, sécurité

Statut : implémenté et prouvé sur branche `Anaïs-Recherche-trinite-continuum`,
**mergé dans main le 2026-12-11/12 (`ef2f3a08`), plugin inerte sans
env, Continuum 15,5/20, CTest 1/1.** MVP : [continuum-mvp.md](continuum-mvp.md).
Contrat Orion : [continuum-orion-contract.md](continuum-orion-contract.md).

## Architecture

```
Orion (décide) ──intent/abort──┐
plugin pulsar-continuum ───────┤  socket Unix 0600, JSON-lines, ack/seq
  (faits moteur, in-process)   ├──> continuum_writer ──> journal v2 chaîné
ISO sidecar ──marker───────────┤    (seul écrivain, flock, corrélation
replay driver ──marker─────────┘     intent→take, expiry, rotation)
```

- **Émetteur moteur réel** : `plugins/pulsar-continuum`, module libobs
  chargé par le moteur. **Inerte sans `PULSAR_CONTINUUM_SOCKET`** (une ligne
  de log) : le livrer ne peut pas changer un show. Activé : callbacks
  frontend (take/output/mutation) + signaux libobs globaux
  (`source_update/rename/filter_add/filter_remove/volume` → mutation),
  file bornée 4096 + thread worker + reconnexion ; un writer mort ne peut
  ni bloquer ni crasher le moteur (drops comptés, `discontinuity` à la
  reconnexion). Horloge média = `obs_get_video_frame_time()` − origine
  `FINISHED_LOADING`. Non câblé au build racine (décision Mathias).
- **Writer** : `trinity/continuum/tools/continuum_writer.cpp`. Frontière
  d'émetteurs enforced, corrélation, expiry, clamp média, rotation.
- **Journal v2** : hash length-prefixed (v1 ambigu si champ contient
  0x1f — finding revue sécurité, corrigé) ; v1 toujours lisible et
  byte-replayable, appends continuent en v2 sur la même chaîne.

## ISO

Enregistrement isolé par source en sidecar pendant le show (un ffmpeg par
flux source, fichier par source), référencé dans le journal
(`emitter=iso;kind=iso_start/stop;file=…`), relu par ffprobe et synchronisé
avec les takes du journal (erreur d'alignement et dérive mesurées, voir
rapport). **Limite honnête** : sidecar sur les flux sources, pas des
sorties ISO in-engine par source (exigerait des vues/outputs libobs par
source + identité Concordia) ; le contrat journal, lui, est le même.

## Replay qui pilote

Le driver de replay relit les takes du journal et pilote un moteur frais
par obs-websocket aux temps média du journal (échelle configurable,
relatif à `output_start`). Preuve : séquence de takes reproduite dans le
journal du second moteur, espacements conformes, couleurs PGM du flux
enregistré identiques segment par segment. Ce n'est pas un replay
byte-identique seulement : l'effet réel est reproduit et comparé.

## Rétention / compaction

Politique : rotation du segment actif à **64 Mio ou 1 h de show**
(`kRotateBytes`/`kRotateMediaNs`), conservation des **24 derniers
segments** (`kKeepSegments`), prune uniquement après ancres fsyncées dans
le manifeste (`<journal>.manifest` : seq range, head hash, sha256 fichier
par segment). Le suffixe retenu se vérifie sur l'ancre du segment pruné
(`verify-anchored`, `verify-manifest`). Split byte-preserving
(`compact_split`) : aucun événement réécrit, hashes d'origine conservés.
Mesuré : 1 h à 25 événements/s = 90 000 événements = 19 648 237 o
(218,3 o/événement) ; un show réel émet des ordres de grandeur de moins
(25 événements pour ~22 s de show prouvé, mutations incluses).

## Revue sécurité journal (findings)

Corrigés et testés :
1. Hash v1 ambigu (séparateur 0x1f dans un champ) → v2 length-prefixed,
   0x1f rejeté à l'ingestion.
2. Journal créé 0644 → **0600** ; socket writer 0600 ; token optionnel.
3. Symlink au chemin du journal suivi → **refusé** (`O_NOFOLLOW`, lecture
   et écriture), fichier non régulier refusé.
4. Deux écrivains concurrents → **flock exclusif**, second refusé.
5. Champs/lignes non bornés → caps (128/128/128/8192, ligne 16 Kio),
   flood sans newline coupé côté writer.
6. Parse laxiste (`stoull` partiel, escapes inconnus, hash non hex) →
   parse strict + ré-encodage canonique byte-identique exigé à la lecture.
7. Écriture partielle puis append suivant → journal marqué broken,
   appends refusés jusqu'à réouverture (récupération torn tail).
8. Manifeste : path traversal (`../`) rejeté, clés inconnues rejetées,
   prune sans ancre durable impossible par construction.
9. Frontière Orion/moteur enforced au writer (voir contrat).

Documentés, non corrigés ici :
- Le journal n'est pas chiffré ni signé par une clé externe : la chaîne
  SHA-256 prouve l'intégrité interne, pas l'authenticité face à un
  attaquant qui réécrirait tout le fichier + manifeste. Ancrage externe
  (hash de tête publié/signé) = décision produit.
- Token writer = bearer local partagé, pas d'identité par émetteur.
- `seen_intents` en mémoire writer : borné par la durée du show.

## Portabilité Windows

Lib journal : couche plateforme Windows (`CreateFile` share-mode 0 =
verrou écrivain, `WriteFile`, `FlushFileBuffers`, rename atomique).
Compilé en local avec **mingw-w64** (lib + tool, `.exe` produit).
**MSVC impossible en VM : non prouvé**, à valider sur le PC de Mathias.
Transport writer/plugin : Unix-socket uniquement ; plugin inerte sur
Windows, writer non construit sur Windows (named pipe = port à faire,
documenté, pas simulé). Durabilité rename NTFS ≠ fsync dir POSIX.

## Tester

```bash
cmake -S trinity/continuum -B build-continuum
cmake --build build-continuum
ctest --test-dir build-continuum --output-on-failure
python3 trinity/continuum/tools/prove.py build-continuum/continuum_tool
python3 trinity/continuum/tools/prove_complete.py build-continuum
# show réel (tarball Pulsar Linux + plugin compilé, voir show_e2e.py) :
CONTINUUM_BUILD=$PWD/build-continuum CONTINUUM_PLUGIN_SO=/path/pulsar-continuum.so \
  python3 trinity/continuum/tools/show_e2e.py
```
