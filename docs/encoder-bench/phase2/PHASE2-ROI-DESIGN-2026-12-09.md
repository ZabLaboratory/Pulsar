# Pulsar objectif 2, chantier ROI (2/4) — rapport de chantier 2026-12-09

**Branche :** `Anaïs-Recherche-pulsar-encoder-gop-av1` (ZabLaboratory/Pulsar),
tête `3380083e`, main `66bff3f3` inchangée. **Rien poussé, rien mergé,
zéro run CI.** Code préparé localement, patch vérifié par application à
blanc ; la poussée groupée revient au coordinateur (§10).
**Statut :** implémentation ROI préparée, tests locaux non-GPU passés (§7).
Compilation Windows (MSVC + OBS) et validation live restent à faire (§8).

## 0. Résumé — ce qui est livré

| Élément | Fait |
|---|---|
| Vendor request `pulsar:SetSceneHints` (fail-open) | Implémentée dans `pulsar-multi-stream` (là où vit le vendor `pulsar`) |
| Pont vers le stub | Proc global libobs `pulsar_scene_hints_set` (JSON, réponse synchrone) |
| Application ROI dans le stub | `PulsarRuntimeTelemetry` : `obs_encoder_add_roi()` / `clear_roi()` |
| `clear_roi()` à chaque Take | Hook dans `OnDualLaneCutCommitted`, après `commit()` |
| Carte par défaut texte −0,1 / fond +0,1 (qoffset) | `defaultMap()`, opt-in env `PULSAR_SCENE_HINTS_DEFAULT_MAP=1` (défaut off) |
| Télémétrie des décisions | Compteurs + proc snapshot + lignes de log + réponse vendor |
| Vérificateur statique | `check_roi_phase2.py` : **11/11** sur le code patché, **2/11** sur le pristine |
| Harnais logique pure | `scene-hints-harness.cpp` (g++ local) : **tous les checks passés** |
| Patch | `pulsar-scene-hints.patch` (779 lignes) : application à blanc vérifiée, fichiers octet-identiques |

## 1. Points d'ancrage vérifiés (grep via gh.py, 2026-12-09)

Base lue : stub sha `a80a4c5b` (7 938 lignes), multi-stream sha `e46c94d0`
(3 316 lignes), fork obs-studio (branche par défaut, cf. caveat phase 1).

| Ancre | Fichier:ligne (tête de branche) | Constat |
|---|---|---|
| Vendor `pulsar` | `plugins/pulsar-multi-stream/src/plugin-main.cpp:3240` | `obs_websocket_register_vendor("pulsar")` dans `obs_module_post_load` ; requests `:3272-3274` (`GetVideoSettings`, `SetVideoSettings`, `GetCapabilities`) |
| `on_set_video_settings` (pattern à imiter) | `plugin-main.cpp:2410` | Erreur = `obs_data_set_string(res, "error", …)` + return ; bitrate `[200,50000]` |
| `get_current_encoders` | `plugin-main.cpp:1288` | `obs_output_get_video_encoder(srcOutput)` — encode-once / fan-out |
| `active_encoder_family` | `plugin-main.cpp:1721` | Nom de famille pour la réponse vendor |
| Proc bridge (modèle) | `plugin-main.cpp:369` (`emit_output_failed_proc`) ; stub `:3396` (appel) | Le pont proc global existe dans les deux sens (ADR-005 §3.4/§3.5) |
| `PulsarRuntimeTelemetry::install()` | `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp:669-684` | Enregistre déjà 3 procs (`pulsar_runtime_telemetry_*`) ; appelé `:7889` dans l'init, AVANT `obs_load_all_modules` → le proc existe avant tout appel vendor |
| `takeCommitted` | stub `:4014` (3 args) / `:4043` (4 args, `freezeAfterCommit`) | Méthode de `PulsarSceneSwitchVendor` (classe `:3945`), verrou `mutex_` tenu pendant toute la fonction |
| Callback dual-lane Take | stub `:6025-6027` dans `PulsarFrontendAPI::OnDualLaneCutCommitted` (`:5914`) | Appelle `vendor->takeCommitted(...)` puis log `TakeCommitted` ; c'est ici que le hook ROI se place (pas dans `takeCommitted` elle-même, qui tient le verrou vendor) |
| `videoEncoder_` | stub `:2770` | **Membre de `PulsarRuntimeTelemetry`, pas de `PulsarFrontendAPI`** (voir §1.1) ; assigné `:812` dans `initialize()` |
| Création encodeur | stub `:6357` (`obs_video_encoder_create`), repli x264 `:6372` | `setup()` local `videoEncoder` (`:3856`), passé à `initialize()` `:6832` |
| Env encodeur | stub `:6268-6330` | `PULSAR_VIDEO_ENCODER / RATE_CONTROL / PROFILE / KEYINT_SEC (0..20)` |
| API ROI libobs | `libobs/obs.h:2424-2433` ; `get_width :2439`, `get_height :2442` | `add_roi / has_roi / clear_roi / enum_roi / get_roi_increment` |
| Cap + struct | `libobs/obs-encoder.h:39` (`(1 << 4)`), `:171-185` | `priority ∈ [-1,1]`, **> 0 = meilleure qualité** (doc struct `:179-184`) |
| Refus `add_roi` | `libobs/obs-encoder.c:1988-2006` | Refuse si cap absent, région < 16 px (`:1995`), `\|priorité\| > 1` (`:1998`) ; `clear_roi` no-op si vide (`:2009`) |
| `obs_data_*` array | `libobs/obs-data.h:125/146/147` | `get_array` (emprunté, ne pas libérer), `array_count`, `array_item` (**addref, à libérer** — vérifié dans `obs-data.c:1333-1345`) |
| `obs_data_get_double` | `libobs/obs-data.h:122` | Existe (pour `priority` / `complexity`) |
| Zéro `roi` dans le stub | grep `-i roi` : 0 occurrence | Confirmé (phase 1) — la ROI n'est jamais utilisée aujourd'hui |

### 1.1 Trois corrections aux documents précédents (importantes)

1. **Le DRAFT phase 1 ne compile pas tel quel.** Il appelle `videoEncoder_`
   dans `OnDualLaneCutCommitted` (`:6022`) — or il n'y a **aucun**
   `videoEncoder_` dans la portée de cette fonction : le membre `:2770`
   appartient à `PulsarRuntimeTelemetry`. Le patch phase 2 corrige cela :
   la machine à états ROI vit dans `PulsarRuntimeTelemetry` (qui détient
   déjà le pointeur non-possédant) et le Take l'appelle via le global
   `g_runtimeTelemetry` (`:2836`), déjà utilisé à cet endroit
   (`g_runtimeTelemetry.commit(...)`).
2. **Le vendor `pulsar:SetSceneHints` ne peut pas vivre dans le stub.**
   Le stub ne possède aucun vendor `pulsar` (son propre commentaire
   `:3371-3378` le dit : il atteint le vendor `pulsar` de multi-stream
   par proc). La request est donc enregistrée dans `plugin-main.cpp`
   (`:3426` patché) ; seul le pont proc + l'application ROI sont côté stub.
   La consigne « appel `obs_encoder_add_roi()` dans pulsar-frontend-stub »
   est respectée : l'appel est dans la télémétrie du stub.
3. **`videoEncoder_` est null sans traçage.** `initialize()` retourne tôt
   si `PULSAR_TRACE_*` est absent/invalide, **avant** l'assignation `:812`.
   Sans correctif, la ROI serait silencieusement inopérante sur toute
   machine sans traçage configuré. Le patch retient l'encodeur dans le
   chemin early-return (`:805` patché) ; le sampler reste gardé par
   `enabled_` / `resourceMode_`.

## 2. Architecture

```text
Solar / Prism ──CallVendorRequest("pulsar","SetSceneHints")──► obs-websocket
        │
        ▼  plugins/pulsar-multi-stream/src/plugin-main.cpp
   on_set_scene_hints() : VALIDATION (fail-open, §3)
        │  rejet entier si malformé ; sinon JSON canonique
        ▼  proc_handler_call("pulsar_scene_hints_set", hints_json)
   ─────────────────────────────────────────────────────────────
        │  plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp
        ▼  PulsarRuntimeTelemetry::SceneHintsSet (proc, install() :693)
   setSceneHintsFromJsonLocked() : RE-VALIDATION + stockage + apply
        │
        ├─► applyStoredHintLocked() : clear_roi + add_roi (si frais)
        │
        └─► au Take : OnDualLaneCutCommitted (:6312)
              └─► refreshEncoderRoiOnTake(frameId) : clear_roi inconditionnel
                    + re-pose du hint frais (frame_id <= frame Take)
                    + carte par défaut si opt-in et pas de hint frais
```

Pourquoi un proc avec JSON plutôt qu'un appel direct : le stub est une
lib statique liée dans `pulsar-headless.exe`, multi-stream est un plugin
séparé — ils ne partagent pas de globaux. Le proc global libobs est le
mécanisme déjà établi entre ces deux binaires (ADR-005 §3.4/§3.5, dans les
deux sens). Le JSON tient en un seul scalaire `calldata_string` (calldata
n'a pas de type tableau dans ce fork) et le stub parse déjà du JSON
partout (nlohmann). La réponse est synchrone : le handler proc renseigne
`accepted / applied_regions / reason` en `out`, lus par `on_set_scene_hints`
et remis dans la réponse vendor.

Verrouillage : `stateMutex_` (télémétrie) protège hint + compteurs. Le
hook Take est appelé depuis `OnDualLaneCutCommitted` sans autre verrou
tenu ; `takeCommitted` (verrou vendor `mutex_`) n'est pas touchée —
aucun risque d'inversion de verrou. `obs_encoder_add_roi/clear_roi`
sont protégés côté libobs par `roi_mutex` (`obs-encoder.c`) ; l'appel
depuis le thread websocket (réception du hint) suit le précédent de
`obs_encoder_update` dans `SetVideoSettings`.

## 3. Contrat `pulsar:SetSceneHints` et règles de validation

Requête (obs-websocket v5, `CallVendorRequest("pulsar", "SetSceneHints")`) :

```json
{
  "frame_id": 123456,
  "regions": [
    {"top": 470, "bottom": 650, "left": 60, "right": 1220, "class": "text", "priority": 0.1},
    {"top": 0, "bottom": 720, "left": 0, "right": 1280, "class": "background", "priority": -0.1}
  ],
  "cut": false,
  "complexity": 0.12
}
```

| Règle | Où | Effet si violée |
|---|---|---|
| `frame_id` int ≥ 0, requis | vendor + stub | Rejet entier |
| `frame_id` monotone (≥ dernier accepté) | **stub seul** (source unique de vérité) | Rejet `frame_id regressed` ; après redémarrage (`lastAccepted==0`) tout premier hint accepté |
| `regions` : 1..16 entrées, requises | vendor + stub | Rejet entier |
| Coordonnées int, `0 ≤ top < bottom`, `0 ≤ left < right`, côtés ≥ 16 px, ≤ 16384 | vendor + stub | Rejet entier |
| Géométrie cadre (`right ≤ width`, `bottom ≤ height`) | **stub seul** (taille réelle encodeur via `get_width/height`) ; la région hors cadre est ignorée, les autres s'appliquent | Région ignorée (pas de rejet global, l'acceptation a déjà eu lieu) |
| `class` ∈ `{text, background, ""}` | vendor + stub | Rejet entier |
| `\|priority\| ≤ 0,3` (contrat) | vendor : rejet entier si dépassé ; stub : clamp à ±0,3 si dans `(0,3 ; 0,5]`, rejet si `> 0,5` | Voir colonne ; le clamp est compté (`clamped`, raison `ok, priorities clamped to +-0.3`) |
| `complexity` ∈ [0,1] si présente | vendor + stub | Rejet entier |
| `cut` bool si présent | vendor + stub | Rejet entier si mauvais type ; sinon **informatif seulement** : ne déclenche aucune action encodeur, le Take réel reste la seule source de vérité des coupes |
| Hint périmé (âge > 500 ms à l'application / au Take) | stub (`isFresh`, horloge monotone `nowNs()`) | Ignoré, carte effacée, compteur `expired` ; âge négatif jamais frais |
| Hint futur au Take (`hint.frame_id > frame Take`) | stub | Ignoré pour ce Take (carte effacée), l'émetteur renverra après le Take |
| Proc absent (`pulsar_scene_hints_set` non enregistré) | vendor | `accepted:false`, `reason=scene-hints proc unavailable…`, encodeur inchangé |
| Tout hint absent / rejeté | — | **Encodeur strictement inchangé** (fail-open, aucune exception) |

Réponse : `{accepted, applied_regions, reason, encoder_family}`.
`complexity` est stockée, pas encore utilisée par l'encodeur (M4/M5, §9).

## 4. Le piège du signe et la carte par défaut

La consigne « texte −0,1 / fond +0,1 » s'énonce en **qoffset** (ffmpeg
`addroi`). La priorité libobs est l'opposée : `qp_offset = −51 × priority`
(x264), donc **texte +0,1 / fond −0,1** en priorité libobs. Le DRAFT phase 1
utilisait déjà le bon signe (texte +0,3 / fond −0,3) ; le patch phase 2
l'explicite dans le header, le handler et ce rapport. Une inversion ici
flouterait le texte et nettoierait le fond — exactement l'inverse du but.

Carte par défaut (`defaultMap`, header) : bande texte du banc phase 1,
`x 60..1220, y 470..650` en 1280×720 (crop `1160:180:60:470`), mise à
l'échelle par fractions entières ; fond = cadre entier. Appliquée au Take
**seulement si** `PULSAR_SCENE_HINTS_DEFAULT_MAP=1` (défaut off) et aucun
hint frais. Sous 640×360 la carte est vide (la bande n'a plus de sens).
Choix documenté : la bande est celle du corpus compteur ; sur une vraie
scène live elle doit être re-mesurée avant tout opt-in par défaut (§9).

Ordre d'application : fond d'abord, texte ensuite (tri par aire
décroissante). En cas de chevauchement, la dernière ROI ajoutée gagne
dans la carte QP x264 (`roi_cb` écrase `quant_offsets`).

## 5. Télémétrie runtime des décisions

- **Réponse vendor synchrone** : `accepted / applied_regions / reason`
  (+ `encoder_family` en lecture seule).
- **Proc snapshot** `pulsar_scene_hints_snapshot_frame` (out :
  `valid, applied_regions, rejected, expired, last_frame_id,
  last_decision`) — même pattern que `pulsar_runtime_telemetry_snapshot_frame`.
- **Compteurs** (télémétrie, protégés par `stateMutex_`) :
  `lastAppliedRegions`, `rejectedTotal`, `expiredTotal`,
  `lastAcceptedFrameId`, `lastDecision` (`none | roi applied |
  roi partially applied… | hint expired (TTL 500 ms) |
  hint frame_id after Take frame… | no hint stored |
  encoder size unknown | roi rejected: <raison>`).
- **Logs** : `[pulsar-scene-hints] applied=N/M frame_id=… encoder=…`
  (INFO, à chaque application), expiration en WARNING, rejets en
  `lastDecision` (pas de log par rejet, pour ne pas spammer le live —
  point à revoir si besoin, §9).
- Pas d'événement vendor `pulsar:SceneHintsApplied` : le stub ne possède
  pas le vendor `pulsar` ; un tel événement demanderait un second pont
  proc (stub → multi-stream). Suivi possible via le proc snapshot.

## 6. Fichiers

### 6.1 Dans la branche (chemins exacts, à pousser par le coordinateur)

| Fichier branche | Contenu | Taille |
|---|---|---|
| `plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h` | **Nouveau.** Logique pure (validation, clamp, tri, TTL, carte par défaut). Aucune dépendance libobs. | 218 lignes |
| `plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp` | Patché (+306 lignes) : include, 2 procs, méthodes publiques `refreshEncoderRoiOnTake` / `sceneHintsSnapshot`, état + méthodes privées, rétention encodeur sans traçage, hook Take `:6312`. | 8 244 lignes (base 7 938) |
| `plugins/pulsar-multi-stream/src/plugin-main.cpp` | Patché (+153 lignes) : `on_set_scene_hints`, enregistrement request, compteur 19 → 20, commentaire API. | 3 469 lignes (base 3 316) |
| `docs/encoder-bench/phase2/pulsar-scene-hints.patch` | Diff unifié des 3 fichiers ci-dessus (base tête `3380083e`). | 779 lignes |
| `docs/encoder-bench/phase2/PHASE2-ROI-DESIGN-2026-12-09.md` | Ce rapport. | — |
| `docs/encoder-bench/phase2/check_roi_phase2.py` | Vérificateur statique 11 checks (§7). | 182 lignes |
| `docs/encoder-bench/phase2/scene-hints-harness.cpp` | Harnais g++ de la logique pure (§7). | 146 lignes |
| `docs/encoder-bench/phase2/apply-scene-hints.py` | Applique le patch par remplacements exacts vérifiés (usage §10). | 606 lignes |
| `docs/encoder-bench/phase2/PC-WINDOWS-CHECKLIST-ROI.md` | Check-list de validation Windows (§8). | — |

### 6.2 Copies locales (staging, ne pas pousser)

- `~/workspace/pulsar-encoder/phase2/work/pristine/` : fichiers lus via
  gh.py (stub sha1 `7dcf858f…`, ms sha1 `5a0ed606…`).
- `~/workspace/pulsar-encoder/phase2/work/patched/` : fichiers patchés,
  prêts à pousser — sha256 :
  - stub `a4bdc74ab2a93b57a4d641dedc35e3547b31fcbd08f4228de21856f3d3d671e4`
  - multi-stream `1fcd5384de670a7527241cf21ad5e0bfda0f9dd8f14326969c2466e14c38b024`
  - header `662b09e69ee9257e2d762d854eb07d967311cd84d9eda985fedfe44cd657b331`
- `~/workspace/pulsar-encoder/phase2/work/test-apply/` : application du
  patch sur copies vierges (vérification §7).

## 7. Tests faits (locaux, non-GPU)

| Test | Résultat |
|---|---|
| `patch -p1 --dry-run` puis application réelle sur copies vierges | **OK** — les 3 fichiers appliqués sont octet-identiques aux fichiers patchés de staging |
| Équilibrage accolades / parenthèses / crochets (fichiers entiers, chaînes et commentaires retirés) | **OK** — delta patché−pristine équilibré sur les deux `.cpp` et le header |
| Header seul en TU g++ `-std=c++17 -Wall -Wextra -Werror` | **OK** (zéro warning) |
| `scene-hints-harness.cpp` (g++ 13.3, `-Werror`) | **ALL CHECKS PASSED** — nominal, clamp 0,4 → 0,3, rejet 0,6, 0/17/16 régions, côtés 10 px / inversé / négatif / 16 px exact, classe inconnue, complexity 1,5, frame_id régressé / égal / premier, TTL 0 / 500 ms / 500 ms+1 ns / âge négatif, carte par défaut 1280×720 / 640×360 / 320×240 |
| `check_roi_phase2.py --pulsar-dir work/test-apply` | **11/11 PASS** (lignes exactes §1) |
| Contrôle négatif : même checker sur pristine | **2/11** (seuls les checks d'absence P2-8/P2-10 passent) — le checker discrimine bien |
| Relecture du patch complet (779 lignes) | Faite — les 11 ancres correspondent aux lignes lues via gh.py |

## 8. Ce qui exige Windows (ou une décision) — à faire

Détail opérationnel : `PC-WINDOWS-CHECKLIST-ROI.md` (même dossier).

1. **Compilation Windows (MSVC + OBS + Qt)** du stub patché et de
   multi-stream — impossible ici (pas de toolchain Windows dans la VM).
   Le patch ne touche à aucune signature existante ; les seuls risques
   sont une API mal orthographiée (toutes vérifiées dans le fork, §1)
   et l'include `"pulsar-scene-hints.h"` (même dossier `include/` que
   `pulsar-runtime-telemetry.h` — vérifier que le CMake du plugin
   l'inclut bien ; si la liste des headers est explicite, l'ajouter).
2. **Round-trip vendor** : `CallVendorRequest("pulsar","SetSceneHints")`
   nominal + tous les rejets (§3), réponse `accepted` et `applied_regions`.
3. **Preuve ROI sur vraie scène** : PSNR bande texte + bitrate + vitesse,
   A/B hint vs sans hint, x264 et NVENC H.264 (RTX 3070), 2 Takes minimum ;
   vérifier `clear_roi` au Take (pas de carte de l'ancienne scène qui
   survit) et l'absence de régression latence Take p95 (réf. 73–78 ms).
4. **QSV** : `add_roi` refuse (cap absent, phase 1) → vérifier que le
   refus est loggé (`roi partially applied`) et ne bloque rien.
5. **TTL / monotonie en conditions réelles** : hint périmé (pause
   émetteur > 500 ms), frame_id régressé, hint futur.
6. **Carte par défaut opt-in** : mesurer avant d'envisager un défaut on.
7. **VMAF** si ffmpeg full disponible, sinon PSNR/SSIM seulement
   (comme phase 1).

## 9. Décisions pour Mathias (ouvertes)

1. **Émetteur des hints — Solar ou Prism ?** Le contrat est le même
   (§3) ; seul l'émetteur change. Sans décision, personne n'appelle
   `SetSceneHints` : la ROI reste dormante (comportement inchangé).
2. **Carte par défaut opt-in (défaut off).** Faut-il l'activer par
   défaut sur le live du 15 janvier, ou la garder off tant que la bande
   n'est pas re-mesurée sur une vraie scène ?
3. **`cut` informatif seulement.** Le Take réel pilote déjà le
   `clear_roi`. Faut-il que `cut:true` déclenche quelque chose de plus
   (préparation IDR future, chantier IDR) ou rester informatif ?
4. **QSV.** Le cap ROI est absent (`obs-qsv11.c:1299`) : faut-il
   l'ajouter au fork (patch libobs, dette de rebase) ou renoncer à la
   ROI sur QSV (dégradation gracieuse actuelle) ?
5. **Logs de rejet.** Actuellement les rejets ne sont pas loggés un par
   un (compteur + `lastDecision` seulement) pour ne pas spammer le live.
   Faut-il un log WARNING par rejet (debug) ou garder le compteur ?
6. **Événement `pulsar:SceneHintsApplied`.** Non implémenté (second pont
   proc nécessaire). Utile pour Prism/Solar ou le snapshot suffit-il ?

## 10. Poussée (coordinateur — ne pas exécuter ici)

Base : branche `Anaïs-Recherche-pulsar-encoder-gop-av1`, tête `3380083e`.
Ordre : appliquer le patch sur un checkout frais de la branche, vérifier
avec `check_roi_phase2.py`, puis pousser fichier par fichier avec
`gh.py put` (comme phase 1 : un fichier = un commit, messages groupés
par unité logique). Blobs de base : stub `a80a4c5b`, multi-stream
`e46c94d0` (vérifier par `gh.py get` avant chaque `put` ; 422 = SHA
périmé, relire et recommencer une fois).

```bash
# 1. Checkout frais de la branche (ou appliquer le patch sur les fichiers
#    lus via gh.py, comme en staging).
python3 docs/encoder-bench/phase2/apply-scene-hints.py \
  --stub plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp \
  --ms plugins/pulsar-multi-stream/src/plugin-main.cpp
#    (le header est déjà le fichier neuf : le copier tel quel.)
# 2. Vérifier :
python3 docs/encoder-bench/phase2/check_roi_phase2.py --pulsar-dir .
#    attendu : 11/11.
# 3. Pousser (un put par fichier, --branch Anaïs-Recherche-pulsar-encoder-gop-av1) :
#    plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h        (nouveau, sans --sha)
#    plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp        (--sha a80a4c5b…)
#    plugins/pulsar-multi-stream/src/plugin-main.cpp                  (--sha e46c94d0…)
#    docs/encoder-bench/phase2/pulsar-scene-hints.patch
#    docs/encoder-bench/phase2/PHASE2-ROI-DESIGN-2026-12-09.md
#    docs/encoder-bench/phase2/check_roi_phase2.py
#    docs/encoder-bench/phase2/scene-hints-harness.cpp
#    docs/encoder-bench/phase2/apply-scene-hints.py
#    docs/encoder-bench/phase2/PC-WINDOWS-CHECKLIST-ROI.md
# 4. Relire chaque fichier poussé sur la branche (octet-identique aux
#    copies de staging, sha256 §6.2) ; main inchangée ; zéro run CI.
```

**Ne pas pousser** `work/` (staging local : pristine/patched/test-apply).

## 11. Hors scope (non touché)

- **Chantier GOP (1/4)** et **IDR forcée** : aucune API dans le fork
  (`obs_encoder_request_keyframe` absent — confirmé §1, check P2-10) ;
  le DRAFT phase 1 reste non appliqué pour l'IDR ; décision Mathias en
  attente (patch libobs n° 62 / recréation encodeur / GOP long + scenecut).
- **Check-list PC (4/4)** : ce chantier ne touche pas à la check-list
  phase 1 (`PC-WINDOWS-CHECKLIST.md`) ; la check-list ROI ci-jointe est
  un document séparé, à exécuter sur le même PC.
- **NVENC AV1** : hors scope (RTX 3070 Ampere, H.264/HEVC seulement).
- **Aucun autre fichier** : ni main, ni merge/release, ni CI.
