# Pulsar objectif 2 — Chantier 6/6 : cap ROI QSV — avancement 2026-12-09

**Branche :** `Anaïs-Recherche-pulsar-roi-qsv` (ZabLaboratory/Pulsar),
depuis main `66bff3f3`, jamais main, jamais merge/release.
**CI/CD :** zéro run volontaire (Lumencast sans budget), tests en local
uniquement. **NVENC AV1 hors scope.** Audit Blue et Grid VPS non touchés.

## 0. Résumé

| Question | Réponse |
|---|---|
| Le cap ROI QSV existe-t-il ? | **Oui, sur 6 infos sur 8** — v2 H.264, AV1, HEVC (tex + soft) le déclarent déjà au pin |
| Qui ne le déclare pas ? | Les 2 infos **v1 dépréciées** (`obs_qsv11`, `obs_qsv11_soft`) |
| Pourquoi ? | **Oubli amont**, pas une limite : fichier au pin octet-identique à upstream master, fork sans aucun patch QSV/ROI, v1 et v2 partagent exactement le même code (create, encode, backend MFX) |
| Verdict | **Cap déclaré** — patch préparé de 2 lignes (`obs-qsv11-roi-cap-v1.patch`), sûr par construction, aucun changement hors ROI |
| Correction Phase 2 | « Refus gracieux attendu sur QSV » est **faux sur le chemin principal** : Pulsar essaie `obs_qsv11_v2` d'abord, qui déclare le cap — la ROI QSV fonctionne déjà aujourd'hui via v2 |
| Impact live 15 janvier | **Quasi nul** : le repli v1 est quasi-inatteignable (échec de création v2 → repli x264, pas retry v1), et le PC live (RTX 3070) n'a pas de QSV |
| Reste à faire | Compilation Windows + preuve sur matériel Intel (pas le PC RTX 3070) ; décision Mathias : appliquer comme patch fork n° 62/63 ou laisser v1 sans cap |

## 1. Preuves (toutes vérifiées au pin bd73b922, pas sur la branche par défaut)

- `plugins/obs-qsv11/obs-qsv11.c` au pin : blob
  `bafb136f76d906af14446259bf4aa73888fa8a20`, 43 998 octets,
  **octet-identique à upstream master** (même blob, mêmes lignes de caps).
- `docs/LIBOBS-CHANGES.md` (Pulsar main `66bff3f3`) : **0 occurrence**
  de `qsv` / `roi` — le fork ne modifie pas obs-qsv11.
- Infos sans cap : `:1299` (v1 tex), `:1323` (v1 soft). Infos avec cap :
  `:1333`, `:1357`, `:1367`, `:1389`, `:1399`, `:1421`.
- Chemin partagé v1/v2 : soft = même `obs_qsv_create_h264` (`:821`,
  appelé `:1314` et `:1348`) ; tex = même `obs_qsv_create_tex()`
  (`:837`, seul le `fallback_id` change) ; `obs_qsv_setup_rois`
  appelée depuis `obs_qsv_encode` (`:1211`) et `obs_qsv_encode_tex`
  (`:1269`) ; défauts v1/v2 = même fonction, seul `__ver` change.
- Backend : `QSV_Encoder.cpp:146-160` (`qsv_encoder_add_roi`,
  delta `-51.0f * priority`), `QSV_Encoder_Internal.cpp:920-953`
  (`MFX_EXTBUFF_ENCODER_ROI`, `MFX_ROI_MODE_QP_DELTA`, max 256),
  `m_ctrl` passé à `EncodeFrameAsync` (`:767`, `:825`).
- Gate libobs : `obs-encoder.c:1992` (refus sans cap), `:1995`
  (région < 16 px), `:1998` (priorité hors [-1, 1]).
- Stub Pulsar (main, pristine) : `kQsv = {"obs_qsv11_v2", "obs_qsv11"}`
  (`:4866`, v2 d'abord) ; échec de création → repli x264 (`:6357-6376`),
  pas de retry v1.

## 2. Le patch

`obs-qsv11-roi-cap-v1.patch` — 2 lignes, `patch -p1` depuis la racine
du fork obs-studio au pin `bd73b922` :

- `:1299` : `… | OBS_ENCODER_CAP_DEPRECATED,` →
  `… | OBS_ENCODER_CAP_DEPRECATED | OBS_ENCODER_CAP_ROI,`
- `:1323` : idem (variante `INTERNAL`).

Numérotation : **n° 63** si le patch IDR n° 62 (Phase 2) est appliqué
avant, **n° 62** sinon — les deux chantiers ont préparé un « 62 »,
à trancher avec la décision IDR ; consigner dans
`docs/LIBOBS-CHANGES.md` à l'application. Le patch est **préparé, non
appliqué** au fork.

## 3. Tests locaux

Vérificateur `check_roi_qsv.py` (8 checks, fichiers + lignes exactes) :

| Mode | Résultat |
|---|---|
| `--expect pristine` (pin) | **8/8 PASS** |
| `--expect patched` | **8/8 PASS** (8/8 infos déclarent ROI) |
| Contrôle négatif (patché + `--expect pristine`) | **5/8, exit 1** — QSV-2/3/7 en FAIL comme attendu |

Application du patch : `patch --dry-run -p1` OK, application réelle OK,
résultat **octet-identique** au fichier patché de référence,
`patch -R --dry-run` OK.

**Non fait, impossible ici :** compilation Windows (MSVC + MFX/VPL),
encode QSV réel, preuve du delta QP sur v1. Reste sur machine Intel
(check-list §8 du rapport cap).

## 4. Risques résiduels (pré-existants, hors scope du patch)

- AV1 : delta `-51` appliqué aussi à AV1 (ToDo amont
  `QSV_Encoder.cpp:150`) alors que NVENC utilise `-128` — comportement
  amont actuel, second patch éventuel, pas celui-ci.
- Matériel sans support ROI : `EncodeFrameAsync` en erreur → frame
  échouée (pas d'ignorance silencieuse). Risque déjà présent pour
  v2/AV1/HEVC, jamais observé ; à surveiller au premier test Intel.

## 5. Décisions attendues de Mathias

Décision Mathias **2026-12-09 07:34 CET** (pendant le chantier) : toutes
les solutions en parallèle, en autonomie, une branche par solution
(6 chantiers : patch libobs n° 62, reconfigure NVENC, ROI Solar, ROI
Prism, GOP 10, cap QSV) ; rapport PHASE3-TOUTES-SOLUTIONS attendu du
coordinateur. Ce chantier est le 6e.

Reste à trancher :
1. Appliquer le patch au fork (n° 62 ou 63, selon l'IDR) ou laisser v1
   sans cap en connaissance de cause — la ROI QSV principale (v2)
   n'attend pas cette décision.
2. Rappel Phase 2, inchangé : émetteur des hints (Solar vs Prism),
   carte ROI par défaut pour le 15 janvier, patch IDR n° 62 go/no-go.

## 6. Fichiers poussés

`docs/encoder-bench/phase3/roi-qsv/` (branche
`Anaïs-Recherche-pulsar-roi-qsv`, tête à compléter après push) :
`ROI-QSV-CAP-2026-12-09.md`, `obs-qsv11-roi-cap-v1.patch`,
`check_roi_qsv.py`, `PHASE3-ROI-QSV-AVANCEMENT-2026-12-09.md` (ce rapport).

Note Pulsar : **14,5/20 inchangée** — recherche + patch préparé non
appliqué au fork, pas de code livré en production.
