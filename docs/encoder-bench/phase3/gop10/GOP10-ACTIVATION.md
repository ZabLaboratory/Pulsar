# Activation — GOP long 10 s + scenecut (voie par défaut, zéro code Pulsar au runtime)

**Pulsar 3.0.2, famille x264. Statut : mesuré sur banc Linux 2026-12-09
(phase 2 GOP, re-validé phase 3), correctif du repli x264 en branche
`Anaïs-Recherche-pulsar-gop10` (patch `pulsar-frontend-stub-gop10-fallback.patch`).**
**Verdict honnête : la voie est sûre et fait gagner ~9 % de débit sur le
contenu du banc, mais elle ne met PAS d'IDR sur les Takes Vision-like —
le scenecut ne les détecte pas. Ne pas l'activer en croyant acheter
l'alignement GOP/Take. Le GOP long seul ne remplace pas l'IDR forcée
(patch libobs n° 62, chantier IDR).**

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
| IDR sur coupe massive (changement total de scène) | oui, par scenecut | oui, par scenecut (prouvé §5.3 phase 2, K) |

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

### 4b. Le piège du repli x264 — CORRIGÉ dans cette branche

Sur main, si la création de l'encodeur demandé échoue (famille GPU
absente, ou `create()` null), `applyX264Defaults` (stub :5052–5058)
reconstruisait un x264 avec `keyint_sec` **codé en dur à 2**, ignorant
`PULSAR_VIDEO_KEYINT_SEC` — et le parse de l'env vivait à l'intérieur
du `if (!encoderFallback)`, donc il n'était même pas exécuté dans ce
cas. Un spawn NVENC en échec + `KEYINT_SEC=10` produisait
silencieusement un GOP 2 s. Coût mesuré (variante Q, phase 3) :
**1 284,6 kbps au lieu de 1 157,3 (+11,0 %)**, keyframes
0, 60, 120, 180, 240 — le gain du GOP 10 s entièrement perdu, sans
aucun message.

Correctif (`pulsar-frontend-stub-gop10-fallback.patch`, 3 hunks,
+13/−9 lignes, base main sha `a80a4c5b`) :

1. `applyX264Defaults(s, bitrate, keyintSec)` — le `keyint_sec` devient
   un paramètre au lieu du littéral 2.
2. Le parse de `PULSAR_VIDEO_KEYINT_SEC` est remonté **avant** le
   `if (!encoderFallback)` : il s'exécute dans les deux chemins.
3. Le site d'appel du repli passe `keyintSec` et loggue
   `[pulsar-frontend-stub] x264 fallback: keyint_sec=%d`.

Quand l'env est absent, `keyintSec` vaut 2 : **le repli reste
byte-identique**. Les autres réglages du repli (bitrate, CBR, veryfast,
high, zerolatency) sont inchangés. Vérifications locales :
`check_gop10_fix.py` **12/12** sur le fichier patché (6/12 sur le
pristine — contrôle négatif qui prouve le piège), harnais g++ du bloc
de parse verbatim **8/8 cas** (`test_keyint_parse.py`). Le patch
s'applique proprement sur une copie vierge de main (`patch --dry-run`
+ application, fichier résultant octet-identique). **Compilation MSVC
+ OBS + Qt non faite ici — à prouver sur Windows avant tout merge.**
Vérifier la présence du correctif sur un spawn en repli : la ligne
`x264 fallback: keyint_sec=10` doit apparaître dans le log.

## 5. Risques et limites — lire avant d'activer

1. **Pas d'IDR garantie sur les Takes.** Sur le contenu du banc
   (Takes = changement de couleur d'accent + titre + mise en page,
   2–16 % de pixels changés), le scenecut 40 ne déclenche rien, même
   à seuil 10, même avec lookahead (diagnostics P1/P2, phase 2).
   L'alignement GOP/Take exige le forçage IDR (patch libobs n° 62,
   chantier IDR) — pas cette voie. En contrepartie, sur ce contenu il
   n'y a **pas de creux post-Take à corriger** : sans IDR, les
   P-frames gèrent la coupe mieux que l'IDR affamée de la phase 1
   (variante B).
2. **Intervalle inter-keyframes jusqu'à 10 s.** Conséquences : jointure
   tardive pour un spectateur qui arrive entre deux keyframes, reprise
   après perte de paquets plus lente, seek imprécis sur l'enregistrement.
   Twitch recommande un intervalle de keyframes de 2 s pour l'ingest :
   **un GOP de 10 s est hors recommandation Twitch — à vérifier sur
   l'ingest réel avant tout live** (surveillance des warnings / drops
   côté ingest pendant le test Windows).
3. **Repli silencieux vers GOP 2 s — corrigé, à vérifier sur Windows.**
   Sur main, voir §4b. Avec le correctif, le repli honore `KEYINT_SEC`
   et le loggue. Sans le correctif, vérifier le `keyint:` du log à
   chaque spawn, surtout en famille NVENC/QSV/AMF.
4. **x264 seulement mesuré.** Le `keyint_sec` est passé à toutes les
   familles, mais le comportement scenecut NVENC/QSV/AMF n'est pas
   mesuré ici (pas de GPU sur la VM). Ne pas extrapoler : mesurer sur
   Windows avant d'activer en NVENC.
5. **Scène réelle ≠ banc.** Le banc est un compteur quasi-statique.
   Une vraie scène live (jeu + caméra) a des coupes plus massives que
   le scenecut détectera — ou pas. Le test Windows (§6) tranche.
6. **`KEYINT_SEC` non numérique** (`"abc"`) : `atoi` renvoie 0, accepté
   comme 0 (GOP 250 frames par défaut x264). Comportement pré-existant,
   non changé par le correctif — ne pas passer de valeur non numérique.

## 6. Rollback

```text
retirer PULSAR_VIDEO_KEYINT_SEC de l'environnement
(ou la remettre à 2), puis respawn de Pulsar.
```

Aucun état persistant, aucune migration. Le GOP 2 s d'origine est
restauré au redémarrage suivant. Vérifier `keyint: 120` dans le log
x264 après rollback. Si le correctif de branche est appliqué, le
rollback de l'env suffit aussi : le repli retombe sur `keyint_sec=2`
par défaut, comme avant.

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
- **Preuve du correctif** : compiler le stub patché (MSVC + OBS + Qt),
  spawn avec une famille GPU indisponible + `KEYINT_SEC=10`, vérifier
  `x264 fallback: keyint_sec=10` dans le log et `keyint: 600` côté
  x264 (au lieu de 120 sans correctif).
- Si l'un de ces points échoue : rollback §6, pas de débat.
