# Pulsar issue 253 — Initial latency study

Six fixed-order series per codec ran 100 warm-up and 100 measured Cuts
on Windows with RTX 3070, 1080p60, WGC, CEF, DirectShow CPU returns,
local RTMP and H.264/AAC recording. These p95 values in milliseconds
refer to the selected candidate. The [decoded audit](issue-253-decoded-audit.md)
corrected the visible scene and first-change interpretation.

The equal-view optimization preserves activation counts for a pure root
swap. The clock correction retains nondecreasing observations rather than
dropping fast operations. Grouping GPU flushes produced no repeatable
benefit. NVENC reordering placed the selected packet zero, one or two
frames ahead in 21, 55 and 24 baseline Takes respectively.

## Historical p95 in milliseconds

| Series / codec | Raw | DirectShow | Encoded packet | Decoded candidate | Callback→RTMP |
|---|---:|---:|---:|---:|---:|
| Baseline / x264 | 34.13 | 33.09 | 40.96 | 62.51 | 12.42 |
| Baseline / NVENC | 35.85 | 41.00 | 69.86 | 133.00 | 13.46 |
| Optimized swap / x264 | 34.02 | 37.01 | 42.26 | 65.72 | 24.38 |
| Optimized swap / NVENC | 35.28 | 34.79 | 70.52 | 137.20 | 17.49 |
| Repeated baseline / x264 | 34.55 | 33.50 | 40.71 | 59.73 | 15.22 |
| Repeated baseline / NVENC | 35.40 | 36.40 | 69.12 | 135.53 | 11.92 |
| Grouped flush, rejected / x264 | 34.97 | 39.88 | 43.02 | 60.42 | 19.64 |
| Grouped flush, rejected / NVENC | 36.08 | 41.02 | 71.68 | 136.36 | 8.17 |
| Restored flush / x264 | 35.29 | 36.58 | 41.94 | 62.42 | 19.42 |
| Restored flush / NVENC | 37.73 | 31.67 | 71.99 | 137.92 | 13.52 |
| Final candidate, corrected clock / x264 | 34.45 | 30.87 | 42.30 | 61.60 | 19.02 |
| Final candidate, corrected clock / NVENC | 36.57 | 41.29 | 73.24 | 131.58 | 23.90 |

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/issue-253-latency-study.md)
