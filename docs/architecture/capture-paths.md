# Chemins de capture — décision proposée

> **Dernière vérification : 2026-12-08. Pulsar 3.0.2.**
> Document de décision (proposition à valider — voir « Statut » ci-dessous).
> Référence technique : `docs/ARCHITECTURE.md` §6, `plugins/pulsar-scene-source/README.md`,
> `plugins/pulsar-browser/README.md`, `plugins/pulsar-capture-effects/README.md`.

## Le problème

Trois mécanismes de capture coexistent et se chevauchent :

| # | Mécanisme | Comportement |
|---|---|---|
| 1 | `pulsar-scene-source` (**legacy**) | `SetCaptureSource` remplace les items de capture gérés par une source navigateur et **supprime les items gérés antérieurs** dans les scènes. Utile pour une seule page composée, dangereux comme chemin général : il détruit de l'état de scène. |
| 2 | `pulsar-browser` (CEF, distribution full) | Source navigateur standard. Chemin attendu pour les scènes Solar rendues en CEF. |
| 3 | `pulsar-capture-effects` | Composition native de groupe, peinture authorée, admission atomique. Requis dans les deux distributions. |

## Décision proposée

**Le chemin supporté pour une scène composée est (2) + (3) : CEF
(`pulsar-browser`) + `pulsar-capture-effects`.**

- (1) `pulsar-scene-source` est **gelé en legacy**, documenté comme tel, et
  ne gagne plus de fonctionnalité. Sa suppression est un travail ultérieur,
  pas un prérequis — mais sa coexistence non documentée, si.
- Pour un switch de production, utiliser le contrat `pulsar.scene-switch.v1`
  (`Prepare` → `Take`), pas le helper legacy `SetCaptureSource`.

## Statut

Proposition documentée le 2026-12-08 (docs-rework), **à valider par Mathias**
et à porter en ADR si acceptée. En attendant, ne pas étendre (1) et ne pas
construire de nouveau chemin sur lui.

## Vérification

Une DLL présente dans l'archive ne prouve pas que la source est
opérationnelle : interroger `GetInputKindList` et le manifeste de
capabilities (voir `docs/runbooks/README.md`).
