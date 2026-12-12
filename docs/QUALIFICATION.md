# Qualify a 1080p60 show

A pass belongs to a build, hardware configuration, workload and time window. Start with [release status](STATUS.md) and record what differs. Use an isolated installation, synthetic inputs and a local receiver before introducing real cameras or an approved ingest.

## Define the run

- Record archive and executable hashes, CPU, GPU, drivers, power settings, canvas, output, frame rate as a rational number, audio sample rate, codec, bitrate and keyframe settings. Include source sizes, effects, capture paths and destination count.
- For 1920 × 1080 at 60/1, each slot is 16.666… ms. At 48 kHz it spans 800 stereo sample pairs. A 105-second test requires 6,300 slots. Use the show clock and frame IDs to detect a missed deadline even when the average stays near 60.
- Define warm-up and measurement windows, recovery limits and the fallback before starting. Start the receiver early and keep it recording past the last expected frame. Record every unavailable sensor or skipped check.

## Check the full path

| Boundary | Evidence | Failure signal |
| --- | --- | --- |
| Source and mix | Input sequence, age, chosen frame, Studio tick and [cell journal](../trinity/cell/README.md) | Unexpected stale, repeated, absent or substituted input |
| Program | Scheduled and actual delivery time for each frame | Missing slot, over-budget delivery, underrun or cursor error |
| Encoder | Frame identity, timestamps, keyframe requests and packet sequence | Wrong source, missing switch, unexplained gap or growing backlog |
| Receiver | Decoded picture markers and continuous audio across the whole run | Gap, duplicate, freeze, missing channel or unobserved interval |
| Physical display | Independent capture of a visible time reference | No optical claim is possible with software counters alone |

Run the [Studio exercise](../trinity/studio/README.md#rehearse-a-show) to check wiring. Its small 30 fps clips test correctness. For qualification, use [Studio's 60 fps settings](../trinity/studio/README.md), the actual show manifest and the intended frame lead, queues and renderer priming. Require zero missing slots and deadline overruns for a strict cadence pass. Inspect every counter even on exit zero.

## Measure a Take

Use [probe-dual-lane.py](../scripts/probe-dual-lane.py) on a dedicated Windows machine. Read its `--help` first. Use a visible test window, a Full build, a fresh trace path and the correct build revision. Supply `PULSAR_TRACE_HMAC_KEY` privately as 64 lowercase hexadecimal characters for trace generation and verification. Keep the key out of source, reports and shell history.

Run x264 and NVENC in separate processes with `--takes 100`, `--trace`, `--capture-window`, `--cef-workload`, `--build-revision` and `--rtmp-receiver`. Each traced run adds 100 warm-up Takes. A trace and its producer sidecar belong to one run. Preserve both. In the example below, `$runDir` is an absolute private directory containing the two completed traces.

```powershell
python scripts/probe-take-latency.py --trace "$runDir/x264.jsonl" "$runDir/nvenc.jsonl" --output "$runDir/latency-report.json"
```

[The evaluator](../scripts/probe-take-latency.py) correlates accepted and committed commands with frame and packet observations. Read p50, p95 and p99 separately. Its limits include 50 ms for raw encoder input, 75 ms for DirectShow return and 15 ms from the encoder packet callback to the local receiver with clock uncertainty included. These are different intervals. None replaces the 60 fps frame deadline.

Use the [encoder pack](../scripts/encoder-validation/README.md) to compare keyframe alignment and measured quality. A forced IDR, a packet callback and an actual decoded scene change each answer a different question.

## Exercise failure and recovery

1. With [Twin](../trinity/twin/README.md), interrupt the active cell in rehearsal. Verify the promoted state, journal continuity and decoded content. Rejoin only after checking divergence.
2. Change a renderer or encoder and observe both receivers. Interrupt one receiver independently. Check audio gaps, resumption and duplicate publication. Rebuild a known interval from the same retained sources.
3. Repeat with the actual venue inputs and for the full planned duration. Measure resource growth, dropped frames, reconnects and thermal behavior.
4. For a high-availability claim, isolate the hosts, power and network paths. Exercise host loss, partition, restoration and authority transfer. Verify that only the intended publisher is active at every transition.

Report the exact window observed at each boundary, worst case, failed checks and remaining unknowns. Keep raw recordings and sensitive diagnostic data private.
