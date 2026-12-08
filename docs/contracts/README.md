# Pulsar — contrats

> Préparé localement le 2026-12-08 (docs-rework, non mergé). Dernière
> vérification : 2026-12-08. Version : 3.0.2.

## `pulsar.scene-switch.v1` — le contrat de switch (exécution)

- **Rôle :** exécution du switch média. `Prepare` → `Take` → `Abort`.
- **Propriétaire :** Pulsar (`pulsar-scene-switch` vendor, via
  `CallVendorRequest`). Seul auteur de `TakeCommitted` et du `role_map`.
- **Garanties :** identités de commande/intention, révisions, ordre, rejet
  des commandes périmées, retries idempotents, commit atomique à la
  frontière de frame.
- **Ce qu'il ne fait pas :** il ne décide pas quelle scène passe à
  l'antenne, ni quand. La décision vient d'Orion (`take-on-air` /
  `prepare-preview`, contrat `orion.scene-control.v1`). Voir
  `../SWITCH-AUTHORITY.md`.
- **Référence dans le repo :** `scripts/contracts/scene_switch_v1/README.md`,
  `docs/PROTOCOL.md#scene-switch-runtime-vendor-v1`.

## Contrat d'embedding — `docs/PRISM-EMBEDDING.md`

- L'hôte est un client WebSocket. Pas de FFI libobs, pas de chargement de
  plugin ou de CEF dans l'espace d'adressage de l'hôte.
- Vérification SHA-256 du manifeste de release avant activation ; un binaire
  non vérifié n'est jamais activé. Un répertoire runtime privé par instance ;
  pas de réutilisation d'un répertoire entre enfants vivants.
- Ne pas aplatir l'arborescence, ne pas mélanger deux révisions, pas de
  natif dans `app.asar`, pas de cohabitation avec `obs-browser.dll` amont.
- Un bump de lockfile ne prouve pas que l'exécutable a changé : vérifier la
  version rapportée par le binaire et le manifeste.

## Contrats voisins (hors de ce repo, à ne pas redéfinir ici)

| Contrat | Propriétaire | Relation avec Pulsar |
|---|---|---|
| `orion.scene-control.v1` | Orion | Décision de scène (desired Program/Preview). Pulsar en est l'exécutant média, pas le lecteur. |
| `orion.lane-commit.v1` | Orion | Commit de voie côté Orion ; distinct du `Take` Pulsar. |
| LSDP/1 + LSML 1.1/1.2 | Lumencast | Format des scènes rendues (Solar/Vision → CEF). Pulsar ne parse pas LSML. |
| `pulsar-bundle-full@x.y.z` | npm `@clodocapeo` | Distribution. Prism épingle 3.0.1 ; Pulsar est en 3.0.2 (drift P1). |

## Règles de versionnement

- SemVer. Le CHANGELOG suit Keep a Changelog. La 3.0.0 (2026-09-07) est
  documentée avec baseline de comparaison ; les entrées 3.0.1 / 3.0.2 doivent
  rester explicites dans le CHANGELOG (vérifier : le CHANGELOG lu le
  2026-12-08 démarre à 3.0.0 — les notes 3.0.1/3.0.2 sont à y tracer).
- Toute modification du contrat `pulsar.scene-switch.v1` exige une ADR et
  une montée de version du contrat, pas un changement silencieux.
