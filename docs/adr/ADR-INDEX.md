# Pulsar — index ADR


## Principe

Les ADR sont des **traces historiques** : elles conservent leurs décisions et
leurs dates. On ne les réécrit pas pour faire paraître les anciens jalons
actuels. Quand une décision change, on ajoute une ADR ou un amendement daté.
Le présent document est un index, pas une réécriture.

## ADR connues (7 fichiers dans `docs/adr/`, inventaire vérifié 2026-12-08)

| ADR / décision | Sujet | Statut au 2026-12-08 |
|---|---|---|
| [001 — build ATL gate and CI compliance](001-build-atl-gate-and-ci-compliance.md) | Gate ATL et conformité CI | En vigueur |
| [002 — M8 canvas-authored live test](002-m8-canvas-authored-live-test.md) | Test live authoré Canvas (M8) | En vigueur |
| [003 — Blue-driven OBS scene transition](003-blue-driven-obs-scene-transition.md) | Transitions de scènes pilotées par Blue | En vigueur |
| [004 — GPU hardware encoders](004-gpu-hardware-encoders.md) | Encodeurs GPU matériels | En vigueur |
| [005 — go-live failure diagnosability](005-go-live-failure-diagnosability.md) | Diagnosticabilité des échecs de go-live | En vigueur |
| [ADR-PULSAR-DUAL-LANE-001](ADR-PULSAR-DUAL-LANE-001.md) | Cœur Preview/Program, Prepare → Take | Clôturée via #255 (CHANGELOG 3.0.0) |
| [ADR-PULSAR-DUAL-LANE-001 Amendment 2 (reference)](ADR-PULSAR-DUAL-LANE-001-Amendment-2-reference.md) | Amendement 2 du dual-lane | En vigueur |

Les 61 patch files libobs (0006–0064) sont tracés dans
`docs/LIBOBS-CHANGES.md` (60 entrées ; un fichier, `0046-fix-win-dshow-propagate-runtime-namespace-through-Ch.patch`,
n'a pas encore d'entrée — voir `../WORK-ITEMS.md` PUL-P1-5), pas dans une ADR unique.

## Décisions proposées (nouvelles ADR à rédiger, voir WORK-ITEMS.md)

1. **Autorité de switch en live** — Orion décide, Pulsar exécute
   (voir `../architecture/switch-authority.md`). ADR inter-repos, à porter par Orion
   avec Pulsar et Prism en parties prenantes.
2. **Chemin de capture supporté** — CEF + capture-effects ; `pulsar-scene-source`
   gelé en legacy (voir `architecture/capture-paths.md`).
3. **Politique de rebase du fork OBS** — cadence, critères, traçage des
   61 patch files à chaque montée amont.
4. **Preuves de performance** — métriques à publier (latence Take, charge,
   stabilité longue durée) et protocole de mesure, en remplacement des
   affirmations non mesurées.
