# Pulsar — contexte (CLAUDE.md)

> Préparé localement le 2026-12-08 (docs-rework, non mergé). Dernière
> vérification des faits : 2026-12-08. Version : 3.0.2.

Pulsar est un moteur média headless Windows x64 (fork OBS), piloté en
WebSocket (obs-websocket v5 + vendors). Il ne rend pas d'UI, ne fait pas
d'authoring de scènes et ne décide pas du switch en live : il **exécute** le
Take à la frontière de frame, sur ordre d'un hôte authentifié.

## Règles pour travailler dans ce repo

- Lire `README.md`, `docs/ARCHITECTURE.md`, `docs/PROTOCOL.md`,
  `docs/PRISM-EMBEDDING.md` et `docs/LIBOBS-CHANGES.md` avant toute
  modification. Le contrat `pulsar.scene-switch.v1`
  (`scripts/contracts/scene_switch_v1/README.md`) fait foi pour
  Prepare/Take/Abort ; ne pas le modifier sans ADR.
- Ne jamais charger libobs, un plugin Pulsar ou CEF dans l'espace
  d'adressage de l'hôte : l'API hôte est la WebSocket. Voir
  `docs/PRISM-EMBEDDING.md` §1.
- Ne pas mélanger les binaires de deux révisions, ne pas aplatir
  l'arborescence extraite, ne pas mettre de natif dans `app.asar`.
- `READY` n'est pas une preuve de rendu ni de direct. Vérifier les
  capabilities et les observations de sortie.
- Les secrets sont redactés dans les logs publics (`onLog` / `onPrismLog`).
  Ne pas lire `child.stdout` directement : cela contourne la redaction.
- Chaque patch libobs est tracé dans `docs/LIBOBS-CHANGES.md`. Un patch sans
  entrée tracée n'existe pas.
- Cut est le défaut. Fade/Stinger exigent `PULSAR_DUAL_LANE_TRANSITIONS=1`
  et restent un chemin optionnel.
- Le chemin de capture legacy `pulsar-scene-source` (`SetCaptureSource`)
  remplace et supprime des items gérés : ne pas l'étendre. Le chemin
  supporté pour une scène composée est CEF (`pulsar-browser`) +
  `pulsar-capture-effects`. Voir `ARCHITECTURE.md` §5.

## Limites à ne pas promettre

- Windows x64 uniquement. Pas de NDI, AJA, DeckLink, VST ni plugin OBS
  tiers promis par les distributions standard.
- Audio Preview et audio-follow-video hors contrat dual-lane.
- Aucune mesure publique de performance : ne pas affirmer de latence ou de
  stabilité longue durée sans preuve rejouée.
- Prism épingle `pulsar-bundle-full@3.0.1` (Pulsar 3.0.2) : un bump de
  lockfile ne prouve pas que l'exécutable embarqué a changé.
