# Pulsar — Work items (vers 20/20)

> Préparé localement le 2026-12-08 (docs-rework, non mergé). Base : lecture
> du repo le 2026-12-08 (README, ARCHITECTURE, PRISM-EMBEDDING, VERSION
> 3.0.2, CHANGELOG, issues : 0 ouverte, commits jusqu'à #305 du 2026-11-21).
> Note du groupe dans le rapport complet : 13/20 ; Pulsar seul : 14,5/20.

## P0 — bloquant production / confiance

| # | Axe | Problème | Preuve | Action concrète |
|---|---|---|---|---|
| PUL-P0-1 | Production-ready | Prism embarque `pulsar-bundle-full@3.0.1` alors que Pulsar est en 3.0.2 : le consommateur de référence est en retard d'une version, sans test qui l'attrape. | README Pulsar + README Prism + `package.json` Prism, vérifiés 2026-12-08. | Aligner Prism sur 3.0.2, vérifier manifeste SHA-256 + version rapportée par le binaire, ajouter un test de gate « version embarquée == version Pulsar release » côté Prism (et/ou check dans la CI Pulsar). |
| PUL-P0-2 | Sécurité | `.secrets.baseline` de ~2,3 Mo à la racine du repo, contenu non vérifié. | Rapport complet 2026-12-08 §7.3 (à vérifier). | Lire le fichier, établir ce qu'il contient et pourquoi il fait cette taille ; s'il contient un secret réel ou un historique de secrets, le purger de l'historique et le remplacer par un baseline minimal ; sinon documenter sa raison d'être. Ne pas affirmer qu'il est sain sans lecture. |

## P1 — à traiter avant toute prétention « production-ready »

| # | Axe | Problème | Preuve | Action concrète |
|---|---|---|---|---|
| PUL-P1-1 | Stabilité | Trois chemins de capture qui se chevauchent : legacy `pulsar-scene-source` vs `pulsar-browser` CEF vs `pulsar-capture-effects`. | `docs/ARCHITECTURE.md` (repo) ; README Pulsar § « Two scene-control paths ». | ADR : chemin supporté = CEF + capture-effects ; `pulsar-scene-source` gelé en legacy, documenté, sans nouvelle fonctionnalité. |
| PUL-P1-2 | Sécurité | Double autorité de switch non tranchée dans la doc : `pulsar.scene-switch.v1` vs `orion.scene-control.v1`. | Les deux contrats existent sans document tranchant (rapport §9.2). | Adopter `../SWITCH-AUTHORITY.md` : Orion décide, Pulsar exécute ; interdire à Prism tout Take direct contournant Orion ; ADR inter-repos. |
| PUL-P1-3 | Performance | Aucune preuve publique de performance : latence Take, charge GPU/CPU, stabilité longue durée. | Aucun benchmark cité dans README/CHANGELOG lus. | Publier un protocole de mesure + chiffres rejouables (latence Prepare→Take observée, charge, session longue) ; ne plus affirmer de performance sans mesure. |
| PUL-P1-4 | Ajustements | CHANGELOG : l'entrée 3.0.0 est détaillée, les notes 3.0.1/3.0.2 ne sont pas tracées au même endroit. | `CHANGELOG.md` lu le 2026-12-08 (démarre à 3.0.0). | Tracer 3.0.1 et 3.0.2 dans le CHANGELOG (contenu, baseline de comparaison). |

## P2 — consolidation

| # | Axe | Problème | Preuve | Action concrète |
|---|---|---|---|---|
| PUL-P2-1 | Stabilité | Fork OBS : 52 patches libobs, aucune politique de rebase documentée. | `docs/LIBOBS-CHANGES.md` (52 patches). | ADR : cadence de rebase amont, critères d'acceptation, traçage patch par patch. |
| PUL-P2-2 | Production-ready | Windows-only assumé mais jamais justifié comme décision (vs contrainte). | README (Windows x64 only). | ADR courte : Windows-only = décision explicite, avec ce qui la ferait rouvrir (et son coût). |
| PUL-P2-3 | Innovation | Audio Preview et audio-follow-video hors contrat : une vraie limite produit pour un opérateur. | README Pulsar. | Cadrer le besoin opérateur réel, puis spécifier (ou fermer explicitement par ADR). |
| PUL-P2-4 | Ajustements | Bus factor 1, 7 stars, 0 fork. | GitHub, 2026-12-08. | Ne se « corrige » pas par un work item code : documenter le risque de maintenance dans le README (fait ici) et prioriser la réduction de la surface à maintenir (P1-1). |

## Fusion / assimilation

- **Rien à fusionner dans Pulsar.** Pulsar est le seul moteur média natif ;
  Solar/Vision rendent, ils ne composent ni n'encodent. Ne pas fusionner.
- **À assimiler :** la vérification de version embarquée doit être une
  responsabilité de Prism (gate), pas une vérification manuelle — voir
  PUL-P0-1.

## Innovation

- Mesure de performance publiée et rejouable (P1-3) : c'est le différenciant
  manquant pour passer de « solide » à « prouvé ».
- Transitions Fade/Stinger : le chemin optionnel existe
  (`PULSAR_DUAL_LANE_TRANSITIONS=1`) ; le qualifier en production (preuves)
  ou le retirer du discours.
