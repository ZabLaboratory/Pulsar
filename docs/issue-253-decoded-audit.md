# Pulsar issue 253 — First changed content audit

A selected packet can represent a later picture under B-frame reordering.
Require the expected marker and the preceding old marker. Keep content
time separate from cadence PTS. The corrected layout exposes WGC and CEF
above the color sources. Compare only equivalent workloads.

The corrected NVENC candidate p95 was 144.66–146.29 ms while first changed
content appeared at 74.95–75.07 ms. This changes the metric, without speeding
up the encoder. Callback-to-receiver exceeded 15 ms in 11 of 12 series.
Polling alone gave no reproducible x264 improvement. See the [subsequent
native result](issue-253-native-optimized.md).

## Historical p95 in milliseconds

| Codec / mode | Raw p95 ms | DirectShow p95 ms | First decoded marker p95 ms |
|---|---:|---:|---:|
| x264 corrected baseline | 33.76–35.16 | 46.20–51.17 | 61.56–63.47 |
| x264 current readback + polling | 22.26–23.00 | 27.02–27.24 | 34.89–35.01 |
| x264 polling only | 34.57–34.95 | 38.25–54.86 | 59.68–74.58 |
| NVENC corrected baseline | 21.19–21.78 | 26.36–38.66 | 74.95–75.07 |
| NVENC current readback + polling | 24.12–25.11 | 28.04–28.69 | 75.57–77.02 |
| NVENC polling only | 21.27–22.65 | 25.38–26.49 | 75.12–75.69 |

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/issue-253-decoded-audit.md)
