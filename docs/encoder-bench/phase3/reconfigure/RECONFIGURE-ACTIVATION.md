# Voie reconfigure NVENC — activation et validation PC

Branche : `Anaïs-Recherche-pulsar-idr-reconfigure` (ZabLaboratory/Pulsar).
Fichier patché : `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`.

## Activation

Variable d'environnement, lue **une fois au boot** (boot-fixed) :

```
PULSAR_TAKE_IDR_RECONFIGURE=1
```

- Défaut (variable absente, `0`, `false`, `off`, `no`, ou valeur invalide) :
  **détour désarmé** — comportement rigoureusement identique à main.
- `1` / `true` / `on` / `yes` : détour armé (si l'encodeur lié est NVENC
  CBR/VBR, sinon no-op avec log).

Vérification au boot (log) :

```
[pulsar-take-idr] reconfigure detour ARMED (family=nvenc rate_control=CBR encoder=jim_nvenc)
[pulsar-take-idr] reconfigure detour off (family=x264 rate_control=CBR encoder=obs_x264)
```

**Piège défaut réel Pulsar :** `PULSAR_NVENC_LOW_LATENCY=1` force tune
**`ull`**, pas `ll` ; preset NVENC par défaut **p5**, pas p7. Le spawn de
validation est donc p5/ull (le défaut réel), pas p7/ll.

## Spawn de validation (PC Windows, Desktop-6DJBJGG, RTX 3070)

```
PULSAR_VIDEO_ENCODER=nvenc
PULSAR_TAKE_IDR_RECONFIGURE=1
PULSAR_VIDEO_RATE_CONTROL=CBR
PULSAR_VIDEO_BITRATE=2500
PULSAR_VIDEO_KEYINT_SEC=10
```

Build MSVC du stub patché d'abord (la compilation complète est impossible
dans la VM Linux — pas d'en-têtes OBS/Qt ni de MSVC).

## Procédure de validation (10 points, cf. rapport §5)

1. Build MSVC OK.
2. Log de boot `ARMED (family=nvenc rate_control=CBR ...)`.
3. 100 Takes (sonde #253) : `ffprobe -show_frames` — keyframes aux
   `frameId` des Takes, tolérance ±1 frame (idéal ±0).
4. Frames perdues / Take : 0 attendu (compteur encodeur + sortie).
5. Durée du reconfigure (log autour de l'appel) : estimée < 5 ms.
6. PSNR 10 frames après Take ≥ variante H (réserve VBV 4000k) ; débit
   instantané à l'IDR ≤ maxrate.
7. Takes rapprochés (toutes les 2 s) : PSNR global vs GOP 10 s sans reconfigure.
8. CQP : no-op vérifié — aucune keyframe forcée, log `skipped (CQP)`.
9. x264 : no-op vérifié — log `skipped (encoder is not NVENC)`.
10. Latence Take p95 ≤ 78 ms (réf. 73-78 ms logiciel).

Logs attendus par Take (armé, NVENC CBR) :

```
[pulsar-take-idr] Take <id> frame <n>: NVENC reconfigure requested (forceIDR on next encode)
```

## Rollback

Retirer `PULSAR_TAKE_IDR_RECONFIGURE` de l'environnement + respawn.
Aucun autre changement nécessaire : désarmé, le code est inerte.

## Critère d'adoption pour le 15 janvier 2027

Armer en live **seulement si** les points 3, 4, 6, 7, 10 passent. Sinon :
détour abandonné, retour à la voie 0 (GOP long + scenecut, chantier 1),
en attendant la voie 1 (patch libobs n° 62, décision Mathias en attente).
