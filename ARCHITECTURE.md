# Pulsar — architecture (3.0.2)

> **Statut du document — dernière vérification : 2026-12-08.**
> Pulsar **3.0.2** (fichier `VERSION` vérifié). État : **actif**, dernier commit
> hors-docs 2026-11-21 (#305), 0 issue ouverte. Ce document décrit
> l'implémentation actuelle ; les ADR conservent leur historique et ne sont pas
> réécrites pour faire paraître les anciens jalons actuels.
> Mergé le 2026-12-08 (docs-rework) ; vérifié par relecture le 2026-12-08.

Pulsar est un moteur média headless Windows x64 construit sur un fork OBS
épinglé, une pile ordonnée de patches natifs, des composants C++ propres à
Pulsar et un SDK TypeScript purement WebSocket. Il est conçu pour la production
live pilotée par application, pas pour héberger l'interface OBS Studio.

## 1. Frontières système et processus

```text
Application hôte / automatisation (Prism, ou autre hôte)
  ├─ possède UI, authoring, credentials, cycle de vie, fichiers persistants
  └─ obs-websocket v5 + vendor requests, WS authentifiée en loopback
       |
       v
pulsar.exe
  ├─ bootstrap headless + QApplication minimale (QT_QPA_PLATFORM=minimal)
  ├─ implémentation des callbacks frontend + contrôleur dual-lane
  ├─ obs-websocket.dll, pulsar-multi-stream.dll, pulsar-scene-source.dll
  ├─ libobs patché + D3D11 + modules capture / audio / encode / output
  ├─ pulsar-browser.dll + processus CEF (distribution full uniquement)
  └─ helper privé D3D11 return (transport interne optionnel)
       ├─ destinations RTMP/RTMPS, enregistrement / replay
       └─ retours Program / Preview NV12 en lecture seule → lecteur DirectShow
```

« Headless » signifie : pas de fenêtre OBS Studio ni d'UI opérateur. Cela ne
signifie pas « pas de Qt » : le bootstrap crée une `QApplication` minimale.

Trois classes de canaux, à ne pas confondre :

| Canal | Frontière |
|---|---|
| Contrôle hôte | obs-websocket v5 authentifiée, loopback par défaut. L'hôte ne linke ni ne charge libobs comme API applicative. |
| Sortie média | RTMP/RTMPS, fichiers locaux, échantillons DirectShow. C'est du média, pas un second protocole de commande. |
| Transport interne natif | Appels de modules libobs, handles/pipes privés, files de retour producteur. Interne à l'implémentation, pas une FFI publique. |

Contraintes de distribution : `LICENSE-INVARIANTS.md`, `CONSUMER-AUDIT.md`.
Runtime GPL-2.0-or-later ; client WebSocket MIT.

## 2. Propriété des composants

| Composant | Artefact | Responsabilités |
|---|---|---|
| `pulsar-headless` | `bin/64bit/pulsar.exe` | Identité runtime, baux de répertoire, logs/config, bootstrap vidéo/audio, chargement des modules, readiness, teardown. |
| `pulsar-frontend-stub` | librairie statique | Table de callbacks, inventaire live des scènes, encodeurs, sorties singleton, voies chaudes/vues, audio Program commun, adaptateur vendor scene-switch, contrôleur de transition. |
| `pulsar-websocket` | `obs-websocket.dll` | Framing/auth v5, handlers/événements de base, dispatch vendor, shutdown borné. |
| `pulsar-multi-stream` | `pulsar-multi-stream.dll` | Registre des destinations, fan-out à encodeur partagé, adaptive bitrate, capacités, vendor `pulsar`. |
| `pulsar-scene-source` | `pulsar-scene-source.dll` | **Legacy** : remplacement par une seule source navigateur. Vendor `pulsar-scene`. Voir §5. |
| `pulsar-browser` | `pulsar-browser.dll` + `pulsar-browser-page.exe` | Source navigateur CEF. Distribution full uniquement. |
| `pulsar-camera-effects` | `pulsar-camera-effects.dll` | Vignette GPU, paramètres bornés, alpha préservée. Pas de modèle IA, pas de nouveau producteur de capture. |
| `pulsar-capture-effects` | `pulsar-capture-effects.dll` | Peinture de capture authorée, admission atomique, composition native de groupe. Requis dans les deux distributions. |
| OBS patché | `obs.dll` et modules amont | Rendu/audio/vidéo I/O, swap atomique de vue, encodeurs, sorties, capture, transport de retour. |

Le répertoire source `pulsar-websocket` émet `obs-websocket.dll` (pas un
second `pulsar-websocket.dll`). Le package full retire le loader navigateur
amont pour éviter deux modules enregistrant `browser_source`.

## 3. Boot et readiness

Séquence native (`plugins/pulsar-headless/main.cpp`) : stdio/console,
validation de l'identité et du répertoire runtime + baux, `QApplication`
minimale, handler de logs redacté, init libobs avec le répertoire privé comme
racine de config, configuration vidéo/audio, installation des callbacks
frontend **avant** le chargement des modules, config WebSocket par session
(un échec de config protégée annule le démarrage), chargement des modules,
vérification du listener, création de l'état frontend (sources, voies, vues,
encodeurs, sorties, adaptateurs vendor), lignes `PULSAR_SESSION` puis
`PULSAR_READY ws=<url> password=<redacted>` et marqueur idle.

`READY` est un signal service/listener. Ce n'est pas la preuve qu'une URL a
rendu, qu'une caméra fournit des frames ou que Twitch est en direct — ces
preuves ont leurs propres observations (capabilities, sorties, retours).

## 4. Graphe vidéo de production

Deux producteurs persistants (voies A/B). `Prepare` fige l'état admis sur la
voie Preview ; `Take` échange les rôles à la frontière de frame ; l'ancienne
voie On-Air ne redevient éditable qu'après le commit. Les vues stables
Program/PVW restent attachées ; l'audio Program suit une route commune
explicite à travers les Cuts. Les consommateurs observent `TakeCommitted` et
son identité de frame pour savoir quand le switch a eu lieu.

Cut par défaut. Fade/Stinger optionnels derrière
`PULSAR_DUAL_LANE_TRANSITIONS=1`. Audio Preview et audio-follow-video hors
contrat supporté.

## 5. Dette de chemins de capture (à trancher)

Trois mécanismes coexistent et se chevauchent :

1. `pulsar-scene-source` (legacy) — `SetCaptureSource` remplace les items de
   capture gérés par une source navigateur et supprime les items gérés
   antérieurs dans les scènes. Utile pour une seule page composée, dangereux
   comme chemin général : il détruit de l'état de scène.
2. `pulsar-browser` (CEF, full) — source navigateur standard, chemin attendu
   pour les scènes Solar rendues en CEF.
3. `pulsar-capture-effects` — composition native de groupe, peinture authorée.

**Décision proposée (à valider par Mathias) :** le chemin supporté pour une
scène composée est (2) + (3) ; (1) est gelé en legacy, documenté comme tel,
et ne gagne plus de fonctionnalité. Sa suppression est un travail ultérieur,
pas un prérequis au 20/20 — mais sa coexistence non documentée, si.

## 6. Autorité de switch — rappel

Pulsar est l'**exécutant** du Take (seul auteur de `TakeCommitted` et du
`role_map`), Orion est le **décideur** (admission + `take-on-air` /
`prepare-preview`). Voir [`docs/architecture/switch-authority.md`](docs/architecture/switch-authority.md) (résumé ; décision canonique portée par Orion). Aucun autre émetteur de
Take n'existe dans l'architecture cible. Prism commande Orion, jamais Pulsar
directement pour un Take.

## 7. Ce qui n'est pas prouvé

- Aucune mesure publique de performance : latence Prepare→Take observée,
  charge GPU/CPU, stabilité sur une session longue, comportement sous perte
  de frames CEF. Les chiffres cités dans le CHANGELOG (améliorations de
  readback, etc.) sont des preuves internes au repo, non rejouées ici.
- La montée de version du fork OBS (61 patch files) n'a pas de politique de
  rebase documentée dans ce repo.
- Le fichier `.secrets.baseline` (~2,3 Mo à la racine) a été **vérifié propre le 2026-12-08** : 6 801 findings, 0 secret réel, que des digests SHA-256 dans `evidence/` — voir `docs/WORK-ITEMS.md` PUL-P0-2. Reste : exclure `evidence/` du scan pour que le fichier ne grossisse plus.
