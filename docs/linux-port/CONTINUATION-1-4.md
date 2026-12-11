# Continuation chantiers 1-4 — résumé branche

**Date :** 2026-12-11 — socle Linux Pulsar, suite des étapes 1-8.
Rapport complet hors repo : `CONTINUATION-1-4-2026-12-11.md`
(dossier de l'objectif). Main non touchée, aucun merge, zéro CI.

## 1. Tarball release

`--build-type` sur les 4 scripts Linux (défaut Debug inchangé).
Release : `scripts/build-linux.sh --build-type RelWithDebInfo
--package` → tarball 6,8 Mo / 1334 entrées / 23 plugins, vérifié
depuis extraction propre (probes pass=3 fail=0, SIGTERM exit 0),
CTest RelWithDebInfo 13/13. Binaires strippés bien plus petits
qu'en Debug (pulsar −44 %, obs-websocket −72 %) ; gzip légèrement
plus gros (+2,1 %, code -O2 moins compressible).
Bugs corrigés : script fork non idempotent (reset/clean + compteur
de série vérifié, échec dur si incomplet), chemin relatif des
extraits, cibles plugins complètes + obs-ffmpeg-mux (un rundir
frais livrait 9 plugins au lieu de 23).

## 2. Numérotation

File d'allocation append-only : `NUMEROTATION-PATCHES.md`.
0066 IDR, 0067 ROI QSV (à renommer sur sa branche), 0068
présentation (ex-0067), 0069 smq POSIX (ex-0068), 0070 ROI VAAPI.
Renommages + scripts + docs alignés, série réappliquée 32/32.

## 3. Orphelins shm (patch 0069)

Writer : flock(LOCK_EX) sur le fd shm à vie (libéré par le noyau
au SIGKILL) + estampille pid/start-time/protocole dans
reserved[3..6]. `video_queue_sweep_orphans()` balaye /dev/shm au
create ; récupération seulement si verrou libre et writer
prouvablement parti, ou STOPPING (legacy : STOPPING ou > 300 s).
Sémaphore orphelin seul récupéré sous propriété du shm. Writer
vivant jamais volé. Code Windows : zéro ligne supprimée.
Test `return-queue-orphan` (CTest) : SIGKILL → reclaim, vivant
refusé, sem seul, sweep explicite — PASS, /dev/shm propre.

## 4. ROI VAAPI (patch 0070)

Au pin : ni cap ni consommation des régions dans
obs-ffmpeg-vaapi.c (pas un simple oubli comme QSV v1). FFmpeg
consomme AV_FRAME_DATA_REGIONS_OF_INTEREST (roi_allowed
H.264/HEVC, gate driver). Patch : cap H.264/HEVC (copy+texture) +
side-data attaché dans vaapi_encode_internal, qoffset=-priority.
AV1 non déclaré (roi_allowed non établi). Caps vérifiés dans le
.so construit (0x18/0x12) ; encoder-roi-probe exige le cap quand
ffmpeg_vaapi s'enregistre (SKIP explicite sans GPU). Effet ROI :
machine Linux avec GPU VAAPI, non simulé.

## Tester

```bash
scripts/build-linux.sh --build-type RelWithDebInfo --package
ctest --test-dir ../pulsar-build-relwithdebinfo --output-on-failure  # 13/13
tar -xzf dist/pulsar-linux-x64-v3.0.3.tar.gz -C /tmp/essai
scripts/run-probes.sh --exe /tmp/essai/pulsar-linux-x64-v3.0.3/bin/pulsar  # pass=3
```
