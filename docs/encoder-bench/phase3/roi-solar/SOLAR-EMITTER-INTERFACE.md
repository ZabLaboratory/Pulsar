# Interface exacte — émetteur Solar de hints de scène (`pulsar:SetSceneHints`)

**Pulsar objectif 2, chantier 3/6 — phase 3, 2026-12-09.**
**Décision Mathias 2026-12-09 07:34 CET :** toutes les solutions en parallèle,
une branche par solution — l'émetteur Solar est ce chantier-ci, l'émetteur
Prism est un chantier séparé (ne pas les mélanger).
**Statut :** interface + module émetteur écrits, non câblés dans le runtime
Solar, non compilés dans Solar, non testés sur Windows. Le câblage est
documenté ci-dessous avec ses ancres exactes ; il n'est PAS appliqué ici
(modifier `native-lsdp-runtime.ts` / `types/index.ts` est un travail
d'intégration Solar, à faire dans le repo Solar avec sa toolchain).

## 0. Rappel du contrat (côté Pulsar, déjà implémenté en branche)

Voir `docs/encoder-bench/phase2/PHASE2-ROI-DESIGN-2026-12-09.md` (§3) et le
rapport recherche §3.2. `pulsar:SetSceneHints` (obs-websocket v5,
`CallVendorRequest("pulsar", "SetSceneHints")`, fail-open) :

```json
{
  "frame_id": 123456,
  "regions": [
    {"top": 256, "bottom": 376, "left": 248, "right": 808, "class": "text", "priority": 0.1},
    {"top": 0, "bottom": 720, "left": 0, "right": 1280, "class": "background", "priority": -0.1}
  ],
  "cut": false,
  "complexity": 0.12
}
```

Règles Pulsar (inchangées par ce chantier) : max 16 régions, côtés ≥ 16 px,
`|priorité| ≤ 0,3` (contrat ; clamp à ±0,3 dans (0,3 ; 0,5], rejet au-delà de
0,5), `frame_id` monotone (≥ dernier accepté, égal accepté), TTL 500 ms,
`class ∈ {text, background, ""}`, `complexity ∈ [0,1]`, `cut` informatif
seulement. Tout dépassement → hint rejeté entier, encodeur inchangé.
Priorité libobs = **opposé** du qoffset ffmpeg : texte +0,1 / fond −0,1
(qoffset texte −0,1 / fond +0,1).

## 1. Ce que Solar sait déjà (ancres vérifiées, repo ZabLaboratory/Solar, main `c71eab93`)

| Fait | Ancre exacte (main `c71eab93`) |
|---|---|
| Séquence LSDP monotone, strictement croissante, rejet sinon | `src/engine/native-lsdp-runtime.ts` — interface `Change` :57-77 (`sequence: number`) ; contrôle :521-522 (`event.sequence <= this.sequence` → resync) |
| Changement accepté, chemin scalaire rapide | même fichier, ~:600-620 : `this.sequence = event.sequence` (:605), `this.patches.add(patch, {detail, check, document})`, puis `solar:lsdp-received` |
| Changement accepté, chemin complet | même fichier, ~:690-710 : `this.sequence = event.sequence` (:696), `rendering` ∈ {`patch`, `document`, `coordinated`, `unchanged`}, puis `solar:lsdp-applied` |
| Projection de composition (rects en texels de scène globaux) | `src/scenes/native-composition-contracts.ts` — `NativeCompositionProjection` : `width`, `height`, `viewport`, `groups[]` (`bounds: NativeCompositionRect`), `surfaces[]` (`ownerId`, `ownerPath: string[]`, `rect: NativeCompositionRect`, `coordinateSpace`) |
| Dernière projection acceptée | `src/engine/native-composition-session.ts` — `NativeCompositionSession.currentProjection` (getter, `NativeCompositionProjection \| null`) ; le runtime la détient dans `this.composition` |
| Document LSML courant (classification des nœuds) | `native-lsdp-runtime.ts` — `this.document: LSMLDocument \| null`, `this.hash`, `this.sequence` |
| Événements déjà émis par le runtime | `solar:lsdp-received` / `solar:lsdp-applied` sur `options.target` (`HTMLElement`), detail `{transactionId, target, sequence, stateHash, render}` |
| Options de montage (point d'extension) | `src/types/index.ts` — `MountOptions` (`target`, `nativeLSDP`, `onError?`, `onStatus?`, …) |
| Dépendance WebSocket déjà présente | `package.json` — `ws: ^8.21.0` (devDependency) ; le host tourne en CEF/navigateur → `WebSocket` global disponible |

## 2. Mappage Solar → hint (décisions de ce chantier)

| Champ du hint | Source Solar | Règle |
|---|---|---|
| `frame_id` | `Change.sequence` | Monotone dans une session. **Correction de ce chantier :** après un resync/reconnexion la séquence peut repartir de zéro alors que Pulsar garde son dernier accepté → l'émetteur garantit la monotonie côté émetteur (`max(séquence, dernierÉmis + 1)`, implémenté dans `SceneHintsEmitter.emitChange`). Le `frame_id` est donc un compteur opaque pour Pulsar, pas la séquence brute. La séquence compte des mutations, pas des frames rendues : acceptable, Pulsar n'exige que monotonie + fraîcheur TTL. |
| `regions` (changées) | Rects des nœuds touchés | Résolus depuis la projection (`surfaces[]`, `ownerPath` ↔ chemin JSON-patch du changement) ou, à défaut, depuis la géométrie LSML du nœud (voir §5, point ouvert). Priorité par défaut **+0,1**, classe telle que classée (`""` si inconnue — la priorité porte l'effet, pas la classe). Clamp au viewport, abandon si < 16 px de côté (sinon Pulsar rejette le hint entier). Max 15 changées + fond. |
| `regions` (fond) | Plein cadre | Toujours ajoutée par l'émetteur (sauf opt-out) : `{0, 0, width, height, background, −0,1}`. C'est la carte combinée mesurée (phase 1 : ROI combinée honorée, texte +0,90 dB vs texte seul). |
| `cut` | `rendering === "document"` (chemin complet) ou `scene_id`/`scene_version` changé | Vrai quand le changement ouvre une nouvelle scène. Informatif côté Pulsar : le Take réel reste la seule source de vérité des coupes. |
| `complexity` | Aire changée / aire viewport | **Estimation**, [0,1] : somme des aires des rects changés / aire viewport. Pas une mesure pixels. Stockée côté Pulsar, inutilisée par l'encodeur (M4/M5, chantier futur). |
| Fréquence | À chaque changement accepté + heartbeat | Un hint par changement suffit (régions stables entre deux Takes). **Heartbeat 250 ms** (même `frame_id`, voir module) : le TTL Pulsar est de 500 ms, sans ré-émission une scène statique perdrait sa ROI au bout de 500 ms. |

## 3. Le module émetteur (branche Solar, fichiers neufs)

Branche Solar dédiée : `Anaïs-Recherche-pulsar-roi-solar` (depuis main
`c71eab93`, jamais main), fichiers **neufs uniquement** :

| Fichier (branche Solar) | Contenu |
|---|---|
| `src/engine/scene-hints-emitter.ts` | `buildSceneHint()` (pur : clamp, tri par aire décroissante, max 16, priorités, complexité) + `SceneHintsEmitter` (client obs-websocket v5 minimal : Hello → Identify avec auth challenge/réponse SHA-256 via WebCrypto, `CallVendorRequest` op 9, heartbeat 250 ms, fail-open total — aucune erreur ne remonte dans le runtime, tout passe par `onError`) + `BrowserWebSocketTransport` + `webCryptoSha256Base64` |
| `tests/unit/scene-hints-emitter.test.ts` | Tests vitest (logique pure + cycle de vie sur transport factice + auth + heartbeat/monotonie + transport navigateur). Couverture visée 100 % (seuil du repo). **Non exécutés ici** (pas de toolchain Solar dans cette VM) — lancer `npm test -- tests/unit/scene-hints-emitter.test.ts` dans le repo Solar. |
| `src/engine/scene-hints-emitter.README.md` | Note d'usage du module + renvoi vers cette interface |

Le module ne dépend d'**aucun** module Solar (aucun import) : il prend des
rects déjà classés et une URL. C'est volontaire — il reste testable et
réutilisable hors du runtime (Prism pourra l'importer tel quel si besoin,
sans dépendance Solar).

Vérifié localement (Node 24, type-stripping, module seul) : chargement +
`buildSceneHint` nominal / bornes / 16 régions max + cycle émetteur
(Identify sans auth, op 9 `SetSceneHints`, monotonie après resync simulé
10 → 3 → 11 → 20). Le fichier vitest, lui, n'a pas tourné ici.

## 4. Câblage à appliquer dans Solar (travail d'intégration, non fait ici)

Étapes exactes, dans l'ordre :

1. **Options** — `src/types/index.ts`, `MountOptions` : ajouter le champ
   optionnel (esquisse, ne pas copier sans relecture contre le fichier) :
   ```ts
   sceneHints?: {
     pulsarWebSocketUrl: string;      // ex. "ws://127.0.0.1:4455"
     pulsarWebSocketPassword?: string; // mot de passe obs-websocket ; jamais en dur, fourni par l'hôte
     heartbeatMs?: number;             // défaut 250
   };
   ```
   L'URL et le mot de passe viennent de l'hôte (Prism ou l'application
   Solar) : Solar ne les connaît pas aujourd'hui. **Point ouvert (§5).**
2. **Construction** — `NativeLsdpRuntime` (constructeur, ~:159) : si
   `options.sceneHints` est présent, créer `new SceneHintsEmitter({url,
   password, heartbeatMs, onError: (e) => options.onError?.({...})})` et
   appeler `start()` dans `start()` (:207), `stop()` dans `disconnect()`
   (:213). L'émetteur ne doit jamais faire échouer `start()`/`disconnect()`
   (il absorbe ses erreurs).
3. **Émission, chemin scalaire rapide** — après `this.sequence =
   event.sequence` (:605) et avant le `return` du chemin `received` :
   appeler `emitChange({frameId: event.sequence, viewport, changed:
   resolveChangedRects(selectedOperations, projection), cut: false})`.
4. **Émission, chemin complet** — après `this.sequence = event.sequence`
   (:696), avant le dispatch `solar:lsdp-applied` : même appel avec
   `cut: rendering === "document" || scene_id/version changé`.
5. **Résolution des rects** — fonction `resolveChangedRects(operations,
   projection: NativeCompositionProjection | null, document)` à écrire
   dans le runtime ou un module voisin :
   - pour chaque opération JSON-patch, prendre le chemin (`op.path`,
     déjà rebasé sur le sélecteur, `selectedOperations`) ;
   - trouver la surface dont `ownerPath` correspond (préfixe du chemin
     ou égalité) ; prendre `surface.rect` (coordonnées globales de scène
     = pixels viewport quand `projection.viewport` égale la taille de
     rendu) ;
   - classe : type du nœud LSML au chemin (`document`, voir §5) ;
   - si aucune surface ne correspond → ignorer ce nœud (le hint part
     quand même, avec le fond seul si rien ne correspond).
   - **Attention :** `currentProjection` est `null` quand
     `nativeCompositionLSDP` n'est pas configuré (hôte non natif) — dans
     ce cas, pas de rects de projection : voir §5.

## 5. Points ouverts (non résolus, à trancher avant le câblage)

1. **Qui fournit l'URL + le mot de passe obs-websocket à Solar ?**
   Solar ne connaît pas Pulsar aujourd'hui. Options : l'hôte Solar (Prism
   ou l'application d'installation) les injecte via `MountOptions` ; ou
   Prism reste l'émetteur de secours. Sans eux, l'émetteur ne démarre pas
   (par construction : `url` requise, sinon pas d'instance).
2. **Résolution des rects sans projection native.** `currentProjection`
   est `null` sur les hôtes sans `nativeCompositionLSDP`. Il faut alors
   résoudre les rects depuis la géométrie LSML du nœud — **les noms de
   champs géométrie de `LSMLDocument` n'ont pas été vérifiés ici**
   (fichier `src/scenes/native-document.ts` non lu) : ne pas inventer,
   lire le schéma avant d'écrire `resolveChangedRects`. Alternative :
   n'émettre que sur les hôtes natifs (projection disponible) et rester
   sans ROI ailleurs (fail-open).
3. **Classification des nœuds (texte vs autre).** Le type de nœud LSML
   au chemin changé n'a pas été vérifié ici non plus. Non bloquant :
   la classe est informative, la priorité +0,1 par défaut s'applique à
   tout nœud changé ; le raffinement (ex. image statique → −0,1) est
   une amélioration, pas un prérequis.
4. **A/B lanes.** Deux hôtes Solar (lanes A/B) émettraient vers le même
   Pulsar ; Pulsar n'a qu'un seul `lastAcceptedFrameId`. Les compteurs
   des deux lanes s'entremêleraient (rejets `frame_id regressed`
   possibles). En pratique une seule lane est on-air : n'activer
   l'émetteur que sur la lane Program, ou accepter les rejets
   (fail-open, encodeur inchangé). À trancher avec le chantier Prism.
5. **Mot de passe obs-websocket de Pulsar.** Vérifier qu'il est configuré
   côté Pulsar et comment il est distribué à l'hôte Solar (jamais en dur,
   jamais commité).

## 6. Ce qui attend Windows / une décision

- `npm test` + `npm run typecheck` + `npm run lint` dans le repo Solar
  (branche `Anaïs-Recherche-pulsar-roi-solar`) — non faits ici.
- Câblage §4 (runtime + options + `resolveChangedRects`) — non fait ici.
- Round-trip live : Solar émet → Pulsar accepte (`accepted:true`,
  `applied_regions`), ROI visible (PSNR bande texte, check-list ROI
  phase 2, `docs/encoder-bench/phase2/PC-WINDOWS-CHECKLIST-ROI.md`).
- Reconnect/resync Solar en live : vérifier que les hints reprennent
  (monotonie émetteur, §2) et que la ROI ne reste pas bloquée sur
  l'ancienne scène (`clear_roi` au Take côté Pulsar).
- Décisions §5 (source URL/mot de passe, rects sans projection, lanes).
