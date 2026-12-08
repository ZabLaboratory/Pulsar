# Autorité de switch en live — position de Pulsar

> **Dernière vérification : 2026-12-08. Pulsar 3.0.2, 0 issue ouverte.**
> Décision canonique (texte intégral, portée par Orion) :
> [Orion `docs/architecture/switch-authority.md`](https://github.com/ZabLaboratory/Orion/blob/main/docs/architecture/switch-authority.md).
> Ce document est le résumé côté Pulsar ; en cas de divergence, le document
> Orion fait foi.

## Décision

**Orion décide. Pulsar exécute. Prism transmet. Personne d'autre ne commande.**

| Rôle | Propriétaire | Ce qu'il fait |
|---|---|---|
| Décideur | Orion | Admet la capsule signée, exécute Blue, publie le desired Program/Preview (`orion.scene-control.v1`, `take-on-air` / `prepare-preview` via `scene-intent`). |
| **Exécutant** | **Pulsar (ce repo)** | Exécute le Take à la frontière de frame (`pulsar.scene-switch.v1` : Prepare → Take → Abort). Seul auteur de `TakeCommitted` et du `role_map`. |
| Transmetteur | Prism | Transmet l'intention de l'opérateur à Orion (`scene-intent` via ZabGate). Affiche l'état. |
| Préparateur | Solar / Vision | Prépare le rendu de la scène (frame cachée, acquittement). |

## Ce que ça change pour Pulsar

- `pulsar.scene-switch.v1` est un contrat **d'exécution**, pas de décision :
  il ne dit pas quelle scène passe à l'antenne, ni quand. La décision vient
  d'Orion (`take-on-air` / `prepare-preview`).
- Pulsar n'accepte un ordre de Take que d'un **hôte authentifié sur sa
  WebSocket loopback** (voir `docs/PRISM-EMBEDDING.md` §1). Prism ne doit
  pas commander un Take Pulsar en contournant Orion.
- **Sans `TakeCommitted`, le switch n'a pas eu lieu** — même si une UI
  l'affiche. `TakeCommitted` et son identité de frame sont la seule preuve
  d'un switch.
- `orion.lane-commit.v1` (coordination côté Orion) et `pulsar.scene-switch.v1`
  (exécution média) sont deux contrats distincts : ne pas les confondre, ne
  pas les fusionner.

## Conséquences normatives

1. **Interdiction :** aucun chemin Prism → Pulsar Take direct. Toute
   commande de Take passe par `scene-intent` Orion.
2. **Correction Orion #398 (P0) :** tant qu'elle est ouverte, un
   `prepare-preview` peut projeter sur le fil de l'antenne côté Orion — ce
   n'est pas un défaut Pulsar, mais Pulsar est le dernier maillon qui commit
   la frame : observer `TakeCommitted` reste la preuve.
3. **Preuve :** un test de bout en bout (Orion → Solar → Pulsar) doit
   échouer si un `prepare-preview` produit un delta sur le fil de
   l'antenne, et si un Take est émis sans `scene-intent` admis.
