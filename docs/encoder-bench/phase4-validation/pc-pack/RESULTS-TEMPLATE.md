# Résultats PC Windows — Pulsar objectif 2, Phase 4 (2026-12-09)

PC : Desktop-6DJBJGG, RTX 3070, pilote : ______, ffmpeg : ______, VMAF : présent / absent.
Pulsar : version ______, libobs pin bd73b922. Test Vision (e35be22) fait AVANT : oui / non.
Opérateur : ______ — chiffres bruts, pas de résumé seul.

## 0. Prérequis (`logs\prerequis.txt`)

- nvidia-smi : ______
- Encoders : h264_nvenc ______ hevc_nvenc ______ libx264 ______ av1_nvenc : ABSENT (attendu)
- Filtres : addroi ______ libvmaf ______
- CPU : ______
- Source : 1280x720, 900 frames, 30,000000 s, corpus v2 (sha256 : ______ — attendu `c6d51001…af7df`, écart noté si différent) : conforme / NON

## 1. Preuve AV1 absent (`logs\preuve_av1_absent.txt`)

Erreur exacte (copier-coller, ne pas paraphraser) :

```
```

## 2. Matrice ffmpeg (`results_pc_windows.json`)

| Var | Débit | PSNR | PSNR texte | Après-Take 300/600 | Keyframes | ips | VMAF | Verdict |
|---|---|---|---|---|---|---|---|---|
| A | | | | / | | | | |
| B | | | | / | | | | |
| M | | | | / | | | | |
| L | | | | / | | | | |
| K | | | | / | | | | |
| NVENC p5 ll | | | | / | | | | |
| NVENC p7 ll | | | | / | | | | |
| NVENC p7 hq | | | | / | | | | |
| NVENC HEVC p7 ll | | | | / | | | | |
| NVENC p7 ll 6M | | | | / | | | | |

(H et J retirés Phase 6 — réserve VBV 4000k et medium abandonnés, voir README.)

Écarts vs réf. Phase 5 corpus v2 (attendus — sens confirmé ou infirmé, une phrase par variante) :

- A : ______ (attendu 2 537,2 kbps, PSNR 36,89, texte 35,53, VMAF 96,85, keyframes toutes les 60)
- B : ______ (attendu 2 515,8 kbps, PSNR 36,70, texte 34,67, VMAF 96,55, keyframes 0,300,600)
- M : ______ (attendu = B à 2 décimales, keyframes 0,300,600)
- L : ______ (attendu 2 516,6 kbps, PSNR 37,13, texte 38,98, VMAF 97,23)
- K : ______ (attendu 2 513,3 kbps, PSNR 37,28, texte 43,51, VMAF 97,43 — meilleure)
- NVENC : ______

## 3. Builds (`logs\build_*.log`)

| Branche | Tête vérifiée | Build | Log | Notes |
|---|---|---|---|---|
| patch62 `2e854151` | | OK / ÉCHEC | | `git am` 62 patches : ______ ; NV_ENC_PIC_FLAG_FORCEIDR résout : oui / non |
| reconfigure `76a5b88c` | | OK / ÉCHEC | | |
| roi-solar `ad18b4b7` | | OK / ÉCHEC | | |
| roi-prism `dc6483d7` | | OK / ÉCHEC | | |
| gop10 `31f63b67` | | OK / ÉCHEC | | |

## 4. Voie 0 — GOP 10 s

- Spawn x264 `KEYINT_SEC=10` : log `keyint:` ______ (attendu 600 @60 ips)
- Keyframes vraie scène : ______ (attendu IDR aux Takes sur coupes franches, M = B ; [0] seul seulement sur contenu quasi statique sans coupe détectée)
- Coupe massive : IDR à la frame exacte : oui / non, frame ______
- Preuve correctif repli : log `x264 fallback: keyint_sec=10` : oui / non ; `keyint:` ______
- Débit GOP 10 vs GOP 2 sur même scène : ______ kbps vs ______ kbps (attendu ≈ −0,84 %)
- Ingest Twitch ≥ 10 min : warnings ______ drops ______ → GO / NO-GO live
- Rollback vérifié (`keyint: 120` après retrait) : oui / non
- **Verdict voie 0 : GO / NO-GO — ______**

## 5. Voie 3 — reconfigure NVENC (10 critères)

| # | Critère | Résultat | GO/NO-GO |
|---|---|---|---|
| 1 | Build MSVC OK | | |
| 2 | Log boot ARMED (family=nvenc, CBR) | | |
| 3 | 100 Takes : keyframes ±1 (idéal ±0) — exact __/100, ±1 __/100 | | |
| 4 | 0 frame perdue / Take | | |
| 5 | Durée reconfigure < 5 ms | | |
| 6 | PSNR après-Take ≥ B ; débit IDR ≤ maxrate | | |
| 7 | Takes rapprochés (2 s) : PSNR global vs GOP 10 sans reconfigure | | |
| 8 | CQP : no-op, log `skipped (CQP)` | | |
| 9 | x264 : no-op, log `skipped (encoder is not NVENC)` | | |
| 10 | Latence Take p95 ≤ 78 ms (p50 __, p95 __) | | |

**Verdict voie 3 : GO / ABANDON (retour voie 0) — ______**

## 6. Voie 1 — patch libobs 62

- Patch 0065 dans `patches/` + entrée LIBOBS-CHANGES collée : oui / non
- `git am` 62 patches sans conflit : oui / non
- `build-win.ps1` : 0 erreur, `NV_ENC_PIC_FLAG_FORCEIDR` résout : oui / non
- 100 Takes x264 : exact __/100, ±1 __/100 ; p95 __ ms
- 100 Takes NVENC H.264 : exact __/100, ±1 __/100 ; p95 __ ms
- 100 Takes NVENC HEVC : exact __/100, ±1 __/100 ; p95 __ ms
- Débit/PSNR vs variante B : ______ (réserve VBV 4000k abandonnée Phase 6 — plus de mitigation)
- Test ABI (module stock) : enregistrement normal, `request_keyframe` NULL : oui / non
- **Verdict voie 1 : GO / NO-GO / À REPRENDRE — ______**

## 7a. ROI Solar (un seul émetteur actif)

- `npm test` + `typecheck` + `lint` Solar : verts / NON (log : ______)
- Câblage émetteur appliqué : oui / non (fichiers touchés : ______)
- Round-trip nominal : réponse exacte (copier-coller) :

```
```

- Log Pulsar `[pulsar-scene-hints] applied=2/2` : oui / non ; snapshot : ______
- Rejets 2a–2k : __/11 `accepted=false, applied_regions=0`, encodeur inchangé : oui / non
- TTL 500 ms (expired=1 après 600 ms) : oui / non
- A/B x264 : débit ______ → ______ ; PSNR texte ______ → ______ dB ; global ______ → ______ (attendu K : texte +8,84 dB vs B, débit ~0 %)
- A/B NVENC H.264 : débit ______ → ______ ; PSNR texte ______ → ______ dB ; global ______ → ______
- `clear_roi` à chaque Take (pas de carte survivante) : oui / non
- Carte par défaut (`PULSAR_SCENE_HINTS_DEFAULT_MAP=1`) : applied_regions ______ ; bande adaptée à la scène : oui / non
- Émetteur Solar ARRÊTÉ avant §7b : oui / non
- **Verdict ROI Solar : GO / NO-GO — ______**

## 7b. ROI Prism (fond seul)

- `npm run typecheck` + vitest Prism : verts / NON
- Gate off : 2 Takes, 0 appel `SetSceneHints`, p95 ______ ms : oui / non
- Gate on : journal « Hints de scène émis » (copier-coller) :

```
```

- Log Pulsar `applied=1/1` : oui / non ; snapshot : ______ ; un seul `GetVideoSettings` : oui / non
- A/B x264 fond seul : débit ______ → ______ ; PSNR texte ______ → ______ dB
- A/B NVENC H.264 fond seul : débit ______ → ______ ; PSNR texte ______ → ______ dB
- Respawn (nouveau runtimeInstanceId) : nouveau `GetVideoSettings` puis accepté : oui / non
- **Verdict ROI Prism : GO / NO-GO — ______** (rappel : fond seul ≠ gain texte +8,84 dB)

## 8. Cap ROI QSV

**Non applicable sur ce PC** (Ryzen 7 3800X, pas d'iGPU Intel, pas de QSV).
Vérifié : spawn QSV impossible / absent : ______. Patch v1 en attente d'une machine Intel.

## 9. Latence Take p95 (sonde #253, 1080p60, RTMP loopback, décodage logiciel)

| Spawn | p50 | p95 | n | Verdict |
|---|---|---|---|---|
| stock x264 | | | 100 | |
| GOP 10 x264 | | | 100 | |
| NVENC p7 ull | | | 100 | |
| NVENC qualité | | | 100 | |
| NVENC défaut p5 | | | 100 | |
| reconfigure | | | 100 | |
| patch62 x264 | | | 100 | |
| patch62 NVENC H.264 | | | 100 | |
| patch62 NVENC HEVC | | | 100 | |

Réf. 73–78 ms. Règles : p95 ≤ 78 GO ; ≤ 68 gain réel ; gain < 10 ms = bruit ; > 78 NO-GO.

## 10. Zéro-copie D3D11 (mesure seulement, aucune décision)

| Spawn | Latence étape encode | CPU Pulsar (3×) | GPU util. / enc. fps / enc. latence |
|---|---|---|---|
| | | / / | |

## 11. Décisions pour le 15 janvier 2027 (à trancher sur ces chiffres)

- Réserve VBV 4000k : **ABANDONNÉE Phase 5/6** (aucun effet sur corpus réel) — ne pas réactiver.
- Voie 0 GOP 10 s en live : oui / non (réserve Twitch : ______)
- Voie 3 reconfigure armée en live : oui / non
- Voie 1 patch 62 : go / no-go (maintenance 62e patch acceptée : oui / non)
- ROI Solar activée : oui / non ; carte par défaut opt-in : oui / non
- ROI Prism activée (filet fond seul) : oui / non
- Émetteur retenu en v1 : Solar / Prism (un seul)
