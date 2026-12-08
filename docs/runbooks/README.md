# Pulsar — runbooks

> Préparés localement le 2026-12-08 (docs-rework, non mergés). Faits vérifiés
> le 2026-12-08. Version : 3.0.2.

## Take qui échoue ou qui ne commit pas

1. Lire `GetState` du vendor `pulsar-scene-switch` : révision courante,
   préparation en cours, dernière erreur typée.
2. Vérifier l'identité de commande : une commande périmée est rejetée par
   design (ordre / révision). Ne pas renvoyer la même commande avec une
   nouvelle identité sans comprendre le rejet.
3. Vérifier qu'un `Prepare` a bien précédé le `Take` sur la même voie et la
   même révision. Un `Take` sans préparation admise n'est pas un Take valide.
4. Observer `TakeCommitted` et son identité de frame : sans cet événement,
   le switch n'a pas eu lieu, même si l'UI l'affiche.
5. Si l'audio Program ne suit pas : vérifier la route audio commune
   explicite. Audio Preview et audio-follow-video sont hors contrat.

## Le runtime ne démarre pas

1. Vérifier l'identité runtime et le répertoire privé : une collision de
   bail ou un répertoire réutilisé entre enfants vivants bloque le démarrage.
2. Vérifier la config WebSocket par session : un échec de config protégée
   annule le démarrage par design.
3. Vérifier que l'arborescence extraite n'a pas été aplatie et qu'aucun
   binaire d'une autre révision n'a été mélangé.
4. `READY` absent = service/listener non prêt. Ne pas conclure sur la
   présence du processus seul.
5. Ne pas lire `child.stdout` directement pour diagnostiquer un secret :
   passer par les logs redactés (`onLog` / `onPrismLog`).

## Drift de version Prism ↔ Pulsar

1. Lire `VERSION` dans Pulsar (3.0.2) et la version épinglée dans Prism
   (`pulsar-bundle-full@3.0.1` au 2026-12-08).
2. Vérifier le manifeste SHA-256 de la release et la version rapportée par
   le binaire embarqué — pas seulement le lockfile.
3. Ne pas déclarer une mise à jour terminée tant que le binaire embarqué ne
   rapporte pas la nouvelle version et que les gates d'intégration n'ont pas
   tourné contre ces octets.

## Capture : quelle source, quel chemin

- Scène composée (Solar/CEF) : `pulsar-browser` + `pulsar-capture-effects`.
- `pulsar-scene-source` (`SetCaptureSource`) est legacy : il remplace les
  items gérés et supprime les items antérieurs. Ne pas l'utiliser pour un
  nouveau chemin ; ne pas l'étendre.
- Une DLL présente dans l'archive ne prouve pas que la source est
  opérationnelle : interroger `GetInputKindList` et le manifeste de
  capabilities.
