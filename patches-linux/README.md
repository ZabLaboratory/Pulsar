# Apply the Linux OBS patches

[build-linux-fork.sh](../scripts/build-linux-fork.sh) pins a separate OBS
checkout and applies **34 files** with `git apply`. It resets and cleans
the build copy and the nested browser. Use a disposable fork directory
and follow the [Linux installation guide](../docs/linux-port/INSTALL.md).
Check that any reused `patches-lf` directory matches the current sources.

## Review the selection

The [complete inventory](../docs/LIBOBS-CHANGES.md) lists the exact paths
and effects. The script selects 23 shared files from [patches](../patches/README.md)
and 11 from this directory. The nested browser patch goes first. The remaining
changes target the OBS root in script order.

| Linux file | Position and purpose |
|---|---|
| [0009](0009-libobs.patch) | Introduce the frame-boundary view swap before the video changes. |
| [0017](0017-libobs.patch) | Register and remove borrowed frame callbacks before stage accounting. |
| [0019](0019-libobs.patch) | Pipeline readback without the Windows DirectShow implementation. |
| [0050](0050-libobs.patch) | Propagate content timestamps separately from output cadence. |
| [0056 fixup](0056-linux-unused-var-fixup.patch) | Guard Windows-only variables after the shared adapter check. |
| [0066](0066-feat-libobs-encoder-request-keyframe.patch) and [0067](0067-fix-obs-qsv11-roi-cap-v1.patch) | Use these Linux copies for optional keyframe requests and QSV region support. |
| [0068](0068-linux-opengl-program-present-diagnostics.patch) | Inspect EGL submissions and `PULSAR_EGL_SWAP_INTERVAL`. Values are 0 by default or 1. Compositor and scanout timing need independent observation. |
| [0069](0069-linux-shared-memory-queue-posix.patch) | Supply POSIX queues with writer exclusion and recovery. Check live-writer exclusion, abrupt exit and reattachment. |
| [0070](0070-linux-ffmpeg-vaapi-roi.patch) | Feed FFmpeg region side data to VAAPI H.264 and HEVC. Check the actual driver and encoded result. |
| [0071](0071-linux-audio-render-lock-decoupling.patch) | Snapshot references under lock and render outside the contested locks. Test concurrent scene changes, source removal, audio continuity and teardown. |

## Decide whether to proceed

Read `patches-apply.log` and inspect the first `rc=1`. The script refuses
to build unless all 34 applications report `rc=0`. When changing the
selection, update the expected count and review dependency order.
After compilation, check the [compatibility module](../plugins/pulsar-linux-compat/README.md)
and measure audio and video on the actual rendering backend.
