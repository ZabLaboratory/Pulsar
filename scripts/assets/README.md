# Synthetic transition clip

[stinger-demo.webm](stinger-demo.webm) is a 1280 × 720 VP9 clip with alpha at 30 fps. A synthetic wipe covers the frame at 300 ms and clears it by 600 ms. The [manifest](stinger-demo.manifest.json) pins the distributed bytes. Pulsar has no default artwork.

Run `pwsh -File scripts/assets/generate-stinger-demo.ps1` from the repository root to verify the clip. Use `-Repin` only when deliberately replacing both the clip and its manifest. This uses FFmpeg's synthetic filters and libvpx. A fresh encode can produce different bytes.

To try the clip, select its absolute local path through the [media transition API](../../docs/contracts/configurable-transitions.md). Wait for readiness and verify the covered frame in a recording. Keep path selection under host control.
