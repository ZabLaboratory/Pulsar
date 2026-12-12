# Encoder qualification record

Record UTC date, operator, build hashes, branch, OS, CPU, GPU, drivers,
FFmpeg and VMAF versions, model hash, corpus hash and actual video settings.
Use one row per codec, mode and repetition. Keep credentials and raw logs private.

| Trial | Expected observation | Measured result and evidence | Verdict |
|---|---|---|---|
| Baseline and matrix | Matching frame counts, bitrate, VMAF, regional PSNR | | Pending |
| GOP | Observed keyframe intervals and fallback | | Pending |
| IDR | Matched Takes, offsets, drops, post-cut quality | | Pending |
| ROI | Sender, regions, freshness, text and background deltas | | Pending |
| Latency | Warm-up and measured counts, p50/p95/p99 by boundary | | Pending |
| Load | CPU, GPU, encode stage, memory and soak duration | | Pending |
| Ingest | Destination, duration, warnings, disconnects, drops | | Pending |
| Rollback | Reverted flags, restart and restored baseline | | Pending |

List skipped scenarios, blockers, selected profile and decision owner.
Attach a reviewed summary and private evidence references. Apply the
[validation protocol](README-PC-PACK.md) before assigning a pass.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase4-validation/pc-pack/RESULTS-TEMPLATE.md)
