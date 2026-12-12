# Pulsar issue 253 — NVENC packet and decoder study

The Ryzen 7 3800X and RTX 3070 trial used 1080p60, visible WGC and CEF,
Program audio, recording and RTMP loopback. Run 100 warm-up and 100
measured Takes per process. Follow the [probe commands](runbooks/probe-take-latency.md).
Preserve executable and script hashes independently. The initial metadata
probe predates the NVDEC option.

`PULSAR_NVENC_READY_DRAIN=0` remains the default. The optional
`get_pending_packet` callback drains at most 64 ready packets on the
existing thread after success. No drain follows NEED_MORE_INPUT. Preserve
PTS/DTS, B-frames, pool size and quality. Rebuild modules and core together.
The software reference beat `--rtmp-decoder nvdec-lowdelay` here. No
reproducible first-picture gain justified promoting the drain. Zero-copy
requires its own texture ownership and synchronization proof.

## Historical p95 in milliseconds

| Mode | Raw p95 ms | Selected packet p95 ms | First decoded marker p95 ms |
|---|---:|---:|---:|
| Software, drain off, pass 1 | 22.62 | 69.90 | 74.98 |
| Software, drain off, pass 2 | 21.71 | 69.73 | 72.93 |
| Software, drain on, initial metadata probe | 22.62 | 71.31 | 77.97 |
| Software, drain on, current probe | 22.05 | 71.39 | 74.29 |
| Software, drain on, current probe, pass 2 | 24.15 | 72.31 | 77.48 |
| NVDEC, drain off | 22.57 | 71.96 | 162.69 |
| NVDEC, drain on | 21.27 | 70.20 | 153.41 |

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/issue-253-nvenc-chain-study.md)
