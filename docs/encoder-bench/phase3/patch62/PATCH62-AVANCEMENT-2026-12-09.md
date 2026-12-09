# Pulsar objectif 2 — Chantier 1/6 : patch libobs n° 62 (IDR au Take)

**Date :** 2026-12-09. **Branche :** `Anaïs-Recherche-pulsar-idr-patch62`
(ZabLaboratory/Pulsar), créée depuis main `66bff3f3e17279dbce4c4203bcfeb7f5fb337e22`,
jamais main, jamais merge/release. **Zéro run CI Lumencast, tests locaux
uniquement. Rien appliqué dans Pulsar, rien dans le fork** : le patch est
livré comme fichiers `.patch` prêts à appliquer, vérifiés sur des copies
exactes des sources au pin.
**Décision Mathias 2026-12-09 07:34 CET :** toutes les solutions en
parallèle, en autonomie, une branche par solution — ce chantier est le
patch 62 ; les 5 autres chantiers ne sont pas touchés.
**Note Pulsar : 14,5/20 inchangée** — recherche + code en branche non
validé sur Windows, pas de code livré en production.

## 0. Résumé — verdict

| Question | Réponse |
|---|---|
| API `obs_encoder_request_keyframe` | **Implémentée** : dispatch libobs + callback optionnel append-only + câblage x264 / NVENC + hook Take (86 insertions, 6 fichiers fork) |
| Hook Take | **Implémenté** : 1 hunk, 18 insertions, dans `OnDualLaneCutCommitted`, sans nouveau membre |
| Application du patch | **Vérifiée** : `git apply --check` OK, `git am` OK (la voie de `build-win.ps1`), fichiers octet-identiques à l'application par script |
| Vérificateur statique | **30/30** arbre patché, **32/32** arbre pristine (contrôle négatif) |
| Harnais C (logique non-GPU) | **11/11** (consommation unique, flush, coalescence, dispatch NULL, 200k set/consume concurrents) |
| Compilation Windows MSVC | **Non faite ici, impossible sur cette VM** (pas de MSVC, pas d'OBS, pas de GPU) — reste à faire |
| Preuve live (IDR sur la coupe) | **Attend le PC** : build fork + stub, 100 Takes, keyframes vs frameId ±1, Take p95 ≤ 78 ms |
| Numéro de fichier | **0065, pas 0062** — 0062 est déjà pris (voir [C6]) |
| QSV / AMF | Non couverts en v1 (retour `false`, Take non bloqué) — chantier cap QSV séparé |

## 1. Ce qui a été vérifié au pin — corrections au DRAFT raffiné (phase 2, chantier 3)

Le DRAFT raffiné (`take-idr-voie1-patch62-REFINED.patch`) était écrit
sur la **branche par défaut** GitHub. Ce chantier a relu chaque ancre
**au pin `bd73b922`** (fork OBS 32.1.2) et sur **main `66bff3f3`**
(Pulsar), via un fetcher `ref` dédié (`fetch_at_ref.py`, même flux
d'authentification que `gh.py`, qui n'a pas d'option `ref`). Cinq
corrections, toutes vérifiées par grep sur les fichiers lus :

**[C6] 0062 déjà pris → le fichier est `0065`.** `patches/` contient
61 fichiers, numéros 0006–0064 (doublons 0022 et 0046 documentés :
« Numeric prefixes alone are not unique patch identifiers »).
`patches/0062-fix-nvidia-audio-settings-worker.patch` existe. Le « n° 62 »
du chantier est le **62e fichier du stack**, classé 0065. Le nom du
patch et les commentaires disent `0065` ; le rapport garde « patch 62 »
comme nom de chantier. `build-win.ps1` applique par `git am` en ordre
lexical : 0065 s'applique après 0064, sans conflit de nom.

**[C7] `struct nvenc_data` vit dans `nvenc-internal.h`, pas `nvenc.h`.**
`plugins/obs-nvenc/nvenc.h` n'existe pas au pin (404). La struct est
dans `plugins/obs-nvenc/nvenc-internal.h:62-119`, `can_change_bitrate`
:77, `roi_increment` :109. Le champ est ajouté après `roi_increment`
(:109). `nvenc.c` inclut `nvenc-internal.h` (:1).

**[C8] Pas de nouveau membre stub.** Le DRAFT raffiné ajoutait
`videoEncoder_` à `PulsarFrontendAPI` (hunks 6a-6c). Inutile : la classe
possède **déjà** le membre privé `obs_encoder_t *videoEncoder = nullptr;`
(stub :3856, section `private:` ouverte :3303, classe close :3939),
assigné au setup (:6357/:6372), attaché aux 3 sorties (:6380-6388),
releasé + nullé au teardown (:7154-7156). Le hook utilise
`self->videoEncoder` directement — un seul hunk, zéro membre ajouté,
zéro pose/effacement. (La télémétrie a bien son propre `videoEncoder_`
:2770, mais il n'est posé qu'après le early-return de `initialize()`
:787 : il est null sans traçage `PULSAR_TRACE_*`, donc inutilisable
comme relais — le membre de la classe n'a pas cette limitation.)

**[C9] Numéros de ligne du DRAFT corrigés (branche par défaut → pin).**

| Ancre | DRAFT raffiné | Pin `bd73b922` / main |
|---|---|---|
| `obs-encoder.h` fin de struct (`get_priming_samples`) | :359 | **:349 / `};` :350** |
| `obs.h` API ROI | :2424-2433 | **:2313-2322** |
| `obs-encoder.c` `get_roi_increment` | :2060-2063 | :2060-2063 ✓ |
| `obs-x264.c` `obs_x264_encode` | :780-795 | **:777**, `init_pic_data` :790, `x264_encoder_encode` :795 |
| `obs-x264.c` struct / `roi_increment` | ~:62 | :46 / :62 ✓ |
| `nvenc.c` `nvenc_encode_base` | :1279-1320 | **:1272** |
| `nvenc.c` `encodePicFlags = EOS` | :1031 | **:1024** |
| `nvenc.c` `forceIDR` / `resetEncoder` | :110 / :109 | :110 / :109 ✓ |
| `nvenc.c` six infos | :1402-1503 | **:1391-1502** |
| Stub `OnDualLaneCutCommitted` / `takeCommitted` / setup / teardown | :5914 / :6022 / :6390 / :7154 | :5914 / :6025-6027 / :6357 / :7155 ✓ |

**[C10] `os_atomic_*` exige `#include <util/threading.h>`.**
Les helpers vivent dans `util/threading-windows.h` / `threading-posix.h`
(`os_atomic_set_bool` :106 / :64, `os_atomic_load_bool` :122 / :74),
inclus via `util/threading.h`. Ni `obs-x264.c` ni `nvenc.c` ne l'incluent
(transitivement ou non : 0 occurrence de `os_atomic` dans les deux
fichiers aujourd'hui, `obs.h` n'inclut pas `threading.h`). Le patch
ajoute l'include explicitement dans les deux fichiers — sans lui, le
code ne compile pas. Le champ reste `volatile bool`, l'idiome exact de
`struct obs_encoder` (`volatile bool active/paused`, `obs-internal.h`
:1379-1380, manipulés par `os_atomic_*` dans `obs-encoder.c` :22-23).

**Faits nouveaux vérifiés au pin :**

- **ABI prouvée, pas supposée.** `obs_register_encoder_s` est défini
  dans `libobs/obs-module.c:1126`. `REGISTER_OBS_DEF` (:894-913) fait
  `struct obs_encoder_info data = {0};` puis `memcpy(&data, info, size_var)`
  après avoir refusé `size_var > sizeof(data)` avec un log d'erreur.
  Conséquence double : un module stock (struct courte) s'enregistre
  normalement et son `request_keyframe` vaut NULL → le dispatch retourne
  `false` ; un module compilé contre l'en-tête patché face à une libobs
  stock est **refusé proprement, pas mal lu**. Le callback en fin de
  struct est sûr dans les deux sens.
- **`nvenc_encode_base` est bien l'unique funnel.** Les trois chemins
  d'encode l'appellent : CUDA/soft (`nvenc-cuda.c:325`), D3D11/texture
  (`nvenc-d3d11.c:263`), OpenGL (`nvenc-opengl.c:144`). Une seule
  consommation du drapeau couvre les six infos (H.264/HEVC/AV1 × tex/soft).
- **x264 : un seul point d'encode.** `.encode = obs_x264_encode` seul
  (pas de `encode_texture`), `packet->keyframe = pic_out->b_keyframe` :695.
- **`obs_encoder_valid` = `obs_ptr_valid`** (`obs-internal.h:102`) : le
  dispatch utilise la même validation que les API ROI.
- **QSV : toujours aucun chemin de forçage** (`ForceKey|InsertIdr` 0
  occurrence dans `obs-qsv11.c`) — v1 sans QSV confirmée, retour `false`.

## 2. Ce qui est implémenté

### 2.1 Patch fork : `0065-feat-libobs-encoder-request-keyframe.patch`

Format `git format-patch` (applicable par `git am`, la voie de
`build-win.ps1`), généré par git depuis l'application du patch, pas
écrit à la main. **86 insertions, 0 suppression, 6 fichiers.**

| Fichier | Contenu |
|---|---|
| `libobs/obs-encoder.h` | Callback optionnel `bool (*request_keyframe)(void *data);` ajouté **en fin** de `struct obs_encoder_info`, après `get_priming_samples` (:349) |
| `libobs/obs.h` | `EXPORT bool obs_encoder_request_keyframe(obs_encoder_t *encoder);` après l'API ROI (:2322) |
| `libobs/obs-encoder.c` | Dispatch : `obs_encoder_valid` → `false` si pas de callback → forward vers `info.request_keyframe(context.data)` |
| `plugins/obs-x264/obs-x264.c` | `#include <util/threading.h>` ; champ `volatile bool request_keyframe` après `roi_increment` ; setter `obs_x264_request_keyframe` ; consommation dans `obs_x264_encode` après `init_pic_data` (`pic.b_keyframe = 1`, une fois, pas au flush) ; `.request_keyframe` dans `obs_x264_encoder` |
| `plugins/obs-nvenc/nvenc-internal.h` | `#include <util/threading.h>` ; champ `volatile bool request_keyframe` après `roi_increment` |
| `plugins/obs-nvenc/nvenc.c` | Setter `nvenc_request_keyframe` ; consommation dans `nvenc_encode_base` (`params.encodePicFlags \|= NV_ENC_PIC_FLAG_FORCEIDR`, une fois, sans `resetEncoder`, sans reconfigure) ; `.request_keyframe` dans les **6** infos |

Design inchangé par rapport au DRAFT raffiné : pas de nouveau bit de
cap (le support se détecte par le callback NULL), drapeau dans chaque
plugin (libobs ne connaît pas leurs internals), consommation unique,
nom d'API au style OBS (pas de préfixe Pulsar) pour une convergence
amont future. ROI non touchée (séparation IDR/ROI, [C5] du DRAFT).

### 2.2 Patch stub : `stub-take-hook.patch`

Format `git format-patch`. **18 insertions, 1 fichier, 1 hunk.**

Dans `PulsarFrontendAPI::OnDualLaneCutCommitted`, après le bloc
`vendor->takeCommitted` (:6022-6031), avant le log `TakeCommitted` :

```cpp
if (self->videoEncoder) {
    if (!obs_encoder_request_keyframe(self->videoEncoder))
        blog(LOG_INFO, "[pulsar-scene-switch] Take %s frame %llu: "
               "IDR request refused (encoder without keyframe support) - "
               "GOP long + scenecut applies",
               sceneSwitchTakeId.c_str(), (unsigned long long)frameId);
}
```

Règles : hook inconditionnel (Take **et** rollback — un rollback commis
est aussi une coupe sur le programme, une IDR y est utile) ; refus
loggé, jamais une erreur ; le Take ne bloque jamais sur l'encodeur ;
l'IDR atterrit sur la prochaine frame encodée (0 à 1 frame après la
coupe, même mécanique que le déféré `reconfigure_requested`).

### 2.3 Choix de forme — le hook stub n'est PAS appliqué au fichier de la branche

Délibéré : le stub de la branche appellerait `obs_encoder_request_keyframe`,
qui n'existe pas dans la libobs pinnée tant que le fork n'est pas
reconstruit — appliquer le hook rendrait la branche **incompilable**.
Le hook est livré comme patch vérifié (`stub-take-hook.patch` +
`apply-patch62.py`), à appliquer avec le patch fork au moment du build.
Les fichiers de travail vivent tous sous
`docs/encoder-bench/phase3/patch62/` (consigne de mission) ; la branche
ne contient aucun fichier modifié hors de ce dossier.

## 3. Tests locaux (faits ici, VM Linux, sans GPU)

| Test | Résultat |
|---|---|
| `apply-patch62.py --check-only` (ancres, pin + main) | **14/14** ancres présentes, occurrence unique (6 occurrences comptées pour les infos NVENC) |
| `git apply --check` sur copies pristine au pin | **OK** les deux patches |
| `git apply` sur copies pristine | **OK**, fichiers **octet-identiques** à l'application par script |
| `git am` (voie `build-win.ps1`) sur repos scratch | **OK** les deux patches, fichiers octet-identiques |
| `check_patch62.py --expect patched` | **30/30** (callback append-only, dispatch, x264/NVENC, 6/6 infos, pas de nouveau cap, QSV intacte, ROI intacte, ABI, hook stub, harnais identique) |
| `check_patch62.py --expect pristine` (contrôle négatif) | **32/32** (chaque check de présence échoue sur pristine, chaque invariant passe ; `git apply --check` OK sur pristine) |
| `patch62-harness.c` (gcc C11, pthreads) | **11/11** : dispatch NULL callback → false, dispatch NULL encoder → false, forward + flag, x264 consume-once, flush ne consomme pas, sans requête pas d'IDR, double requête = 1 IDR, NVENC consume-once, OU préserve les autres flags, sans requête pas de flag, 200 000 set/consume concurrents (IDR ≥ 1, ≤ sets, drapeau drainé, 0 crash) |

**Ce que ces tests ne prouvent pas** (honnête) : la compilation MSVC
du fork, la résolution de `NV_ENC_PIC_FLAG_FORCEIDR` dans les en-têtes
du SDK NVENC vendu par le fork (le nom n'apparaît nulle part dans le
repo — il vient de `nvEncodeAPI.h`, à confirmer au build), le
comportement réel de x264/NVENC face au flag, l'alignement IDR/Take
en live, la latence Take. Le harnais teste la logique des fragments
repris octet-pour-octet, pas les encodeurs.

## 4. Ce qui compile / ne compile pas et pourquoi

- **Compile ici :** `patch62-harness.c` (gcc 12, C11, `-Wall -Wextra`,
  0 warning) ; les scripts Python (syntaxe + exécution) ; `git apply` /
  `git am` (preuve syntaxique des patches, pas de compilation C).
- **Ne compile pas ici :** le fork OBS et le stub. Raison : la VM n'a
  ni MSVC, ni les dépendances OBS (Qt, CEF, x264, SDK NVENC, D3D11),
  ni GPU. Même un `gcc -fsyntax-only` des fichiers patchés exigerait
  les en-têtes OBS/x264/NVENC complets — non disponibles et hors de
  portée d'un stub minimal sans trahir la sémantique (les en-têtes
  conditionnent le code par `#ifdef _WIN32` / `NVENC_13_0_OR_LATER`).
  La compilation est donc explicitement reportée au PC Windows.
- **Risque de compilation identifié (à lever au build) :**
  `NV_ENC_PIC_FLAG_FORCEIDR` doit résoudre dans le SDK NVENC du fork.
  C'est le flag par-frame documenté par NVIDIA depuis le SDK 8.x ; le
  fork supporte AV1 (SDK récent), donc la résolution est attendue, mais
  elle n'est **pas vérifiée** ici. Si le SDK vendu ne l'expose pas, le
  build échoue sur `nvenc.c` et il faudra vérifier la version du SDK
  (pas de contournement dans le patch — le flag est le cœur de la voie
  NVENC).

## 5. Ce qui attend Windows (PC Desktop-6DJBJGG, RTX 3070)

Dans l'ordre, après décision go (voir §7) :

1. Copier `0065-feat-libobs-encoder-request-keyframe.patch` dans
   `patches/` (le nom 0065 est libre, après 0064), appliquer
   `stub-take-hook.patch` au stub, coller l'entrée
   `LIBOBS-CHANGES-0065-entry.md` (inventaire + compteurs 61→62).
2. `build-win.ps1` (éventuellement `-RefreshPatches`) : build complet
   du fork + stub. Vérifier : 0 erreur, `NV_ENC_PIC_FLAG_FORCEIDR`
   résout, `git am` rejoue les 62 patches sans conflit.
3. Test live (protocole chantier 3, §6, voie 1) : 100 Takes (sonde
   #253), `ffprobe` keyframes vs `frameId` du Take (tolérance ±1,
   idéal ±0), x264 + NVENC H.264 + NVENC HEVC, QSV → `false` + log
   sans crash, débit/PSNR vs variante B, latence Take p95 ≤ 78 ms
   (réf. 73-78 ms), 1080p60 sans régression.
4. Test ABI : un module stock (struct courte) face à la libobs
   patchée doit s'enregistrer normalement (`request_keyframe` NULL).
5. Rebase à blanc sur le pin : le patch s'applique sans conflit
   (c'est le critère « ~30 min sans conflit » du rapport chantier 3).

## 6. Coût / risque pour le live du 15 janvier 2027

- **Risque runtime : faible.** Le patch ne touche pas le chemin
  nominal : sans appel, le drapeau reste `false` et l'encode est
  octet-identique (le `if` de consommation est la seule instruction
  ajoutée sur le chemin chaud, hors branche). Le Take ne peut pas
  échouer à cause du patch (refus = log). L'IDR forcée a le même
  creux post-Take que la variante B du banc (IDR affamée), mitigé par
  la réserve VBV 4000k (variante H, +1 dB texte / +2-3 dB après-Take)
  si on l'active — le patch seul ne change pas le bilan débit/qualité
  du banc.
- **Risque de maintenance : moyen (inchangé vs chantier 3).** 62e
  patch du stack ; hunks dans `obs.h` / `obs-encoder.h` (fort churn
  amont) et `obs-x264.c` / `nvenc.c` (réécritures fréquentes). Coût
  estimé ~30 min par rebase sans conflit, 2-4 h avec conflit.
  Atténuation : callback en fin de struct, pas de cap, nom OBS-style.
- **Risque de calendrier : le patch ne doit pas retarder le live.**
  La voie par défaut (GOP 10 s + scenecut, chantier 1) tourne déjà et
  tient le 15 janvier sans ce patch. Si le build Windows ou les mesures
  échouent, on abandonne le patch pour le live et on retombe sur la
  voie 0 — le patch est un raffinement (IDR exactement sur le Take),
  pas un prérequis.
- **Risque spécifique levé ici, pas ailleurs :** la numérotation
  (0065, pas 0062) et le membre stub déjà existant évitent deux
  erreurs d'application (collision de fichier, membre dupliqué).
  Reste le risque SDK (`NV_ENC_PIC_FLAG_FORCEIDR`, §4) et le risque
  de concurrence sur `self->videoEncoder` lu depuis le thread de
  transition — le pattern existe déjà dans le stub (:7749, replay
  buffer), et le teardown nulle le membre avant release, mais la
  séquence exacte teardown vs callbacks en vol doit être confirmée
  sur le PC (même remarque que pour le hook ROI phase 2).

## 7. Décisions attendues de Mathias

1. **Patch 62 (fichier 0065) : go / no-go ?** Accepte-t-il le 62e
   patch + le build Windows complet + la maintenance au rebase ?
   (La voie 3 reconfigure-NVENC, chantier 2/6, est la tactique
   alternative — zéro patch libobs.)
2. **Hook stub :** appliquer en même temps que le patch fork (le
   hook seul ne compile pas sans la libobs patchée).
3. **Si go :** qui fait le build Windows (Mathias sur son PC ce soir,
   ou attente d'une session dédiée) — le test Vision passe d'abord
   (branche `e35be22`).

## 8. Fichiers poussés (branche `Anaïs-Recherche-pulsar-idr-patch62`, base main `66bff3f3` ; tête finale dans le rapport du coordinateur)

Sous `docs/encoder-bench/phase3/patch62/` :

| Fichier | Contenu | sha256 (abrégé) |
|---|---|---|
| `0065-feat-libobs-encoder-request-keyframe.patch` | Patch fork, `git format-patch`, 86 insertions / 6 fichiers | `03a63a31…` |
| `stub-take-hook.patch` | Patch stub, `git format-patch`, 18 insertions / 1 fichier | `3644ec22…` |
| `apply-patch62.py` | Application par ancres exactes (+ `--check-only`) | `c95820ac…` |
| `check_patch62.py` | Vérificateur statique 30/30 patché, 32/32 pristine | `cca255fd…` |
| `patch62-harness.c` | Harnais C11, 11/11 | `efa8ae77…` |
| `LIBOBS-CHANGES-0065-entry.md` | Entrée d'inventaire + compteurs 61→62, prêts à coller | — |
| `fetch_at_ref.py` | Fetcher GitHub avec `ref` (lectures au pin) | — |
| `PATCH62-AVANCEMENT-2026-12-09.md` | Ce rapport | — |

Non poussés : `work/` (staging local : repos git pristine/patché,
test-apply, test-am, pristine-*), encodes et logs du banc, fichiers
des phases 1-2 (autre branche).

## 9. Corrections aux rapports précédents

1. **Chantier 3 (phase 2) §1 :** « patch 62 = 62e fichier (`0062-*`) »
   — **faux** : 0062 est pris (NVIDIA audio settings worker). Le
   fichier est `0065-feat-libobs-encoder-request-keyframe.patch`.
2. **Chantier 3, DRAFT raffiné :** « champ dans `nvenc.h` » — **faux** :
   `nvenc.h` n'existe pas au pin, la struct est dans `nvenc-internal.h`.
3. **Chantier 3, DRAFT raffiné, hunks 6a-6c :** « ajouter `videoEncoder_`
   à `PulsarFrontendAPI` » — **inutile** : le membre `videoEncoder`
   existe déjà (:3856). Le hook n'ajoute aucun membre.
4. **Chantier 3 / phase 1 :** numéros de ligne `obs-encoder.h` :359,
   `obs.h` :2424-2433, `nvenc.c` encode :1279, EOS :1031 — **tous
   décalés** (branche par défaut vs pin) ; valeurs au pin dans le
   tableau [C9].
5. **Chantier 3 :** « vérifier que `obs_register_encoder_s` ne lit pas
   au-delà de la taille déclarée » — **vérifié et levé** : copie
   bornée par `size_var`, rejet si plus grand (`obs-module.c:894-913`).
6. **Chantier 3 :** « `os_atomic_*` (idiome `obs-encoder.c:22`) » —
   précisé : l'idiome exige `#include <util/threading.h>` dans les
   deux plugins, sinon le code ne compile pas ([C10]).
