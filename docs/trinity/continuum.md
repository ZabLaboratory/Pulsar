# Continuum — l’histoire causale du spectacle

Proposition d’architecture du 11 août 2026 · [Pulsar Trinity](README.md)

## Problème résolu

Une régie classique sait quel état elle pense avoir actuellement. Elle ne sait pas nécessairement reconstruire, frame par frame, l’intention, la décision réellement acceptée, les médias consommés et ce que chaque sortie a reçu.

## Modèle

Chaque action de production suit :

```text
intent -> admission -> préparation -> commit -> preuve média
                              \-> abort / fallback
```

Exemple :

```text
Take(Camera_07)
  -> intent_id
  -> source et horloge admissibles
  -> frame programme cible
  -> commit sur frontière de frame
  -> journal des frames source réellement utilisées
```

Le commit doit répondre à trois questions :

- qu’a demandé l’opérateur ou l’automation ?
- quelles frames ont effectivement été consommées ?
- quelle frame programme en a résulté ?

## Facultés

- timeline causale du show ;
- changements de programme transactionnels ;
- outputs comme curseurs temporels indépendants ;
- reprise depuis le dernier commit cohérent ;
- replay, ISO et EDL construits depuis la même histoire ;
- comparaison entre show prévu, show committé et show réellement encodé ;
- audit et simulation d’automation sur les mêmes médias.

## Limite

Continuum ne peut pas reconstruire des médias qui n’ont jamais été conservés ou adressés. Il lui faut Concordia pour les sources, les epochs et le frame store.

## Prototype et critères de décision

- Expérience « wow » : Time Branching — live, délai de sécurité, replay, archive et reprise sont plusieurs lectures temporelles d’un même show, selon des curseurs de sortie indépendants. Ne jamais promettre de retirer à Twitch une frame déjà envoyée.
- MVP recommandé : (1) flight recorder causal mono-sortie avec segments keyframe-aligned, marqueurs, snapshots et ledger ; (2) transactions d’antenne et résurrection Pulsar avec résolution fraîche des credentials ; (3) outputs indépendants, replay matérialisé et EDL exportable.
- Falsificateurs : si la récupération n’améliore pas réellement le rejeu externe Prism, si le prototype se réduit à replay buffer + journal, si chaque frame doit attendre le disque, si les timestamps/muxing deviennent instables ou si la divergence upstream devient ingérable, abandonner ou réduire la thèse.
