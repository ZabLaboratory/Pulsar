# Patch 0065 — entrees de documentation pretes a coller

Appliquer quand le patch entre dans `patches/` (pas dans cette branche
de recherche : les fichiers de travail restent sous
`docs/encoder-bench/phase3/patch62/`).

## 1. docs/LIBOBS-CHANGES.md — ajouter a la fin de l'inventaire (§ Complete patch inventory, apres l'entree 0064)

```
### 0065-feat-libobs-encoder-request-keyframe

[Source patch](../patches/0065-feat-libobs-encoder-request-keyframe.patch)

Adds the public libobs API `obs_encoder_request_keyframe()` and the
optional `request_keyframe` callback, appended at the end of
`struct obs_encoder_info` (after `get_priming_samples`). A caller
(Pulsar Take) requests an IDR on the next encoded frame; x264 answers
with `pic.b_keyframe = 1` and NVENC with `NV_ENC_PIC_FLAG_FORCEIDR`
in `nvenc_encode_base`, the single funnel for the texture (D3D11/OpenGL)
and soft (CUDA) paths, so all six NVENC infos (H.264/HEVC/AV1 x
tex/soft) are covered. The flag lives in each plugin (`struct obs_x264`,
`struct nvenc_data`), is set on the caller thread and consumed exactly
once on the encoder thread (`volatile bool` + `os_atomic_*`, the idiom
of `obs-encoder.c`). No new capability bit: a NULL callback means
unsupported and the dispatch returns false (QSV/AMF in v1), so the Take
never blocks on the encoder. No bitrate side effect, no reconfigure,
no stream cut, no `resetEncoder`.

There is no per-frame keyframe request in libobs before this patch
(verified: 0 occurrences in the fork at pin `bd73b922` and in upstream
OBS 32.2.2; NVENC `forceIDR` exists only in the reconfigure path).
A `request_keyframe` callback existed in OBS in 2014 and was removed;
this is a new API, not a backport. Naming follows the OBS style (no
Pulsar prefix) so it can converge upstream one day.

ABI: `REGISTER_OBS_DEF` (`obs-module.c`) copies at most the registered
size and rejects a larger struct with an error log, so modules built
against the older struct keep working (their copy is zero-filled past
their size, `request_keyframe` reads NULL) and a module built against
the patched header cannot silently overrun a stock libobs. Do not mix
a stock `obs.dll` with modules built against the patched header beyond
this rule: the patched libobs is the only supported combination.

Affected files: `libobs/obs-encoder.h`, `libobs/obs.h`,
`libobs/obs-encoder.c`, `plugins/obs-x264/obs-x264.c`,
`plugins/obs-nvenc/nvenc-internal.h`, `plugins/obs-nvenc/nvenc.c`.
The stub hook (`plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp`,
`OnDualLaneCutCommitted`) calls the API on the setup-owned video
encoder at each committed Take; it is not part of this patch file and
lives in the research branch until the fork is rebuilt.

Validation at authoring (Linux VM, no GPU, no MSVC): the patch applies
cleanly (`git apply --check`, `git am`) to the pin-exact fork sources;
static verifier `docs/encoder-bench/phase3/patch62/check_patch62.py`
30/30 on the patched tree, 32/32 on pristine (negative control); C
harness `patch62-harness.c` 11/11 (consume-once, flush, coalescing,
NULL dispatch, 200k concurrent set/consume). Windows MSVC build of
the full fork + live Take test (100 Takes, keyframes vs frameId ±1,
Take p95 ≤ 78 ms) still required before any live use.
```

## 2. docs/LIBOBS-CHANGES.md — compteurs a mettre a jour

- Ligne ~31 : « 3.0.0 carries **61 patch files**: 60 root-OBS patches
  and one nested obs-browser patch » → « **62 patch files**: 61 root-OBS
  patches and one nested obs-browser patch ».
- Ligne ~140 : « The inventory holds one entry per patch file — 61 entries
  for the 61 files in `patches/` » → « 62 entries for the 62 files ».

## 3. patches/README.md — compteurs et paragraphe

- Ligne ~3 : « Pulsar 3.0.0 carries **61 patches** » → « **62 patches** ».
- Ajouter apres le paragraphe du patch 0064 (section « Removing or
  replacing a patch ») :

```
Patch 0065 adds obs_encoder_request_keyframe(), a new optional encoder
callback for a forced IDR on the next encoded frame, wired to x264
(pic.b_keyframe) and NVENC (NV_ENC_PIC_FLAG_FORCEIDR, all six infos).
QSV/AMF return false in v1. The callback is appended at the end of
struct obs_encoder_info, so stock modules keep registering safely.
The stub hook that calls it at each Take lives in the research branch
until the fork is rebuilt.
```
