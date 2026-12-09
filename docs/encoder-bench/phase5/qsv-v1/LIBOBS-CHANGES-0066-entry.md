# Patch 0066 — entrees de documentation pretes a coller

Appliquer quand le patch entre dans `patches/` (pas dans cette branche
de recherche : les fichiers de travail restent sous
`docs/encoder-bench/phase5/qsv-v1/`).

Numerotation : 0066 = 63e fichier du stack. Le patch IDR est le
fichier 0065 (62e) ; ce patch QSV v1 vient donc apres, sans conflit
de nom. Le « n° 62 / n° 63 » des rapports Phase 2/3 designait le
rang dans le stack, pas le nom de fichier : 0065 et 0066 levent
l'ambiguite.

## 1. docs/LIBOBS-CHANGES.md — ajouter a la fin de l'inventaire (§ Complete patch inventory, apres l'entree 0065)

```
### 0066-fix-obs-qsv11-roi-cap-v1

[Source patch](../patches/0066-fix-obs-qsv11-roi-cap-v1.patch)

Declares `OBS_ENCODER_CAP_ROI` on the two deprecated QSV v1 encoder
infos (`obs_qsv11` tex and `obs_qsv11_soft` sysmem) in
`plugins/obs-qsv11/obs-qsv11.c`. The six current infos (v2 H.264, AV1,
HEVC, tex + soft) already declare the cap upstream, so the main QSV
path of Pulsar (`obs_qsv11_v2`, tried first) already accepts ROI; this
patch only closes the v1 fallback. v1 and v2 share exactly the same
code: same `obs_qsv_create_h264` for soft, same `obs_qsv_create_tex`
for tex (only `fallback_id` differs), same `obs_qsv_setup_rois` from
both encode paths, same `QSV_Encoder_Internal` backend
(`MFX_EXTBUFF_ENCODER_ROI`, `MFX_ROI_MODE_QP_DELTA`, `m_ctrl` passed
to `EncodeFrameAsync` on both paths). The missing cap on v1 is an
upstream omission (the file at pin `bd73b922` is byte-identical to
upstream master), not a hardware or API limitation.

Without an active ROI this patch changes nothing: `obs_qsv_setup_rois`
runs only when `obs_encoder_has_roi()`, and `add_roi` retains nothing
without the cap. With ROI, the code executed is the one already live
for v2. No behaviour change outside ROI.

Affected files: `plugins/obs-qsv11/obs-qsv11.c` (2 lines, `.caps` of
the two v1 infos only).

Validation at authoring (Linux VM, no GPU, no MSVC, Phase 5 re-run):
the patch applies cleanly (`patch --dry-run`, real `patch`, and
`git apply` give byte-identical results, sha256 `16704e87…`);
`patch -R` returns to the pristine file byte-identically; static
verifier `docs/encoder-bench/phase5/qsv-v1/check_roi_qsv.py` 8/8 on
the pristine tree, 8/8 on the patched tree, negative control 6/8
exit 1 (QSV-2/QSV-3 fail as expected; QSV-7 passes because GNU patch
2.7.6 `--batch` auto-detects an already-applied patch and assumes
`-R` with rc 0 — see Phase 5 report §3). Windows MSVC build of the
full fork + live QSV encode proof on Intel hardware still required
before any live use (the live PC, RTX 3070, has no QSV).
```

## 2. docs/LIBOBS-CHANGES.md — compteurs a mettre a jour

- Ligne ~31 : « 3.0.0 carries **62 patch files**: 61 root-OBS patches
  and one nested obs-browser patch » → « **63 patch files**: 62 root-OBS
  patches and one nested obs-browser patch ».
- Ligne ~140 : « The inventory holds one entry per patch file — 62 entries
  for the 62 files in `patches/` » → « 63 entries for the 63 files ».

## 3. patches/README.md — compteurs et paragraphe

- Ligne ~3 : « Pulsar 3.0.0 carries **62 patches** » → « **63 patches** ».
- Ajouter apres le paragraphe du patch 0065 (section « Removing or
  replacing a patch ») :

```
Patch 0066 declares OBS_ENCODER_CAP_ROI on the two deprecated QSV v1
infos (obs_qsv11, obs_qsv11_soft). The six current QSV infos already
declare it upstream; v1 and v2 share the same create, encode and
MFX_EXTBUFF_ENCODER_ROI backend, so this only closes the v1 fallback.
No behaviour change without an active ROI.
```
