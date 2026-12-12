# Encodeur objectif 2 — rebase sur main Linux/trinité et merge (2026-12-11)

Ordres Mathias 2026-12-11 22:02–22:03 CET : « Go tout merge avec la version
linux etc », « Rebase encodeur, test linux et push main aussi ensuite ».
**État 2026-12-12 : mergé dans main (`ef2f3a08`, arbre `46dc4dfd`),
CTest Linux 14/14, rien activé par défaut, aucun déploiement.**
Base : main Pulsar `6a408fae` (socle Linux `7343b719` + trinité max).
Branche : `Anaïs-Recherche-pulsar-encoder-rebase-linux` — fusion finale
encodeur (`Anaïs-Recherche-pulsar-encoder-final` `67732e62`, 6 commits
cherry-pickés, 0 conflit ; auto-merge stub/multi-stream préserve la
résolution encodeurs Linux VAAPI/NVENC/QSV du socle) + déduplication +
docs validation/pc-pack + cap ROI QSV en 0067.

## Sort de chaque branche encodeur

| Branche (tête vérifiée GitHub 2026-12-11) | Sort |
|---|---|
| `encoder-final` `67732e62` | **Intégrée** — candidate merge, rebasée sur `6a408fae` (GOP10 + ROI + dispatcher IDR unifié, défaut off) |
| `encoder-validation` `d2003110` | **Docs intégrées** (phase3, phase4 pc-pack, phase6) ; stub d'intégration phase 4 **supersédé** par la fusion finale, non repris |
| `encoder-gop-av1` `b9449d87` | **Gardée en recherche** — benchs AV1/GOP phases 1–10 (77 fichiers) ; conclusions dans `SYNTHESE-OBJECTIF-2.md` intégrée ; AV1 logiciel VOD seulement (libaom lag 25), rien pour le live |
| `idr-unified` `68a69541` | **Intégrée dans finale** (commits `62e3be7`/`c2a26c1` ancêtres) + doc phase 9 (+6 lignes) reprise |
| `idr-patch62` `2e854151` | **Supersédée** — patch v1 remplacé par v2 unifiée, entrée main comme `patches-linux/0066` (socle Linux) ; branche gardée archive |
| `idr-reconfigure` `76a5b88c` | **Intégrée via dispatcher** (mode `reconfigure`, défaut off) ; docs phase3/reconfigure intégrées |
| `roi-solar` Pulsar `ad18b4b7` | **Intégrée dans finale** (vendor `pulsar:SetSceneHints`, add_roi/clear_roi, carte défaut opt-in off). Émetteur Solar (branche sœur Solar `6cc11ca0`) : **reste sur sa branche**, hors périmètre Pulsar |
| `roi-prism` Pulsar `dc6483d7` | **Intégrée dans finale** (même code Pulsar octet-identique). Émetteur Prism (branche sœur Prism `5b5d9e40`, textRegions + interlock) : **reste sur sa branche** |
| `gop10` `31f63b67` | **Intégrée dans finale** (correctif repli x264 keyint) ; docs phase3/gop10 intégrées |
| `roi-qsv` `ece1fc2f` | **Intégrée** — patch cap ROI v1 entré comme `patches-linux/0067-fix-obs-qsv11-roi-cap-v1.patch` (renommé 0066→0067, file `docs/linux-port/NUMEROTATION-PATCHES.md`, hunks octet-identiques), docs phase3/roi-qsv + phase5/qsv-v1 intégrées, séquence `build-linux-fork.sh` 33→34 patches |
| `aq-mode` `79b54011` | **Non intégrée, abandonnée** — aq-mode 3 mesuré perdant phase 8 (10/10 paires, texte −2,08 à −2,86 dB) ; knob non mergé, branche gardée recherche |

## Déduplications / numérotation

- `patches/0065-feat-libobs-encoder-request-keyframe.patch` (finale)
  **retiré** : doublon de `patches-linux/0066-…` déjà dans main (rebase
  socle Linux + garde `context.data` NULL) et collision de numéro avec
  `patches/0065-perf-d3d11-opt-in-program-present-queue.patch`.
  Commentaires vivants du stub alignés 0065→0066 ; rapports datés
  inchangés (archives).
- File 0066 IDR / **0067 ROI QSV (nouveau)** / 0068 présentation /
  0069 shared-memory / 0070 ROI VAAPI / 0071 audio : complète, aucun
  doublon, aucune collision.
- Dispatcher IDR : défaut `off` inchangé, alias legacy
  `PULSAR_TAKE_IDR_RECONFIGURE=1` conservé, garde
  `#ifdef OBS_ENCODER_REQUEST_KEYFRAME` (stub compilable libobs stock).
  ROI carte par défaut opt-in off. GOP : `PULSAR_VIDEO_KEYINT_SEC`
  défaut 2 inchangé (10 = opt-in opérateur, ingest Twitch à prouver PC).

## Preuves Linux et reste PC

Voir rapport `ENCODEUR-REBASE-LINUX-MERGE-2026-12-11.md` (workspace
pulsar-encoder) pour les chiffres du soir : build fork 34/34 patches,
build Pulsar, CTest, banc x264 corpus 30 s (GOP Take/scenecut/ROI),
dispatcher, flux RTMP local. Reste PC (non simulé, ne bloque pas le
merge, code gardé) : builds MSVC, reconfigure NVENC, 100 Takes × 3 modes,
VMAF Windows, ingest Twitch GOP 10 s ≥ 10 min, round-trips ROI
Solar/Prism vraie scène, QSV machine Intel. NVENC AV1 impossible RTX 3070.
