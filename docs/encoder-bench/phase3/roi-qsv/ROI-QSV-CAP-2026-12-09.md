# Cap ROI QSV — vérification, verdict et patch préparé

**Date :** 2026-12-09 — Chantier 6/6, Pulsar objectif 2
**Branche :** `Anaïs-Recherche-pulsar-roi-qsv` (ZabLaboratory/Pulsar), jamais main
**Fork vérifié :** ZabLaboratory/obs-studio, pin `bd73b922` (OBS 32.1.2) —
fichiers lus **au pin** (API `?ref=bd73b922`), pas seulement sur la branche
par défaut. **Zéro run CI Lumencast, tests locaux uniquement.**
**Vérificateur :** `check_roi_qsv.py` — **8/8 pristine, 8/8 patched**,
contrôle négatif en échec comme attendu (voir §7).

## 0. Verdict — et correction d'une hypothèse de la Phase 2

**Le cap ROI QSV est déclaré. Le patch préparé ne bouche qu'un repli.**

Correction importante au rapport Phase 2 (§2, « comportement QSV (refus
gracieux attendu) ») : **c'est faux sur le chemin principal.** La ROI
fonctionne DÉJÀ sur QSV dans Pulsar aujourd'hui, parce que :

- les **6 infos QSV courantes** (v2 H.264, AV1, HEVC, tex + soft) déclarent
  déjà `OBS_ENCODER_CAP_ROI` au pin ;
- `resolveEncoderId` (stub `:4866`) essaie **`obs_qsv11_v2` d'abord** ;
- la Phase 2 (`pulsar:SetSceneHints` + `obs_encoder_add_roi`, fail-open)
  accepte donc la ROI sur QSV v2 sans aucun changement au fork.

Ce qui manque, c'est uniquement le **repli v1** : les 2 infos dépréciées
`obs_qsv11` / `obs_qsv11_soft` ne déclarent pas le cap, donc
`obs_encoder_add_roi()` y retourne `false`. Le patch préparé
(`obs-qsv11-roi-cap-v1.patch`, 2 lignes) déclare le cap sur ces 2 infos.
**Recommandation : appliquer** — sûr par construction (§4), coût nul hors
ROI (§5), et il rend le comportement QSV uniforme. Mais son impact live
est faible (§6) : le repli v1 est quasi-inatteignable dans Pulsar sur
OBS 32 — ce n'est pas le patch qui débloque la ROI QSV, elle est déjà
débloquée par v2.

## 1. État des lieux exact — les 8 infos QSV au pin

`plugins/obs-qsv11/obs-qsv11.c` au pin `bd73b922` (blob
`bafb136f76d906af14446259bf4aa73888fa8a20`, 43 998 octets — **octet-identique
à upstream master**, voir §2) :

| # | id | codec | variante | ligne `.caps` | ROI ? |
|---|---|---|---|---|---|
| 1 | `obs_qsv11` | h264 | tex (v1) | :1299 | **NON** — `DYN_BITRATE \| PASS_TEXTURE \| DEPRECATED` |
| 2 | `obs_qsv11_soft` | h264 | sysmem (v1) | :1323 | **NON** — `DYN_BITRATE \| INTERNAL \| DEPRECATED` |
| 3 | `obs_qsv11_v2` | h264 | tex (v2) | :1333 | OUI — `DYN_BITRATE \| PASS_TEXTURE \| ROI` |
| 4 | `obs_qsv11_soft_v2` | h264 | sysmem (v2) | :1357 | OUI — `DYN_BITRATE \| INTERNAL \| ROI` |
| 5 | `obs_qsv11_av1` | av1 | tex | :1367 | OUI |
| 6 | `obs_qsv11_av1_soft` | av1 | sysmem | :1389 | OUI |
| 7 | `obs_qsv11_hevc` | hevc | tex | :1399 | OUI |
| 8 | `obs_qsv11_hevc_soft` | hevc | sysmem | :1421 | OUI |

La Phase 1 n'avait lu que la ligne :1299 (v1 tex) et conclu « QSV ne
déclare pas le cap ». C'était vrai pour la ligne lue, faux comme
généralité : 6 infos sur 8 le déclarent.

## 2. Pourquoi v1 ne déclare pas le cap — preuve que c'est un oubli, pas une limite

1. **Le fork n'y est pour rien.** `docs/LIBOBS-CHANGES.md` (Pulsar main
   `66bff3f3`, 39 138 octets) : **0 occurrence** de `qsv` ou `roi` — le
   fork ne touche pas à obs-qsv11. Le fichier au pin est **octet-identique
   à upstream master** (même blob `bafb136f…`, mêmes 43 998 octets,
   mêmes lignes de caps). L'état « v1 sans cap » est celui d'OBS amont
   32.1.2 lui-même.
2. **v1 et v2 partagent le même code, à la ligne près.** Preuves
   (`obs-qsv11.c`, vérifiées par `check_roi_qsv.py` QSV-4) :
   - soft v1 et soft v2 : **la même fonction** `obs_qsv_create_h264`
     (`:821-824`), appelée par les deux infos (`:1314` et `:1348`) ;
   - tex v1 et tex v2 : la même `obs_qsv_create_tex()` (`:837-872`), seul
     le `fallback_id` change (`obs_qsv11_soft` vs `obs_qsv11_soft_v2`,
     `:874-882`) ;
   - `obs_qsv_setup_rois` est appelée depuis **les deux** chemins
     d'encode (`obs_qsv_encode` :1211-1212 et `obs_qsv_encode_tex`
     :1269-1270), sans distinction v1/v2 ;
   - les défauts v1/v2 ne diffèrent que par `__ver` (1 vs 2, `:185-193`)
     — un marqueur de migration de réglages, pas un chemin d'encodage.
   Il n'existe donc **aucun chemin de code propre à v1** qui justifierait
   de lui refuser la ROI : l'instance `QSV_Encoder_Internal`, la session
   MFX et le codec (AVC) sont les mêmes.
3. **Les infos v1 sont marquées `DEPRECATED`.** L'explication la plus
   probable — non prouvée par l'historique git, mais cohérente avec les
   faits — est que l'auteur amont de la ROI QSV a ajouté le cap aux
   infos courantes et n'a pas touché aux ids dépréciés, qu'OBS conserve
   pour compatibilité. Rien dans le code ne suggère une incapacité
   matérielle ou d'API : le backend ROI ne connaît même pas la notion
   de v1/v2.

## 3. La plomberie ROI QSV — ce qui existe déjà

Chaîne complète, vérifiée au pin :

1. **Gate libobs** — `libobs/obs-encoder.c:1988-2006` (`obs_encoder_add_roi`) :
   retourne `false` si le cap est absent (`:1992`), si la région fait
   moins de 16 px de côté (`:1995`), ou si la priorité est hors [-1, 1]
   (`:1998`). C'est le **seul** endroit où le cap intervient.
2. **Collecte** — `obs_qsv11.c:1168-1190` (`obs_qsv_setup_rois`) : ne
   tourne que si `obs_encoder_has_roi()` ; énumère les ROI via
   `obs_encoder_enum_roi` et les passe **en ordre inverse** au backend
   (commentaire : « pass-through […] more or less directly »).
3. **Backend** — `plugins/obs-qsv11/QSV_Encoder.cpp:146-160` :
   `qsv_encoder_add_roi` convertit la priorité en
   `delta = (mfxI16)(-51.0f * roi->priority)` (`:152`, même échelle que
   x264/NVENC H.264) puis `AddROI(...)` ; `qsv_encoder_clear_roi`
   appelle `ClearROI()`.
4. **MFX** — `QSV_Encoder_Internal.cpp:920-953` (`AddROI`/`ClearROI`) :
   `m_roi` = `MFX_EXTBUFF_ENCODER_ROI`, `MFX_ROI_MODE_QP_DELTA`, max
   256 ROI (au-delà : warning + ROI ignorée) ; le tampon est attaché à
   `m_ctrl` (`ExtParam`/`NumExtParam`), et `m_ctrl` est passé à
   `EncodeFrameAsync` sur **les deux** chemins d'encode (`:767` et
   `:825`). `ClearROI` remet `m_ctrl` à zéro (`:950-951`). Le SDK
   aligne lui-même les coordonnées sur les blocs (commentaire `:930-931`).
5. **Côté Pulsar** — la Phase 2 appelle `add_roi`/`clear_roi` en
   fail-open (refus = log, encodeur inchangé) et retient l'encodeur
   dans le chemin early-return. Rien à changer côté stub.

## 4. Le patch — 2 lignes, aucun changement hors ROI

`obs-qsv11-roi-cap-v1.patch` (à appliquer depuis la racine du fork
obs-studio, au pin `bd73b922` ; `patch -p1 < …`) :

```diff
--- a/plugins/obs-qsv11/obs-qsv11.c
+++ b/plugins/obs-qsv11/obs-qsv11.c
@@ -1296,7 +1296,7 @@
-	.caps = OBS_ENCODER_CAP_DYN_BITRATE | OBS_ENCODER_CAP_PASS_TEXTURE | OBS_ENCODER_CAP_DEPRECATED,
+	.caps = OBS_ENCODER_CAP_DYN_BITRATE | OBS_ENCODER_CAP_PASS_TEXTURE | OBS_ENCODER_CAP_DEPRECATED | OBS_ENCODER_CAP_ROI,
@@ -1320,7 +1320,7 @@
-	.caps = OBS_ENCODER_CAP_DYN_BITRATE | OBS_ENCODER_CAP_INTERNAL | OBS_ENCODER_CAP_DEPRECATED,
+	.caps = OBS_ENCODER_CAP_DYN_BITRATE | OBS_ENCODER_CAP_INTERNAL | OBS_ENCODER_CAP_DEPRECATED | OBS_ENCODER_CAP_ROI,
```

**Pourquoi c'est sûr :**

- **Aucun changement de comportement sans ROI.** `obs_qsv_setup_rois`
  ne tourne que si `has_roi()` ; sans ROI, l'encode est octet-identique
  avant/après patch (le patch ne touche qu'une constante de caps, lue
  uniquement par le gate `add_roi` et par l'énumération des caps).
- **Avec ROI, le code exécuté est celui de v2.** Même create, même
  encode, même `setup_rois`, même backend, même session MFX, même codec.
  Il n'y a pas de branche « v1 » dans le backend : un matériel qui
  accepte la ROI en v2 l'accepte en v1, et inversement.
- **Le stub est déjà fail-open.** Si `add_roi` refusait quand même
  (matériel sans support ROI), la Phase 2 logue et continue sans ROI —
  pas de crash, pas de frame perdue par le patch lui-même.

**Numérotation fork :** ce serait le patch libobs **n° 63** si le patch
IDR n° 62 (voie 1, Phase 2) est appliqué avant, **n° 62** sinon. Les deux
chantiers ont utilisé « 62 » en préparation — à trancher avec la
décision IDR, et à consigner dans `docs/LIBOBS-CHANGES.md` à
l'application. Le patch ne modifie rien d'autre ; il ne touche pas à
`LIBOBS-CHANGES.md` lui-même (à faire au moment de l'application).

## 5. Risques résiduels et limites connues (pré-existantes, hors scope)

- **Échelle AV1 (`-51`, ToDo amont).** `QSV_Encoder.cpp:150-151` :
  « ToDo figure out if this is different for AV1 » — le delta `-51`
  est appliqué aussi à AV1, alors que NVENC utilise `-128` pour AV1
  (`nvenc.c:1197-1225`). C'est le comportement amont actuel des infos
  AV1 qui déclarent déjà le cap ; le corriger serait un second patch,
  pas celui-ci. Impact Pulsar : nul aujourd'hui (AV1 QSV non résolu
  par `resolveEncoderId`, NVENC AV1 hors scope).
- **Matériel sans support ROI.** Si un GPU rejetait
  `MFX_EXTBUFF_ENCODER_ROI`, `EncodeFrameAsync` retournerait une
  erreur et `obs_qsv_encode` échouerait la frame (`warn("encode failed")`,
  `:1217-1220`) au lieu d'ignorer silencieusement la ROI. Ce risque
  existe **déjà** pour v2/AV1/HEVC (même code) et n'a jamais été
  observé ; Intel documente ROI/QP_DELTA comme supporté sur les
  plateformes QSV H.264/HEVC/AV1 du runtime MFX/VPL utilisé. Aucun
  garde-fou supplémentaire n'est ajouté — le fail-open du stub couvre
  le refus à l'admission, pas un rejet MFX à l'encode. À surveiller
  sur la première machine QSV (§6).
- **256 ROI max côté backend** (`QSV_Encoder_Internal.cpp:922`) vs 16
  côté stub Phase 2 — pas de conflit, le stub est plus strict.
- **Ordre inverse** des ROI dans `setup_rois` — quirk amont documenté,
  sans effet sur le cap.

## 6. Portée réelle pour le live du 15 janvier 2027 — honnête

**Impact direct : quasi nul sur le live.** Trois faits :

1. Pulsar essaie `obs_qsv11_v2` d'abord (`resolveEncoderId`, stub
   `:4866` ; disponibilité = id énuméré par `obs_enum_encoder_types`,
   `:4851-4860`). En OBS 32, v2 est toujours énuméré quand le plugin
   QSV charge : v1 n'est choisi que si v2 est absent du build.
2. Si la **création** de v2 échoue, le stub ne retente pas v1 : il
   bascule sur x264 (`:6357-6376`, `applyX264Defaults`). Le repli v1
   n'est donc atteignable ni par disponibilité, ni par échec de
   création, dans le code actuel.
3. Le PC live (Desktop-6DJBJGG, RTX 3070) n'a pas de QSV du tout :
   QSV est un chemin Intel iGPU, hors du live du 15 janvier.

**Ce que le patch apporte quand même :** uniformité (tout encodeur QSV
existant honore la ROI), robustesse face à un build OBS sans v2, et
fermeture propre du point « cap ROI QSV » ouvert en Phase 1/2 — sans
coût ni risque mesurable. **Décision Mathias requise :** appliquer
comme patch fork n° 62/63 (avec ou avant l'IDR), ou laisser v1 sans cap
en connaissance de cause. Dans les deux cas, la ROI QSV sur le chemin
principal **n'attend pas cette décision** : elle est déjà disponible
via v2, à prouver sur machine Intel (§7).

**Coût si appliqué :** rebase ~0 (2 lignes, contexte stable), 1 commit
fork, mise à jour `LIBOBS-CHANGES.md`. Aucun changement côté Pulsar,
aucun changement de réglage live.

## 7. Tests locaux effectués

`check_roi_qsv.py` (8 checks, fichiers + lignes exactes) :

| Mode | Résultat |
|---|---|
| `--expect pristine` sur `obs-qsv11.c` au pin `bd73b922` | **8/8 PASS** — 6 infos déclarent ROI (:1333, :1357, :1367, :1389, :1399, :1421), v1 sans cap (:1299, :1323), plomberie partagée, backend MFX, gate libobs, patch applicable, kQsv v2 d'abord |
| `--expect patched` sur le fichier patché | **8/8 PASS** — 8/8 infos déclarent ROI (:1299, :1323 ajoutées) |
| Contrôle négatif (fichier patché + `--expect pristine`) | **5/8, exit 1** — QSV-2, QSV-3, QSV-7 en FAIL comme attendu : le vérificateur discrimine bien |

Application du patch vérifiée séparément : `patch --dry-run -p1` OK,
application réelle OK, résultat **octet-identique** au fichier patché
de référence, `patch -R --dry-run` OK (réversible).

**Non fait ici (impossible dans cette VM) :** compilation Windows
(MSVC + SDK Intel MFX/VPL + OBS 32.1.2), test d'encode QSV réel,
preuve qu'un `add_roi` sur v1 produit bien un delta QP visible.
Voir §8.

## 8. Ce qui attend Windows / matériel QSV

Machine Intel avec iGPU (pas le PC RTX 3070 — pas de QSV) :

1. Compiler le fork au pin + patch (MSVC, `obs-qsv11` activé) ; vérifier
   que `obs_qsv11` et `obs_qsv11_soft` apparaissent avec le cap ROI
   (log OBS ou `obs-encoder` caps).
2. Spawn Pulsar `PULSAR_VIDEO_ENCODER=qsv` sur une scène texte : ROI
   acceptée via v2 (chemin principal) — PSNR bande texte vs sans ROI,
   comme le banc Phase 1 variantes L/K (ffmpeg) mais côté Pulsar.
3. Forcer le chemin v1 pour prouver le patch : build de test avec
   `kQsv` inversé (`{"obs_qsv11", "obs_qsv11_v2"}`) OU OBS sans v2 —
   puis mêmes mesures ; vérifier 0 frame perdue et ROI appliquée.
   Sans ce test, le patch reste « sûr par construction » mais non
   prouvé sur silicium.
4. Surveiller le premier encode avec ROI active : 0 `warn("encode failed")`
   QSV, 0 `MFX_ERR_UNSUPPORTED` — le seul mode d'échec redouté (§5).

**Fichiers :** `check_roi_qsv.py`, `obs-qsv11-roi-cap-v1.patch`, ce
rapport, `PHASE3-ROI-QSV-AVANCEMENT-2026-12-09.md` — sous
`docs/encoder-bench/phase3/roi-qsv/` de la branche
`Anaïs-Recherche-pulsar-roi-qsv`.
