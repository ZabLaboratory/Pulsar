# ÉTAPE 7-8 — B3 shared-memory-queue POSIX + packaging/CI (résumé branche)

**Date :** 2026-12-11 — socle Linux Pulsar, itérations 7 (B3) et 8
(packaging G1/G2 + CI H3). Hors périmètre v1 inchangé : browser/CEF,
caméra virtuelle (B4), nv-filters.

## B3 — `shared-memory-queue` POSIX (patch 0068)

Le fichier du fork au pin fait 229 lignes (pas 609 : les patches
0011/0023/0035/0040/0048 qui l'étendent ne sont pas dans la série
Linux) et était Win32 uniquement. `patches-linux/0068-…` garde le
code Windows byte-identique sous `#ifdef _WIN32` et ajoute le
backend POSIX : `shm_open`/`mmap` (lecteur `PROT_READ`, atomic loads
uniquement) + sémaphore nommé d'exclusion writer (`O_EXCL`, unlink
au close avec l'objet shm). Layout inchangé ; `reserved[0..2]`
portent magic/version/taille de frame-header. Files nommées =
layout 0011/0023 (seqlock + metadata 576 o), `OBSVirtualCamVideo` =
header legacy 32 o. API étendue 0011/0023/0048 déclarée sans
condition, implémentée côté POSIX.

Test `return-queue-runtime` activé sur Linux (mêmes checks, producteur
pthread, + refus second writer + compteurs torn=0) : PASS, 910
publications cohérentes échantillonnées sur 1000 (gap=89, torn=0). Writer/reader
inter-processus : PASS. `/dev/shm` propre après close.

Limite : writer tué brutalement → shm + sémaphore orphelins,
récupérés seulement si état `STOPPING` (sinon suppression manuelle
`/dev/shm/pulsar-smq-*`).

## Packaging (G1/G2)

- `scripts/package-linux.sh` : tarball
  `dist/pulsar-linux-x64-v3.0.3.tar.gz` (6,5 Mo, stage 25 Mo
  strippé, 1389 entrées) au layout rundir (`bin/pulsar`,
  `lib/x86_64-linux-gnu/{libobs,libobs-opengl,libobs-frontend-api,
  obs-plugins}`, `share/obs`), RUNPATH nettoyé par patchelf si
  présent, `.sha256` à côté. Dépendances système non embarquées
  (liste apt noble dans `INSTALL.md`).
- Vérifié : extraction dans un dossier propre, `run-probes.sh --exe`
  depuis l'extraction — loopback PASS, plugins PASS, SIGTERM exit 0
  (pass=3 fail=0).
- `docs/linux-port/INSTALL.md` : prérequis, tarball, build, test,
  limites. `scripts/build-linux.sh` n'est plus un stub : il orchestre
  fork → pulsar → package (`--package`).
- Build `Debug` strippé : fonctionnel, pas optimisé release.

## CI (H3)

Job `linux-native` défini pour `.github/workflows/pipeline.yml`
(ubuntu-24.04, fork depuis le submodule `upstream/`, CTest, tarball
en artefact). **Blocage push mesuré** : `push_files` refuse le
fichier workflow (`403 Resource not accessible by integration`,
l'intégration GitHub n'a pas le scope workflows) — le diff exact est
livré dans `docs/linux-port/pipeline-linux-native.patch`
(`git apply` à la racine) et attend un push par Mathias ou un scope
workflows. Aucun run déclenché. `build-linux-fork.sh` génère les copies LF des
patches depuis `patches/` si `patches-lf/` est absent (clone frais /
CI) et accepte `--fork-dir`.

## Reste / exige du matériel

Encode VAAPI/NVENC/QSV réel, affichage GPU, latence présentation :
machine Linux avec GPU. Build release du tarball. Collision numéro
0066/0067/0068 à trancher à l'entrée dans `patches/` de main.
