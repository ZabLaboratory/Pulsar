# Pulsar Trinity

Proposition d’architecture du 11 août 2026 pour une régie distribuée. **État 2026-12-12 : la trinité est implémentée, prouvée en VM/VPS et mergée dans main (`ef2f3a08`) — rien activé par défaut, plugin Continuum inerte sans env.** Notes : Concordia 15/20, Theseus 16/20, Continuum 15,5/20. Preuves : Concordia 52/52, Theseus 29/29, Continuum CTest 1/1, soak combiné 1 852 s (8 kill -9, gaps max vidéo 34 ms / audio 22 ms, 15/15 checks) — voir [`max-integration.md`](max-integration.md). Les protocoles, seuils et scénarios de qualification 8/16/32 sources ci-dessous restent des objectifs à tester. Les capacités livrées de Pulsar 3.0.3 sont décrites dans le [guide d’architecture](../ARCHITECTURE.md) et le [protocole actuel](../PROTOCOL.md).

| Composant | Question à laquelle il répond |
| --- | --- |
| [Continuum](continuum.md) | Quelle décision de réalisation a été exécutée, sur quelle frame et pour quelle sortie ? |
| [Concordia](concordia.md) | Quelles sources et quels échantillons étaient disponibles à cet instant ? |
| [Theseus](theseus.md) | Comment remplacer le processus de production tout en maintenant la publication RTMPS ? |

Pour un changement de caméra, Concordia identifie les frames disponibles. Le moteur exécute le Take et Continuum relie l’intention aux frames effectivement utilisées. Si le moteur doit être remplacé, Theseus admet le flux de son successeur sur une frontière de GOP compatible. L’autorité de décision du Take reste décrite dans le [contrat de switch actuel](../architecture/switch-authority.md).

## Architecture complète d’une régie Pulsar

```text
caméras / SDI / IP
        |
        v
gateways ingest + timing + admission
        |
        v
Concordia : SourceRef / epochs / clock / buffers / frame store
        |
        +------------------------------+
        |                              |
        v                              v
Production Cell A                Production Cell B
active PGM/PVW                   shadow chaud / N+1
Pulsar + compositor              même état et même temps média
        |                              |
        +--------------+---------------+
                       v
             Continuum commits / EDL
                       |
                       v
              Theseus egress circuits
                       |
                       v
        RTMPS / écrans / CDN / archive / aux
```

## Media plane et control plane

Le WebSocket reste adapté au contrôle, à Prism, aux panels et à l’automation. Il ne doit pas transporter 16–32 essences vidéo.

Le media plane doit être séparé :

- transports vidéo adaptés ;
- frame buffers ;
- horloges ;
- stockage ;
- GPU/NIC ;
- métriques de cadence et backpressure.

Le control plane émet des intents et observe des commits. Il ne possède pas les pixels et ne doit pas être la source de vérité temporelle implicite.

## Régie 8 → 16 → 32 sources

### Étape 0 — falsification architecturale

Avant le matériel :

- quatre sources synthétiques horodatées ;
- sources synchrones et asynchrones ;
- frame ring ;
- cut planifié ;
- commit exact ;
- deux workers de production ;
- handoff Theseus simulé.

Critères :

- zéro cut sur la mauvaise frame dans une campagne définie ;
- toute frame répétée ou abandonnée expliquée ;
- reconstruction des frames sources utilisées ;
- redémarrage du worker sans perte de registre source ;
- replay de l’état Continuum sur un second worker ;
- PGM continu pendant un handoff préparé.

Falsificateur : si libobs écrase ou réinterprète le temps média de sorte que la frame réellement sélectionnée ne puisse pas être prouvée, il faut isoler libobs comme worker de compatibilité ou concevoir un media worker dédié.

### Étape 1 — MVP 8 sources

- sources via gateways certifiés ;
- PGM/PVW ;
- un M/E ;
- deux keyers ;
- cut/dissolve ;
- audio PGM ;
- multiviewer et tally ;
- frame ring court ;
- Continuum intents/commits ;
- Theseus planifié.

Objectif de positionnement : runtime multicam headless expérimental pour productions stream-first.

### Étape 2 — pilote 16 sources

- PTP réel ;
- réseau A/B ;
- gateways SDI/IP ;
- ISO compressés ;
- clean feed et aux ;
- production cell active + shadow ;
- perte de gateway, worker et leg ;
- EDL reconstructible ;
- surface opérateur Prism/Companion.

Gates proposés : soak 24 h, opérations de production répétées, commits frame-accurate sur sources PTP admises, reprise sans reconnexion RTMPS, budgets CPU/GPU/NIC/NVMe publiés et diagnostics compréhensibles par un opérateur externe à l’équipe de développement.

### Étape 3 — qualification 32 sources

- frame store distribué ;
- multiviewer séparé ;
- sharding ISO ;
- réseau 200 GbE, partitions 100 GbE ou mezzanine compressé selon le profil ;
- shadow capable d’absorber la charge ;
- pertes/rejoins répétées ;
- perte d’une cellule et d’un frame-store node ;
- soak 72 h ;
- capacité refusée automatiquement si la marge N+1 n’existe pas.

Un nombre de caméras n’est pas une spécification sans matrice résolution × framerate × codec × redondance × receivers × ISO × marge GPU/NIC/NVMe.

## Fonctions indispensables pour une vraie régie

- identité durable des sources ;
- contrat temporel ;
- PGM/PVW ;
- au moins un M/E ;
- cuts/transactions ;
- keyers et transitions ;
- audio PGM, buses, gain, mute, audio-follow-video et sync ;
- multiviewer ;
- tally et confidence plane ;
- frame store court ;
- monitoring source/PGM/audio/clock ;
- active/shadow ou N+1 ;
- ISO et EDL pour le profil de production visé ;
- capacity envelope et runbooks.

## Fonctions à laisser aux gateways ou systèmes externes

- drivers SDI propriétaires ;
- fabrication et gestion d’un grandmaster PTP ;
- switch réseau media-grade ;
- NMOS/routeur 2110 généraliste ;
- shading caméra et CCU ;
- intercom complet ;
- console audio complète ;
- archive/MAM ;
- panneau matériel propriétaire.

Pulsar doit intégrer ces fonctions par contrats et profils certifiés plutôt que réimplémenter tout le hardware broadcast.

## Limites de qualification

- 16–32 caméras simplement parce que 16–32 sources peuvent être créées ;
- ingest SDI/DeckLink/AJA empaqueté ;
- ST 2110 natif complet ;
- NMOS conforme ;
- genlock/PTP frame-accurate ;
- replay multi-angle de niveau broadcast ;
- audio sample-accurate ;
- switching sans frame drop ;
- handoff RTMPS invisible ;
- zéro perte au crash ;
- redondance active/active ;
- latence adaptée à l’IMAG ;
- équivalence avec une régie Tier 1 ;
- fonctionnement broadcast prouvé par des sources synthétiques uniquement.

## Intégration (2026-12-11)

Les trois composantes ont été réunies sur
`Anaïs-Recherche-trinite-integration`, poussées au maximum
(`Anaïs-Recherche-trinite-max-integration` : egress frame-accurate,
PTP/ST 2110 logiciels, backend NDI) puis **mergées dans main**
(2026-12-11/12, main `ef2f3a08`). Architecture, contrats,
exploitation, preuves d'ensemble et limites restantes :
[`integration.md`](integration.md) et
[`max-integration.md`](max-integration.md). Détail par composante :
`concordia-complet.md`, `theseus-complet.md`, `continuum-complet.md`.
Reste ouvert : licence NDI Vizrt (Mathias), KEK ZabAuth avant
déploiement (Go séparé), refresh token Theseus, preuves PC
Windows/GPU, matériel SDI/PTP/NIC.
