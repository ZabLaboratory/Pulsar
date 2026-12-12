# Evaluate a ten-second GOP

Set `PULSAR_VIDEO_KEYINT_SEC=10` before spawning a dedicated process.
Leave bitrate, profile, encoder, preset and rate control fixed. Check
the actual interval in the log and bitstream. At 60 fps a ten-second
interval is 600 frames. Scene cuts can insert earlier keyframes. This
setting does not request an IDR on every Take.

Remove the override or reset it to 2 and restart to roll back. Confirm
the interval and compare the [ingest criteria](../../GO-LIVE-15-JANVIER.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase3/gop10/GOP10-ACTIVATION.md)
