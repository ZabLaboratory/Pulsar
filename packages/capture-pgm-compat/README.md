# @clodocapeo/capture-pgm-compat

This private workspace package checks whether a browser source produces
moving pictures in a local Program recording. It exercises three local URLs. The animated
page should pass both image checks. The missing page returns HTTP 404 and
serves as the black control. Verify that the captured result is flat on
the target build. A frozen page keeps contrast but loses motion.

## Choose a test

Prepare the [workspace](../../docs/DEVELOPMENT.md) with Node 18+, npm,
`ffmpeg` and `ffprobe` on PATH. Run the following from the repository root
with `PULSAR_LIVE_CAPTURE_COMPAT` unset to test generated media.

```powershell
npm run build
npm test -w @clodocapeo/capture-pgm-compat
```

For the additional [live test](tests/live-capture-compat.test.ts), use a
dedicated PowerShell session on Windows x64 with the verified
[Full runtime](../pulsar-bundle-full/README.md). The path must contain
`bin/64bit/pulsar.exe`. The test reads the path and passes it to `spawn`.

```powershell
$env:PULSAR_BUNDLE_FULL_BINARIES_PATH = 'C:\Broadcast\Pulsar\5.0.0\full'
$env:PULSAR_LIVE_CAPTURE_COMPAT = '1'
npm test -w @clodocapeo/capture-pgm-compat
```

Confirm the live test ran. Without the opt-in it appears as skipped.
The [session](src/live-capture-session.ts) serves local pages, creates
a `browser_source` on `Default` at 320×240 and updates its URL. The test
waits 1.5 seconds per page and records three seconds per scenario. Vitest
removes its temporary recording directory after the test. For retained
media call `runLiveCaptureSession({ pulsarBinariesPath, recordingDirectory })`
with a fresh caller-owned directory and analyze each returned path with
`measureFrameHealth`.

## Read the checks

| Signal | Comparison |
| --- | --- |
| `spatialStddevAvg` | Contrast of animated frames against black frames. |
| `temporalDiffAvg` | Motion in animated frames against both black and frozen frames. |
| `PGM_EXTRACTOR` | The [correlator](../pgm-correlator/README.md) must detect visual changes on the animated page and zero on each static page. |

The [thresholds](src/threshold.ts) come from each run. The live test also
requires material separation on both axes with a default factor of ten.
If a check fails, inspect the decoded frames, page load and encoder noise
before interpreting the thresholds. A legitimately still production scene
can have little motion. These controlled tests establish neither scene
identity nor remote delivery.
