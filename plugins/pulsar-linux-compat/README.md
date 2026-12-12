# Linux media compatibility

The Linux build uses this module alongside stock OBS filters and V4L2.
Windows continues to use its own capture and device modules.

| Windows feature | Linux path | Qualification boundary |
|---|---|---|
| Voice denoising | Stock `noise_suppress_filter` or `pulsar_linux_denoise_filter` using RNNoise | Check real speech, latency and noise floors. No Maxine intensity control. |
| Virtual background | Stock `chroma_key_filter` or CPU `pulsar_linux_greenscreen_filter` | Requires a uniform physical backdrop. |
| Background blur | `pulsar_linux_background_blur_filter` using FFmpeg gblur on BGRA | Full-frame CPU blur. Subject segmentation requires separate composition. |
| Video denoise, automatic framing, eye contact | No equivalent in this module | Do not infer availability from installed FFmpeg filters. |
| Virtual camera | `virtualcam_output` through V4L2 | Requires a working v4l2loopback device. Test with an actual receiving application. |
| Program and Preview returns | `program_return_output` and `preview_return_output` | Named POSIX queues carry NV12 and extended metadata, including frame ID and timestamps. |

Read `OBSPulsarProgramReturnVideo` and `OBSPulsarPreviewReturnVideo`
through `video_queue_open_named`. Unix permissions protect access. See
[0069](../../patches-linux/README.md) for writer exclusion and recovery.

## Test

After the [Linux build](../../docs/linux-port/INSTALL.md), run

```bash
ctest --test-dir ../pulsar-build -R linux-compat-probe --output-on-failure
scripts/run-probes.sh
```

Check RNNoise with noise and a retained tone, frame variance after blur,
chromakey alpha, YUY2 packing, interprocess return transport and actual
module registration. The VM trial could not establish GPU filter behavior,
speech quality or virtual-camera startup with the kernel module.
