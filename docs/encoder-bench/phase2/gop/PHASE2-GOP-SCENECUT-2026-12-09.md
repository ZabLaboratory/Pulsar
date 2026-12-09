# Pulsar objectif 2, chantier 1/4 — GOP long + scenecut : rapport

**Date :** 2026-12-09 · **Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1`
(ZabLaboratory/Pulsar), jamais main, jamais merge/release.
**Rien codé dans Pulsar, rien poussé.** Bench, scripts et docs uniquement,
tests locaux Linux. **Zéro run CI Lumencast.**

## 0. Verdict

| Question | Réponse |
|---|---|
| `PULSAR_VIDEO_KEYINT_SEC=10` est-il boot-fixed et exposé par env ? | **OUI, vérifié dans le code** (§1) |
| Le scenecut est-il actif par défaut (seuil 40) ? | **OUI, par défaut libx264, implicite, sans knob** (§1) |
| Keyframes exactement aux Takes 75/150/225 sur le banc ? | **NON — keyframes [0] seulement** (§2) |
| La voie par défaut est-elle sûre / utile quand même ? | **OUI, avec réserves** : −9,1 % de débit, qualité égale ou meilleure, pas de creux post-Take sur ce contenu (§2–§3) |
| Faut-il l'activer pour aligner le GOP sur les Takes ? | **NON — ce n'est pas ce qu'elle fait** (§3) |

La voie par défaut (GOP 10 s + scenecut) est validée comme **réglage
d'économie de débit sans régression**, pas comme **alignement GOP/Take**.
L'alignement reste du ressort du chantier IDR (forçage, patch libobs n° 62).

## 1. Vérification code (lecture seule, gh.py)

Fichiers lus sur main : `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`
(sha `a80a4c5b`, 7 939 lignes), `plugins/obs-x264/obs-x264.c` du fork
ZabLaboratory/obs-studio (sha `3bd44c21`).

| Fait | Preuve exacte |
|---|---|
| `PULSAR_VIDEO_KEYINT_SEC` exposé par env | stub:6313–6317 : `getenv("PULSAR_VIDEO_KEYINT_SEC")`, `atoi`, accepté si `0 ≤ v ≤ 20`, sinon warning + GOP 2 s conservé |
| Valeur appliquée à l'encodeur | stub:6331 : `obs_data_set_int(vEncSettings, "keyint_sec", keyintSec)` |
| Boot-fixed | lu une seule fois dans le chemin de création de l'encodeur (~6262–6360), comme fps / résolution / famille ; seul le bitrate mute en live (`pulsar:SetVideoSettings`) |
| `keyint_sec` → GOP en frames | obs-x264.c:405–406 : `if (keyint_sec) i_keyint_max = keyint_sec * fps_num / fps_den` → 10 s = 600 frames @60 ips, 300 @30 ips |
| Scenecut : jamais réglé par Pulsar | **0 occurrence** de `scenecut` / `sc_threshold` dans le stub et dans `obs-x264.c` |
| Scenecut actif quand même | obs-x264.c:310–312 : `x264_param_default_preset(...)` laisse le défaut libx264, `i_scenecut_threshold = 40` ; aucun override ensuite |
| Aucun knob `buffer_size` / `maxrate` | **0 occurrence** dans le stub : Pulsar ne règle pas la réserve VBV (obs-x264 `use_bufsize=false` → buffer = bitrate) |
| Repli silencieux GOP 2 s | stub:5052–5058 `applyX264Defaults` : `keyint_sec` codé en dur à 2 ; si la création de l'encodeur GPU échoue, le repli x264 ignore `PULSAR_VIDEO_KEYINT_SEC` |
| Tune x264 figé | stub:~6358 : `tune = "zerolatency"` codé en dur pour `obs_x264` (pas de knob tune) |
| `KEYINT_SEC=0` | accepté, mais `keyint_sec=0` laisse `i_keyint_max` au défaut x264 (250 frames) — pas un GOP infini |

## 2. Mesures locales (banc phase 2)

Banc : `bench/bench_phase2_gop.py` (nouveau, `bench_phase1.py` inchangé),
même source que la phase 1 (`source_lossless.mkv`, 10 s, 720p30, 300 frames,
Takes 75/150/225), mêmes métriques (moyennes par frame). Références A et B
relues depuis `results_phase1.json` (méthode identique, comparaisons
homogènes). VMAF absent de ce ffmpeg — non mesuré, pas simulé.

| Variante | Débit | PSNR moy. | PSNR bande texte | PSNR après Take (75/150/225) | PSNR texte après Take | Keyframes | Vitesse |
|---|---|---|---|---|---|---|---|
| A stock (GOP 2 s, réf.) | 1 273 kbps | 61,08 | 56,12 | 60,0 / 63,6 / 64,4 | 55,0 / 58,7 / 59,5 | 0, 60, 120, 180, 240 | 52,9 ips |
| B Take-aware forcé (réf.) | 1 192 kbps | 61,26 | 56,27 | 58,2 / 61,5 / 62,7 | 53,3 / 56,6 / 57,9 | **0, 75, 150, 225** | 50,5 ips |
| **M GOP 10 s + sc40 (voie par défaut)** | **1 157,3** | **61,29** | **56,46** | **62,4 / 63,3 / 63,3** | **57,5 / 58,5 / 58,5** | **0** | 129,7 ips* |
| N M + VBV 4000k | 1 163,1 | 61,23 | 56,38 | 62,4 / 63,2 / 63,2 | 57,5 / 58,4 / 58,4 | 0 | 129,5 ips* |
| O GOP 10 s + sc0 (contrôle) | 1 157,3 | 61,29 | 56,46 | 62,4 / 63,3 / 63,3 | 57,5 / 58,5 / 58,5 | 0 | 116,4 ips* |

\* Vitesses indicatives : la VM était moins chargée que pendant la phase 1
(A/B à ~50 ips) ; les débits et PSNR sont stables, les ips ne le sont pas.

Lecture honnête :

- **M n'a qu'une seule keyframe (frame 0) — 1 I-frame, 299 P.**
  Vérifié par `ffprobe` (`key_frame` et `pict_type`) : aucune I-frame
  aux frames 75, 150, 225. Le scenecut n'a rien détecté.
- **M == O, octet pour octet** (même taille 1 412,8 Ko, mêmes PSNR à
  2 décimales) : scenecut 40 vs scenecut 0 ne change strictement rien
  sur ce contenu. Le scenecut est présent mais muet ici.
- **N ≈ M** (+0,5 % de débit, PSNR identiques) : la réserve VBV ne sert
  à rien quand il n'y a pas d'IDR à nourrir. La réserve n'avait de sens
  qu'avec l'IDR forcée (variante H, phase 1). **N est abandonné.**
- **M bat B après les Takes** (+4,2 / +1,7 / +0,6 dB global ;
  +4,2 / +1,9 / +0,6 dB texte) **et en débit** (−2,9 % vs B, −9,1 %
  vs A) : l'IDR forcée de B, affamée par le VBV à 2500k, coûtait plus
  qu'elle ne rapportait sur ce contenu. Sans IDR du tout, les P-frames
  gèrent les Takes mieux et moins cher.
- **Il n'y a pas de creux post-Take à corriger sur ce contenu** : M
  (sans IDR) est au niveau de A (GOP 2 s) après les Takes. Le creux
  de −3/−4 dB mesuré en 2026-12-08 §5.3 concernait des coupes massives
  (scène → `testsrc2`), pas des Takes Vision-like.

## 3. Pourquoi le scenecut ne détecte pas ces Takes (diagnostics)

Trois diagnostics, tous convergents (encodes jetables dans `/tmp`,
non conservés ; seuls les listes de keyframes sont retenues ici) :

1. **Reproduction K (banc 2026-12-08 §5.3) : le scenecut MARCHE sous
   `zerolatency` dans ce build.** Ré-encodage de `cut720.mkv` (scène A →
   `testsrc2` → scène A), GOP 10 s, sc40, zerolatency, CBR 6000k :
   keyframes **0, 60, 120** — les deux coupes massives détectées à la
   frame exacte. L'hypothèse « `zerolatency` tue le scenecut » est
   **fausse** pour ffmpeg 8.1.2 / libx264 ici.
2. **Taille des Takes mesurée** (différence inter-frame, luma) :
   74→75 : 1,85 % de pixels changés (> 12 niveaux), 149→150 : 16,32 %,
   224→225 : 1,82 %, contre 0,42 % entre deux frames ordinaires
   (100→101, 10→11). Même le plus gros Take ne change que 16 % des
   pixels : 84 % du cadre se prédit parfaitement en inter, le coût
   inter reste très inférieur au coût intra — le critère scenecut
   (intra nettement moins cher qu'inter) n'est jamais atteint.
3. **P1 — seuil 10 au lieu de 40** (zerolatency conservé) : keyframes
   **[0]**. **P2 — sans `tune zerolatency`** (lookahead par défaut
   rétabli), sc40 : keyframes **[0]**. Ni un seuil très sensible ni le
   lookahead ne font déclencher le scenecut sur ces Takes : les coupes
   sont **structurellement sous le critère x264**, pas victimes d'un
   réglage.

Conséquence : aucune valeur de seuil accessible (et il n'y a de toute
façon **aucun knob scenecut dans Pulsar**) ne ferait aligner les IDR
sur des Takes Vision-like. Le scenecut ne protège que les coupes
massives — ce qu'il fait bien (K reproduit). L'alignement garanti sur
les Takes exige le forçage IDR (chantier IDR, patch libobs n° 62).

## 4. Doc d'activation

`bench/GOP10-ACTIVATION.md` (nouveau) : env exacte
(`PULSAR_VIDEO_KEYINT_SEC=10`), ce qui change / ne change pas, risques
(Twitch recommande 2 s d'intervalle keyframe — GOP 10 s hors
recommandation, à vérifier sur l'ingest ; repli silencieux GOP 2 s ;
x264 seulement mesuré), rollback (retirer l'env, respawn).

## 5. Fichiers préparés (locaux, NON poussés)

| Fichier local | Contenu | Cible branche (coordinateur, un seul push groupé) |
|---|---|---|
| `~/workspace/pulsar-encoder/bench/bench_phase2_gop.py` | Banc phase 2 (M/N/O), réutilise `bench_phase1.py` | `docs/encoder-bench/phase2/gop/bench_phase2_gop.py` |
| `~/workspace/pulsar-encoder/bench/results_phase2_gop.json` | Résultats M/N/O (voir annexe B) | `docs/encoder-bench/phase2/gop/results_phase2_gop.json` |
| `~/workspace/pulsar-encoder/bench/out/M_gop10_sc40.mkv`, `N_gop10_sc40_vbv4k.mkv`, `O_gop10_sc0.mkv` | Encodes mesurés | non poussés (binaires, ~4 Mo) |
| `~/workspace/pulsar-encoder/bench/out/psnr_phase2_*.log` (6 fichiers) | Stats PSNR par frame M/N/O | non poussés (logs, régénérables) |
| `~/workspace/pulsar-encoder/bench/GOP10-ACTIVATION.md` | Doc d'activation (voir annexe A) | `docs/encoder-bench/phase2/gop/GOP10-ACTIVATION.md` |
| `~/workspace/pulsar-encoder/PHASE2-GOP-SCENECUT-2026-12-09.md` | Ce rapport | `docs/encoder-bench/phase2/gop/PHASE2-GOP-SCENECUT-2026-12-09.md` |

Note : `bench_phase2_gop.py` importe `bench_phase1.py` (même dossier
localement ; sur la branche, `docs/encoder-bench/phase1/bench_phase1.py`).
Le pousser tel quel impose de l'adapter (chemin `ROOT` local) ou de le
placer à côté de `bench_phase1.py`. Contenu exact en annexe C.

## 6. Ce qui attend le PC Windows ce soir

Sur Desktop-6DJBJGG (RTX 3070), dans le cadre du test Vision
(branche `Anaïs-Recherche-vision-144fps`, tête `e35be22`) :

1. Spawn x264 `PULSAR_VIDEO_KEYINT_SEC=10` ; lire `keyint: 600` dans
   le log x264 (60 ips). Si `keyint: 120` → env non pris ou repli (§1).
2. Vraie scène live (jeu + caméra + 2 Takes) : positions des keyframes
   vs numéros de Take (`ffprobe`), débit, PSNR/VMAF bande texte,
   temps de jointure.
3. Un Take à coupe massive (changement total de scène) : vérifier que
   le scenecut y met une IDR à la frame exacte (K le prouve en banc,
   pas en live).
4. Même spawn en NVENC H.264 : `keyint` effectif + IDR sur coupe
   massive (oui/non) — non mesuré sur Linux, ne pas supposer.
5. Ingest Twitch sous GOP 10 s pendant ≥ 10 min : warnings / drops.
6. Si un point échoue : rollback (retirer l'env, respawn), pas de débat.

**Hors scope de ce chantier (ne pas faire ici) :** forçage IDR au Take
(chantier IDR), ROI (chantier ROI), AV1/NVENC AV1, medium en live,
zéro-copie, VMAF.

## Annexe A — `GOP10-ACTIVATION.md` (contenu exact, pour la branche)

~~~~markdown
# Activation — GOP long 10 s + scenecut (voie par défaut, zéro code)

**Pulsar 3.0.2, famille x264. Statut : mesuré sur banc Linux 2026-12-09
(phase 2 GOP, voir `PHASE2-GOP-SCENECUT-2026-12-09.md`).**
**Verdict honnête : la voie est sûre et fait gagner ~9 % de débit sur le
contenu du banc, mais elle ne met PAS d'IDR sur les Takes Vision-like —
le scenecut ne les détecte pas. Ne pas l'activer en croyant acheter
l'alignement GOP/Take.**

## 1. Activation exacte

Une seule variable, au lancement de Pulsar (boot-fixed, voir §4) :

```text
PULSAR_VIDEO_KEYINT_SEC=10
```

Rien d'autre à changer. Ne pas toucher à `PULSAR_VIDEO_ENCODER`,
`PULSAR_VIDEO_PRESET`, `PULSAR_VIDEO_RATE_CONTROL`, `PULSAR_VIDEO_PROFILE`,
`PULSAR_VIDEO_BITRATE`. Le scenecut n'a **aucune** variable : il est actif
par défaut (seuil 40, défaut libx264) parce que Pulsar ne le règle jamais.

Exemple (spawn Windows, PowerShell) :

```powershell
$env:PULSAR_VIDEO_KEYINT_SEC = "10"
.\pulsar.exe
```

Vérification au démarrage (log Pulsar) :

- ligne `video encoder allocated: family=x264 ...` présente ;
- log x264 (obs-x264) : `keyint: 600` à 60 ips, `keyint: 300` à 30 ips.
  Si le log dit `keyint: 120`, l'env n'a pas été pris (voir §5).

## 2. Ce qui change

| Élément | Avant (défaut) | Après (`KEYINT_SEC=10`) |
|---|---|---|
| `i_keyint_max` x264 | 120 frames @60 ips (2 s) | 600 frames @60 ips (10 s) |
| I-frames sur 10 s de contenu banc | 5 (0, 60, 120, 180, 240 @30 ips) | 1 (frame 0 seulement) |
| Débit réel, contenu banc CBR 2500k | 1 273 kbps | **1 157 kbps (−9,1 %)** |
| PSNR global / bande texte, banc | 61,08 / 56,12 dB | 61,29 / 56,46 dB (≈, +0,2/+0,3 dB) |
| PSNR 10 frames après chaque Take, banc | 60,0 / 63,6 / 64,4 dB | 62,4 / 63,3 / 63,3 dB (pas de creux) |
| IDR sur les Takes (contenu Vision-like) | non (GOP 2 s, IDR toutes les 2 s) | **non plus — scenecut muet** |
| IDR sur coupe massive (changement total de scène) | oui, par scenecut | oui, par scenecut (prouvé §5.3, K) |

## 3. Ce qui ne change PAS

- **Bitrate consigne, preset, profile, tune, rate-control** : CBR,
  veryfast, high, zerolatency — inchangés, aucun knob touché.
- **Latence** : aucun lookahead ajouté, aucune B-frame ; le tune
  `zerolatency` reste en place.
- **Encode-once / fan-out** : un seul encodeur partagé par stream / record /
  replay — le GOP long s'applique à toutes les sorties à la fois.
- **Mutation live** : seul le bitrate reste mutable en live
  (`pulsar:SetVideoSettings`) ; le GOP ne change qu'au respawn.
- **Réserve VBV** : Pulsar ne règle pas `buffer_size` / `maxrate` ;
  la variante N (VBV 4000k) n'apporte rien sans IDR à nourrir
  (1 163 vs 1 157 kbps, PSNR identique) — **ne pas ajouter de réserve
  avec cette voie**.

## 4. Pourquoi ça marche comme ça (code lu, pas supposé)

- `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`
  (main, sha `a80a4c5b`), lignes ~6313–6331 :
  `PULSAR_VIDEO_KEYINT_SEC` lu **une fois au boot**, entier 0–20,
  défaut 2, valeur hors bornes rejetée avec warning (GOP 2 s conservé),
  puis `obs_data_set_int(vEncSettings, "keyint_sec", keyintSec)`.
  **Boot-fixed** : changer la valeur exige un respawn, comme fps /
  résolution / famille d'encodeur.
- `plugins/obs-x264/obs-x264.c` (fork ZabLaboratory/obs-studio,
  sha `3bd44c21`), lignes 405–406 :
  `i_keyint_max = keyint_sec * fps_num / fps_den`.
  Donc 10 s = 600 frames @60 ips, 300 @30 ips.
- **Scenecut : 0 occurrence** dans le stub Pulsar et dans `obs-x264.c`.
  Personne ne le règle : `x264_param_default_preset()` (obs-x264.c:310)
  laisse le défaut libx264, seuil 40. Actif, implicite, sans knob.
- `PULSAR_VIDEO_KEYINT_SEC=0` est accepté mais ne veut pas dire « GOP
  infini » : `keyint_sec=0` laisse `i_keyint_max` au défaut x264 (250
  frames). Ne pas utiliser 0 pour « jamais de keyframe ».

## 5. Risques et limites — lire avant d'activer

1. **Pas d'IDR garantie sur les Takes.** Sur le contenu du banc
   (Takes = changement de couleur d'accent + titre + mise en page,
   2–16 % de pixels changés), le scenecut 40 ne déclenche rien, même
   à seuil 10, même avec lookahead (diagnostics P1/P2). L'alignement
   GOP/Take exige le forçage IDR (patch libobs n° 62, chantier IDR) —
   pas cette voie. En contrepartie, sur ce contenu il n'y a **pas de
   creux post-Take à corriger** : sans IDR, les P-frames gèrent la
   coupe mieux que l'IDR affamée de la phase 1 (variante B).
2. **Intervalle inter-keyframes jusqu'à 10 s.** Conséquences : jointure
   tardive pour un spectateur qui arrive entre deux keyframes, reprise
   après perte de paquets plus lente, seek imprécis sur l'enregistrement.
   Twitch recommande un intervalle de keyframes de 2 s pour l'ingest :
   **un GOP de 10 s est hors recommandation Twitch — à vérifier sur
   l'ingest réel avant tout live** (surveillance des warnings / drops
   côté ingest pendant le test Windows).
3. **Repli silencieux vers GOP 2 s.** Si la création de l'encodeur
   demandé échoue (famille GPU absente), `applyX264Defaults`
   (stub:5052–5058) reconstruit un x264 avec `keyint_sec` **codé en dur
   à 2**, ignorant `PULSAR_VIDEO_KEYINT_SEC`. Vérifier le `keyint:`
   du log à chaque spawn, surtout en famille NVENC/QSV/AMF.
4. **x264 seulement mesuré.** Le `keyint_sec` est passé à toutes les
   familles, mais le comportement scenecut NVENC/QSV/AMF n'est pas
   mesuré ici (pas de GPU sur la VM). Ne pas extrapoler : mesurer sur
   Windows avant d'activer en NVENC.
5. **Scène réelle ≠ banc.** Le banc est un compteur quasi-statique.
   Une vraie scène live (jeu + caméra) a des coupes plus massives que
   le scenecut détectera — ou pas. Le test Windows (§6) tranche.

## 6. Rollback

```text
retirer PULSAR_VIDEO_KEYINT_SEC de l'environnement
(ou la remettre à 2), puis respawn de Pulsar.
```

Aucun état persistant, aucun code, aucune migration. Le GOP 2 s
d'origine est restauré au redémarrage suivant. Vérifier `keyint: 120`
dans le log x264 après rollback.

## 7. Ce qui attend le PC Windows (ce soir)

- Spawn x264 `KEYINT_SEC=10`, lire `keyint: 600` dans le log.
- Sur une vraie scène live (jeu + caméra + 2 Takes) : positions des
  keyframes vs numéros de Take (`ffprobe`), débit, PSNR/VMAF bande
  texte, temps de jointure.
- Un Take à coupe massive (changement total de scène) : vérifier que
  le scenecut y met bien une IDR à la frame exacte.
- Même spawn en NVENC H.264 : `keyint` effectif + IDR sur coupe
  massive (oui/non) — non mesuré sur Linux.
- Ingest Twitch sous GOP 10 s : warnings / drops pendant ≥ 10 min.
- Si l'un de ces points échoue : rollback §6, pas de débat.
~~~~

## Annexe B — `results_phase2_gop.json` (contenu exact)

```json
{
 "M_gop10_sc40": {
  "bitrate_kbps": 1157.3,
  "size_kb": 1412.8,
  "encode_fps": 129.7,
  "encode_s": 2.3,
  "psnr_avg": 61.29,
  "ssim_all": 0.999672,
  "psnr_text_band": 56.46,
  "psnr_text_after_take": {
   "75": 57.51,
   "150": 58.51,
   "225": 58.51
  },
  "psnr_after_take": {
   "75": 62.44,
   "150": 63.25,
   "225": 63.3
  },
  "keyframes": [
   0
  ]
 },
 "N_gop10_sc40_vbv4k": {
  "bitrate_kbps": 1163.1,
  "size_kb": 1419.8,
  "encode_fps": 129.5,
  "encode_s": 2.3,
  "psnr_avg": 61.23,
  "ssim_all": 0.99967,
  "psnr_text_band": 56.38,
  "psnr_text_after_take": {
   "75": 57.5,
   "150": 58.39,
   "225": 58.37
  },
  "psnr_after_take": {
   "75": 62.42,
   "150": 63.16,
   "225": 63.2
  },
  "keyframes": [
   0
  ]
 },
 "O_gop10_sc0": {
  "bitrate_kbps": 1157.3,
  "size_kb": 1412.8,
  "encode_fps": 116.4,
  "encode_s": 2.6,
  "psnr_avg": 61.29,
  "ssim_all": 0.999672,
  "psnr_text_band": 56.46,
  "psnr_text_after_take": {
   "75": 57.51,
   "150": 58.51,
   "225": 58.51
  },
  "psnr_after_take": {
   "75": 62.44,
   "150": 63.25,
   "225": 63.3
  },
  "keyframes": [
   0
  ]
 }
}
```

## Annexe C — `bench_phase2_gop.py` (contenu exact)

Voir le fichier local `~/workspace/pulsar-encoder/bench/bench_phase2_gop.py`
— il importe `bench_phase1.py` (même dossier localement ;
sur la branche : `docs/encoder-bench/phase1/bench_phase1.py`) et réutilise
ses fonctions `run / probe / keyframes / quality / measure`. Les logs PSNR
sont écrits avec le préfixe `psnr_phase1_` par le code réutilisé ; les
fichiers locaux ont été renommés `psnr_phase2_*` après coup.
