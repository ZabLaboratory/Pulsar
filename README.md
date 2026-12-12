# Pulsar

[![Release](https://img.shields.io/github/v/release/ZabLaboratory/Pulsar?logo=github)](https://github.com/ZabLaboratory/Pulsar/releases/latest)
[![Windows x64](https://img.shields.io/badge/runtime-Windows%20x64-0078d4)](#install)
[![Client MIT](https://img.shields.io/badge/client-MIT-2ea44f)](packages/pulsar-client/LICENSE)
[![Runtime GPL](https://img.shields.io/badge/runtime-GPL--2.0--or--later-blue)](LICENSE)

**A programmable live production engine, built on OBS.**

> **État au 12 décembre 2026** — main `ef2f3a08` : Pulsar 3.0.3 (présentation Vision Program #307, dépendances #308), **socle Linux mergé** (`scripts/build-linux.sh` réel, série `patches-linux/` 0066–0071, tarball vérifié, flux RTMP local prouvé — voir `docs/linux-port/INSTALL.md`), **trinité Concordia/Theseus/Continuum mergée** (rien activé par défaut, plugin Continuum inerte sans env — voir `docs/trinity/`), **encodeur objectif 2 rebasé/testé Linux/mergé** (GOP Take, ROI, dispatcher IDR défaut `off`, CTest Linux 14/14 — voir `docs/encoder-bench/REBASE-LINUX-2026-12-11.md`). Notes : Pulsar 16/20, Concordia 15/20, Theseus 16/20, Continuum 15,5/20. Reste ouvert : `docs/RESTE-A-FAIRE.md`.

## Ce que c'est

Pulsar est un fork d'OBS réduit à un **service headless Windows x64** (release) et **Linux x86_64** (socle mergé, tarball non signé), piloté
en WebSocket (obs-websocket v5 + vendors). Capture, composition GPU, encodage,
enregistrement, multi-destinations RTMP/RTMPS, replay, caméra virtuelle.

Pulsar 3.x ajoute un cœur de production Preview/Program à deux voies chaudes :
`Prepare` → `Take` (Cut à la frontière de frame), contrat
`pulsar.scene-switch.v1`. Les voies échangent leurs rôles On-Air et Preview ;
leurs producteurs restent vivants ; l'encodeur, les sorties et l'audio Program
restent attachés pendant le switch.

## Ce que ce n'est pas

- **Pas OBS Studio.** Pas de fenêtre OBS, pas d'UI, pas d'hôte généraliste de
  plugins OBS. C'est un moteur headless piloté par une application hôte.
- **Pas multi-plateforme au sens large.** Runtime natif **Windows x64** (release
  signée par manifeste) + **Linux x86_64 headless** (Ubuntu 24.04 vérifié en VM,
  GPU/encodeurs matériels non prouvés, tarball non signé, pas de `.deb`/AppImage).
  Les packages JavaScript sont ESM (Node.js 18+).
- **Pas un outil d'authoring de scènes.** L'application hôte possède
  l'authoring, l'interface opérateur et l'automatisation. Pulsar possède
  l'exécution média locale.
- **Pas une promesse de NDI, AJA, DeckLink, hébergement VST ou plugins OBS
  tiers arbitraires.** Ne pas assimiler le support amont d'OBS à un module
  livré et testé par Pulsar.
- **Pas le décideur du switch en live.** Pulsar **exécute** le Take à la
  frontière de frame et en est le seul auteur (`TakeCommitted`, `role_map`).
  La **décision** — quelle scène passe à l'antenne, quand — appartient à
  Orion (`scene-intent` : `take-on-air` / `prepare-preview`). Voir `docs/architecture/switch-authority.md`. Pulsar n'accepte pas d'ordre de Take d'une autre
  source qu'un hôte authentifié sur sa WebSocket loopback, et Prism ne doit
  pas commander un Take Pulsar en contournant Orion.

## Place dans l'écosystème

```text
ZabCanvas (authoring, bundles LSML)
  → Orion (Go) : décide la scène (admission + Blue), publie LSML via LSDP natif
      ├─ Solar (runtime TS) → Vision (Rust GPU) : rend la scène
      └─ Pulsar (ce repo) : composition GPU / CEF / encodage / RTMP Twitch
  → Prism (Electron) : cockpit opérateur, embarque Pulsar via pulsar-bundle-full
```

Dépôts liés (org `ZabLaboratory`, sauf mention) : Prism, Orion, Solar,
[Lumencast](https://github.com/Lumencast/lumencast-protocol) (org `Lumencast`).

## Version

| Élément | Valeur |
|---|---|
| Pulsar | **3.0.3** (`VERSION`) |
| libobs | fork patché, **62 patch files** dans `patches/` (jusqu'à 0065) + série Linux `patches-linux/` 0066–0071 (34 patches appliqués au build Linux) — voir `docs/LIBOBS-CHANGES.md` et `docs/linux-port/NUMEROTATION-PATCHES.md` |
| obs-websocket | v5 + vendors Pulsar |
| Packages npm | `@clodocapeo/pulsar-bundle-full`, `-bundle`, `-client` |
| Prism (consommateur) | voir la version épinglée dans le lockfile de Prism |

## Stack

C++ (libobs patché, plugins natifs : `pulsar-headless`, `pulsar-frontend-stub`,
`pulsar-multi-stream`, `pulsar-scene-source`, `pulsar-browser` CEF,
`pulsar-camera-effects`, `pulsar-capture-effects`) + TypeScript SDK
(`packages/pulsar-client`, `pulsar-bundle`, `pulsar-bundle-full`).
Double licence : runtime **GPL-2.0-or-later**, client **MIT**.

## Contrats

- `pulsar.scene-switch.v1` — `Prepare` / `Take` / `Abort`, révisions, ordre,
  idempotence, rejet des commandes périmées. Voir `docs/contracts/README.md`
  et `scripts/contracts/scene_switch_v1/README.md` dans le repo.
- `docs/PRISM-EMBEDDING.md` — contrat d'embedding strict : vérification
  SHA-256 du manifeste, pas de FFI libobs côté hôte, répertoires runtime
  privés, secrets redactés. L'hôte ne charge pas libobs dans son espace
  d'adressage.
- `docs/PROTOCOL.md` — protocole runtime (vendor `pulsar-scene-switch`,
  `CallVendorRequest`, `GetState`, `TakeCommitted` et son identité de frame).
- Cut par défaut. `PULSAR_DUAL_LANE_TRANSITIONS=1` active le chemin optionnel
  Fade/Stinger. Audio Preview et audio-follow-video hors contrat audio
  dual-lane supporté.

## Installer Pulsar 3.0.3 sous Windows

Télécharger l’archive complète `pulsar-windows-x64-full-v3.0.3.zip` et le manifeste `prism-pulsar-runtime-manifest.json` depuis la [release GitHub v3.0.3](https://github.com/ZabLaboratory/Pulsar/releases/tag/v3.0.3). L’archive complète contient le moteur CEF utilisé par Prism. L’archive légère s’adresse aux hôtes qui n’utilisent pas de sources navigateur.

Depuis le dossier des téléchargements, contrôler l’empreinte avant extraction, puis lire la version de l’exécutable.

```powershell
$manifest = Get-Content -Raw -LiteralPath 'prism-pulsar-runtime-manifest.json' | ConvertFrom-Json
$archive = 'pulsar-windows-x64-full-v3.0.3.zip'
$hash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
if ($manifest.version -ne '3.0.3' -or $manifest.artifact_name -ne $archive -or "sha256:$hash" -ne $manifest.artifact_sha256) {
    throw 'Archive Pulsar différente du manifeste de la release'
}
Expand-Archive -LiteralPath $archive -DestinationPath '.\pulsar-3.0.3'
& '.\pulsar-3.0.3\bin\64bit\pulsar.exe' --version | Out-String
```

La commande affiche `3.0.3`. Les archives du client TypeScript et des deux bundles Node sont également distribuées comme assets de cette release. Pour le lancement et les répertoires privés de chaque instance, voir le [contrat d’intégration de Prism](docs/PRISM-EMBEDDING.md).

## Risques connus / limites honnêtes

- **Version embarquée par Prism.** Vérifier le manifeste SHA-256 et la version de l’exécutable avec `pulsar.exe --version` dans le bundle installé.
- **Trois chemins de capture qui se chevauchent (P1).** Legacy
  `pulsar-scene-source` (`SetCaptureSource`, remplace les items gérés) vs
  `pulsar-browser` CEF vs `pulsar-capture-effects` (composition native).
  Un seul chemin doit être le chemin supporté pour une scène composée ;
  les deux autres doivent être documentés legacy ou retirés.
- **`.secrets.baseline` volumineux à la racine (vérifié propre le 2026-12-08).**
  Baseline detect-secrets v1.5.0 de 2 269 349 o : 6 801 findings sur 285 fichiers,
  tous les `hashed_secret` sont des SHA-1 (aucun secret en clair), 0 entrée
  `is_secret: true` — la taille vient des digests SHA-256 dans les manifestes
  `evidence/`. Suivi : exclure `evidence/` du scan ou régénérer un baseline
  allégé (voir `docs/WORK-ITEMS.md` PUL-P0-2).
- **Preuves GPU/Windows incomplètes.** Le socle Linux est prouvé en VM
  (llvmpipe, x264, RTMP local) ; encode réel VAAPI/NVENC/QSV Linux, MSVC,
  reconfigure NVENC, 100 Takes, VMAF et Twitch GOP 10 attendent le PC/GPU.
  Aucune preuve publique
  de performance (latence de Take, charge GPU/CPU, stabilité longue durée)
  n'est publiée : les affirmations de production sont rapportées, non
  vérifiées en live. Voir `docs/WORK-ITEMS.md` (axe Performance).
- **Bus factor 1.** Un seul mainteneur, 7 stars, 0 fork. Le fork libobs
  (62 patch files + série Linux 0066–0071) est une dette de maintenance amont permanente.
- **Fork OBS.** Chaque montée de version amont impose de rejouer les
  62 patch files (+ série Linux) ; politique de numérotation/rebase :
  `docs/linux-port/NUMEROTATION-PATCHES.md` ; voir aussi `docs/adr/ADR-INDEX.md`.

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — frontières, composants, boot, graphe vidéo.
- [docs/contracts/README.md](docs/contracts/README.md) — contrats versionnés.
- [docs/runbooks/](docs/runbooks/) — runbooks (Take qui échoue, runtime qui ne démarre pas, drift de version).
- [docs/adr/ADR-INDEX.md](docs/adr/ADR-INDEX.md) — index ADR, historique conservé.
- [docs/WORK-ITEMS.md](docs/WORK-ITEMS.md) — problèmes, gravités, actions vers 20/20.
- [docs/RESTE-A-FAIRE.md](docs/RESTE-A-FAIRE.md) — ce qui reste à faire (preuves PC, décisions Mathias, long terme), état 2026-12-12.
- [docs/linux-port/INSTALL.md](docs/linux-port/INSTALL.md) — installation Linux (tarball, build, limites).
- [docs/trinity/README.md](docs/trinity/README.md) — trinité Concordia/Theseus/Continuum (mergée, rien activé par défaut).
- [docs/encoder-bench/REBASE-LINUX-2026-12-11.md](docs/encoder-bench/REBASE-LINUX-2026-12-11.md) — encodeur objectif 2 rebasé/mergé, reste PC.
- Repo : `docs/PROTOCOL.md`, `docs/PRISM-EMBEDDING.md`,
  `docs/LIBOBS-CHANGES.md`, `CHANGELOG.md`, `packages/*/README.md`.
