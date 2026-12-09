# ROI — variante émetteur Prism vs variante émetteur Solar

**Date :** 2026-12-09. **Chantier 4/6** (Pulsar objectif 2).
**Contrat unique :** `pulsar:SetSceneHints` (§3.2 du rapport de recherche),
implémenté côté Pulsar sur la branche `Anaïs-Recherche-pulsar-roi-prism`
(vendor dans `pulsar-multi-stream`, `add_roi`/`clear_roi` dans le stub,
fail-open). Ce document compare les deux émetteurs possibles du même
contrat. Les faits Prism sont vérifiés dans le code Prism (main
`e00c8533`) ; les faits Solar sont ceux du rapport de recherche §3.2–§3.3
(Solar applique les mutations et connaît les bbox des nœuds touchés) —
non re-vérifiés dans le code Solar ici.

## 1. Ce que chaque émetteur sait (vérifié)

| Information du hint | Solar | Prism |
|---|---|---|
| `frame_id` | Compteur Vision, exact, monotone par construction | `frameId` du `TakeCommitted`, exact (Prism est l'auteur du Take ; `pulsar-scene-switch.ts`, `prepareAndTake` retourne `frameId`/`ptsNs`) |
| `cut` | Connu (mutation de scène / Take vu par Solar) | Exact : Prism EST l'auteur du Take |
| Régions texte (bbox + classe `text`) | **Oui** — nœuds texte LSML avec bbox et z-order | **Non** — le texte vit dans le rendu CEF de Vision. Le plan de composition native reçu de Solar ne porte que des surfaces de capture (jeu, caméra) et des groupes ; « all layout geometry remains owned by Vision » (`native-composition-consumer.ts:161`) |
| Région fond | Oui (cadre entier) | Oui (viewport lu sur `pulsar:GetVideoSettings`, `width`/`height` = taille de sortie, sans downscale) |
| `complexity` 0..1 | Estimable (les deltas LSDP disent ce qui vient de changer) | **Non** — aucun estimateur de mouvement dans Prism (seul un flag de trace `PRISM_CAPTURE_MOTION_TRACE` existe) ; champ omis en v1 |
| Canal vers Pulsar | À construire (Solar → obs-websocket Pulsar) | **Existe déjà** — même canal loopback authentifié, vendors `pulsar:*` déjà utilisés par `PulsarSceneSwitch` (`CallVendorRequest`, vendor `pulsar-scene-switch`) |

Point dur : une surface de capture (jeu, caméra) n'est ni du `text` ni
du `background`. La mapper sur `background` pénaliserait en QP
exactement le contenu qui doit rester net ; la mapper sur `text`
serait un mensonge sémantique. La v1 Prism n'émet donc QUE le fond
plein cadre (priorité libobs −0,1 = qoffset +0,1).

## 2. Latence — quand la ROI s'applique

| | Solar | Prism (v1, post-Take) |
|---|---|---|
| Moment d'émission | Synchrone avec la mutation, avant le rendu de la frame concernée | Après `TakeCommitted` vérifié, dans `AntennaArm.send()` |
| ROI effective à partir de | La première frame du nouveau contenu | La frame suivant la réception du hint (~1 aller-retour loopback, quelques ms, typiquement < 1 frame à 60 ips, mais non borné : dépend du scheduling du thread main Electron) |
| Frame du Take | Couverte (hint avant la frame) | **Non couverte** : les premières frames post-Take — dont l'IDR du Take si le forçage IDR existe — encodent sans ROI |
| TTL 500 ms côté stub | Sans effet en pratique (hint frais à l'émission) | Un hint retardé de > 500 ms par le thread main serait ignoré à la réception (fail-open : pas de ROI jusqu'au prochain Take) |

Optimisation Prism documentée (non implémentée en v1) : émettre dès
`PreviewReady` avec `frame_id` = frame du dernier Take — le hook Take
côté stub re-pose le hint si `hint.frame_id <= frame Take`, donc la ROI
couvrirait la frame du Take elle-même. Coût : un second point
d'émission et une règle de `frame_id` à tenir (dernier Take connu).

## 3. Fiabilité

| | Solar | Prism |
|---|---|---|
| Exactitude des régions | Exacte (bbox réelles) | Fond seul exact ; texte absent en v1 |
| Gain atteignable | Texte +3,7 dB (−0,1, §5.4 N5) + fond −29 % bits (§5.4 N7) | Fond seul : −29 % bits en CRF pour −2,6 dB texte (§5.4 N7) — **économie de bits, pas gain de qualité texte** |
| Dépendances | Solar vivant + canal Solar→Pulsar | Prism vivant + Pulsar vivant ; survit à un redémarrage Solar (le Take existe même sans Solar, côté capture native) |
| Mode de défaillance | Pas de hint si Solar tombe ou si le rendu est hors Solar | Pas de hint si le thread main est occupé > 500 ms ; jamais de blocage du Take (fail-open, émetteur non levant) |
| Observabilité | Réponse vendor + télémétrie stub (identiques) | Idem + journal Prism (`prism.antenna`, succès/échec par Take) |

## 4. Coût d'implémentation

| | Solar | Prism |
|---|---|---|
| Code | Émetteur dans Solar/Vision + client obs-websocket (nouveau chemin) | Fait (chantier 4/6) : `pulsar-scene-hints.ts` + test vitest + câblage `antenna-arm.ts` (3 hunks), gate `PRISM_SCENE_HINTS_EMIT=1` |
| Risque live | Nouveau chemin d'émission à valider | Faible : le chemin Take n'est pas modifié (appel après le journal `sent`, émetteur non levant, défaut off) |
| Reste à faire | Définir l'émetteur Solar (branche chantier 3/6) | Publier les rects texte Solar → Prism pour débloquer le gain texte côté Prism (voir §5) |

## 5. Recommandation

Les deux variantes ne sont pas interchangeables : **Solar est la seule
qui puisse porter le gain texte (+3,7 dB) ; Prism est la seule qui
garantisse `frame_id`/`cut` sans nouveau canal** et qui fonctionne même
quand Solar ne peut pas émettre.

- **Voie principale : Solar** (chantier 3/6) — seule voie vers le gain
  texte, latence nulle.
- **Filet : Prism** (ce chantier) — fond + `cut` exacts, déjà prêt,
  activable pour le 15 janvier par `PRISM_SCENE_HINTS_EMIT=1` si
  l'émetteur Solar n'est pas prêt.
- **Un seul émetteur actif à la fois (v1).** Si les deux émettent, le
  stub accepte le dernier hint dont le `frame_id` est monotone : un
  hint Solar à `frame_id` Vision élevé ferait rejeter comme régressé
  le hint Prism post-Take (et inversement). La coexistence exige une
  discipline d'ordre (Solar prioritaire, Prism n'émettant qu'en
  l'absence de hint Solar frais) — **décision ouverte**, à trancher
  avant toute double activation.
- **Interface manquante (pour débloquer le gain texte côté Prism) :**
  publication des rects texte par Solar vers Prism (par ex. extension
  du plan de composition native avec les nœuds texte, ou canal dédié).
  Tant qu'elle n'existe pas, l'émetteur Prism reste fond seul, et le
  point d'extension est `textRegions` dans `buildTakeHints` (validées
  comme les autres régions, triées fond-d'abord).

## 6. Sources (lignes vérifiées)

- Prism `pulsar-scene-switch.ts` (main) : `CallVendorRequest`
  `pulsar-scene-switch` / `Prepare` / `Take`, `prepareAndTake` retourne
  `frameId`/`ptsNs` ; `SceneSwitchObs.call` = surface obs-ws.
- Prism `antenna-arm.ts` (main) : `send()` compose → `Prepare` →
  `Take` → `TakeCommitted` vérifié → journal `sent` ; point de
  câblage du hint après le journal.
- Prism `native-composition-contracts.ts` : plan = `viewport` +
  `surfaces[]` (`rect`) + `groups[]` (`bounds`) ; aucune classe texte.
- Prism `native-composition-consumer.ts:161` : « all layout geometry
  remains owned by Vision ».
- Pulsar `plugin-main.cpp:1708` (`on_get_video_settings`) : `width` /
  `height` = `output_width` / `output_height` ; pas de downscale
  (`obs_encoder_set_scaled_size` jamais appelé, cf. commentaire
  `GetCapabilities`).
- Recherche §3.2 / §5.4 : contrat, valeurs N5 (+3,7 dB texte −0,1) et
  N7 (−29 % bits fond +0,1, −2,6 dB texte).
