# Linux filters and video outputs

[plugin-main.c](src/plugin-main.c) registers the Linux filters and outputs.
[linux-compat-core.c](src/linux-compat-core.c) implements the underlying
processing. After the [Linux build](../../docs/linux-port/INSTALL.md),
inspect the worker's filter and output registrations.

| Registration | What to check |
|---|---|
| `pulsar_linux_denoise_filter` | RNNoise audio. The compatibility noise-reduction setting has no effect on RNNoise. Check intelligibility on representative speech. |
| `pulsar_linux_background_blur_filter` | FFmpeg CPU blur of the whole BGRA frame. Subject isolation requires separate composition. |
| `pulsar_linux_greenscreen_filter` | CPU chroma key. Test edges and alpha with the actual backdrop. |
| `virtualcam_output` | V4L2 output. A working loopback device and receiving application are required. |
| `program_return_output` and `preview_return_output` | Named POSIX queues with NV12 frames, identity and timing metadata. |

The module supplies no NVIDIA video denoising, automatic framing or
eye-contact correction. Use the actual registered capabilities when
choosing controls.

## Read the correct return

The default names are `OBSPulsarProgramReturnVideo` and
`OBSPulsarPreviewReturnVideo`. Check any `queue_name` override before
opening the matching queue with `video_queue_open_named`. Inspect the
frame ID, timestamps and visible content independently on both lanes.
See the [Linux queue patch](../../patches-linux/README.md) for writer
exclusion and recovery.

The [compatibility probe](../../tests/linux-compat-probe/) and
[Linux probe runner](../../scripts/run-probes.sh) cover different layers.
Check registration, frame conversion, interprocess transfer and device
playback separately. A software renderer cannot establish GPU behavior.
