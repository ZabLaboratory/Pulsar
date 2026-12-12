# Continuum — contrat Orion ↔ Continuum (complet, 2026-12-11)

Statut : implémenté et exercé sur branche `Anaïs-Recherche-trinite-continuum`,
**mergé dans main (`ef2f3a08`) ; le vrai Orion émet désormais les
intents (émetteur socket Unix, inerte sans env, ack p50 0,072 ms,
replay prouvé — voir `max-integration.md`), en plus du harnais.**
Orion est un repo ZabLaboratory séparé (décisions, 16 ADR) : **aucun code
Orion n'est modifié**. Le contrat ci-dessous est la seule interface ; il a
été exercé par un harnais fidèle au contrat (`tools/show_e2e.py`, classe
`WriterClient` emitter `orion`), documenté comme tel — pas par le vrai
Orion, dont le branchement est un chantier Orion séparé, sans merge sans Go.

## Frontière (enforced par le writer, pas seulement documentée)

| Émetteur | Peut émettre | Ne peut pas |
|---|---|---|
| `orion` | `intent`, `abort`, `marker` | `take`, `mutation`, `output_*` (décide, ne prétend pas exécuter) |
| `engine` (plugin pulsar-continuum) | `take`, `mutation`, `output_start`, `output_end`, `discontinuity`, `marker` | `intent`, `abort` (constate, ne décide pas) |
| `iso` | `marker`, `discontinuity` | tout le reste (référence les médias) |
| `replay` | `marker` | tout le reste |

Un événement hors frontière est rejeté par `continuum_writer` avec une
erreur littérale, jamais journalisé.

## Transport

JSON-lines sur socket Unix (0600), un objet plat par ligne, ack par
événement : `{"ok":true,"seq":N,"hash":"…"}` ou `{"ok":false,"error":"…"}`.
Token partagé optionnel (`CONTINUUM_WRITER_TOKEN` côté writer, champ
`token` côté émetteur, jamais journalisé). L'ordre d'arrivée au writer est
l'ordre causal du journal ; le writer est le seul écrivain (flock).

```json
{"emitter":"orion","type":"intent","intent_id":"orion-take-42",
 "output_id":"PGM","source_id":"Scene B","media_time_ns":-1,
 "wall_time_ns":1797011726391809121,"payload":"action=take;transition=cut"}
```

## Sémantique

- **intent** : décision d'Orion avant exécution. `intent_id` obligatoire,
  unique (doublon rejeté), `source_id` = cible attendue, `output_id` =
  sortie. `media_time_ns: -1` = le writer estime le temps média du show
  depuis l'horloge murale écoulée depuis le dernier événement
  (`media_estimated=writer` dans le payload) — Orion ne possède pas
  l'horloge frame du moteur.
- **take** (moteur) : exécution constatée. Si `intent_id` est vide, le
  writer corrèle au plus ancien intent en attente de même `source_id`/
  `output_id` et tamponne `intent_id` + `correlated=writer`. Si le moteur
  fournit `intent_id`, corrélation explicite.
- **abort** : intent annulé par Orion (`pending=1/0` noté), ou intent
  expiré : le writer émet `abort reason=intent_expired` quand l'âge
  **mural** de l'intent dépasse la fenêtre (défaut 30 s,
  `--intent-window-ms`) sans take correspondant. L'expiry est murale, pas
  média : l'âge d'une décision est un fait mural.
- **mutation / marker / output_* / discontinuity** : faits moteur/ISO.
- Temps média régressif : clampé au dernier temps média du journal et noté
  (`media_clamped_from=…`), jamais réordonné ni perdu silencieusement.
- Caps : intent/output/source ≤ 128 o, payload ≤ 8192 o, ligne ≤ 16 Kio,
  caractères de contrôle rejetés (sauf tab/newline/CR échappés).

## Ce qu'Orion doit implémenter pour se brancher

1. Ouvrir le socket writer, s'authentifier si token configuré.
2. Émettre `intent` avant de demander l'exécution au moteur (même
   `source_id` que le nom de scène/source que le moteur rapportera).
3. Émettre `abort` si la décision est annulée avant exécution.
4. Ne jamais émettre de fait d'exécution : c'est le plugin moteur.

Reste à décider (Mathias / chantier Orion) : identité durable des sources
(nom de scène aujourd'hui, `SourceRef` Concordia à terme), fenêtre
d'expiry en production, transport Windows (named pipe).
