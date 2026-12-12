# NVENC reconfiguration experiment

The experiment used a bitrate update to provoke a keyframe while
keeping the active encoder attached. Its dependencies on encoder family,
rate control, driver and timing make the observed bitstream essential.
Test CQP and x264 as negative controls. Check the [current selector](RECONFIGURE-ACTIVATION.md)
before reading the original prototype. Do not stack hooks.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase3/reconfigure/PHASE3-RECONFIGURE-2026-12-09.md)
