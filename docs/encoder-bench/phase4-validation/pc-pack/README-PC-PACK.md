# Windows encoder validation pack

Use an isolated working copy of the pack with PowerShell 5.1 or later.
The [driver](run-pc-validation.ps1) reads the integrated checkout. Set
`<repo>` to the source root and `<exe>` to pulsar.exe in an extracted full
package. Install Python with jsonschema and websockets for recording
checks. Python runs the test scripts only. Keep the output directory private.

~~~powershell
$run = @{ PulsarRepo = '<repo>'; PulsarExe = '<exe>'; Cycles = 100 }
foreach ($encoder in 'nvenc','x264') {
    ./run-pc-validation.ps1 -Phase Gop10 -Encoder $encoder @run
    ./run-pc-validation.ps1 -Phase IdrPatch62 -Encoder $encoder @run
}
./run-pc-validation.ps1 -Phase IdrReconfigure -Encoder nvenc @run
./run-pc-validation.ps1 -Phase Report
~~~

Each recording uses new runtime state and a private journal. The driver
checks the selected encoder, effective mode, request count, journal
integrity, decoded cuts, unique intents and AVC IDRs. Only patch62 with
at least 100 exact matches and no misses qualifies for an IDR alignment GO.
Timestamp gaps through the last cut fail the check. Later gaps receive a
separate cadence REVIEW in the report. Investigate these before live use. Gop10 measures
the control with requests disabled. Reconfigure remains pending for review
of observed offsets. A failed rerun replaces the previous verdict.
The standalone keyframe reader only checks ffprobe flags.

The All phase runs the offline prerequisites, AV1 sample, matrix and report. Builds
invokes the full Windows build separately. ROI phases start an interactive
session and require one external sender at a time. Latency prints the
operator protocol. Neither guided procedure awards automatic acceptance.
Run scripts/test-pc-pack.ps1 from the checkout to test both reporting and
measurement with synthetic footage.

## Prepare a comparable source

Use the lossless v2 corpus, 1280×720 at 30 fps for 900 frames, with Takes
at 300 and 600. Verify `corpus_lossless.mkv` SHA-256
`c6d510010f3b3c5af71649f91463c29197ea0417c620ab89cb95932e015af7df`.
The obsolete ten-second fixture is incompatible. Check FFmpeg, ffprobe,
VMAF support, the selected model and GPU driver. Verify model option
syntax against the installed filter before running [quality analysis](measure_quality.ps1).

```powershell
.\run-pc-validation.ps1 -Phase Prereqs
.\run-pc-validation.ps1 -Phase Matrix
```

## Record independent verdicts

1. Check the baseline and matrix. Save bitrate, text/background PSNR,
   VMAF and frame counts. Distinguish unsupported hardware from failures.
2. Build the actual Windows stack. Exercise `Gop10`, `IdrReconfigure` and
   `IdrPatch62` separately. See the [IDR checklist](../../phase5/idr-unified/IDR-UNIFIED-PC-CHECKLIST.md)
   and [keyframe comparison](probe_keyframes.ps1).
3. Exercise `RoiSolar` and `RoiPrism` in separate sessions. Check sender
   identity, geometry, heartbeat, expiry and recovery after respawn.
4. For latency use the [measurement protocol](../../../runbooks/probe-take-latency.md)
   and [NVENC study](../../../issue-253-nvenc-chain-study.md). Run 1080p60,
   loopback RTMP, software decode, 100 warm-up and 100 measured Takes per
   process. Record CPU in three ten-second windows, GPU load and encode stage.
   Treat zero-copy as a measurement question. No activation switch is implied.
5. Keep `logs/verdicts.json` with private run data. Complete the [results template](RESULTS-TEMPLATE.md).
   A process exit code or guided prompt cannot demonstrate an observed result.
   Check the [live gates](../../GO-LIVE-15-JANVIER.md) separately.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase4-validation/pc-pack/README-PC-PACK.md)
