# Pulsar — index ADR

> Préparé localement le 2026-12-08 (docs-rework, non mergé).

## Principe

Les ADR sont des **traces historiques** : elles conservent leurs décisions et
leurs dates. On ne les réécrit pas pour faire paraître les anciens jalons
actuels. Quand une décision change, on ajoute une ADR ou un amendement daté.
Le présent document est un index, pas une réécriture.

## ADR connues (à compléter par lecture du repo)

| ADR / décision | Sujet | Statut au 2026-12-08 |
|---|---|---|
| Dual-lane ADR + Amendment 1 | Cœur Preview/Program, Prepare → Take | Clôturée via #255 (CHANGELOG 3.0.0) |
| (à inventorier) | 52 patches libobs | Tracés dans `docs/LIBOBS-CHANGES.md`, pas dans une ADR unique |

**Trou constaté :** l'inventaire ADR du repo n'a pas été lu exhaustivement
dans cette passe (rate-limit GitHub). L'index ci-dessus est un squelette à
compléter par lecture de `docs/adr/` ou équivalent, en citant chaque fichier.

## Décisions proposées (nouvelles ADR à rédiger, voir WORK-ITEMS.md)

1. **Autorité de switch en live** — Orion décide, Pulsar exécute
   (voir `../SWITCH-AUTHORITY.md`). ADR inter-repos, à porter par Orion
   avec Pulsar et Prism en parties prenantes.
2. **Chemin de capture supporté** — CEF + capture-effects ; `pulsar-scene-source`
   gelé en legacy (voir `ARCHITECTURE.md` §5).
3. **Politique de rebase du fork OBS** — cadence, critères, traçage des
   52 patches à chaque montée amont.
4. **Preuves de performance** — métriques à publier (latence Take, charge,
   stabilité longue durée) et protocole de mesure, en remplacement des
   affirmations non mesurées.
