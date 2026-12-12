# January 15, 2027 live qualification

The original plan targeted a Twitch broadcast. Keep the known two-second
GOP profile while any required evidence is missing. This checklist conveys
no approval to publish or modify a live destination.

1. Identify the actual executable and encoder. Record the workload, bitrate,
   device, driver and output settings. Obtain a local recording and a clean
   baseline. Run the [Windows protocol](phase4-validation/pc-pack/README-PC-PACK.md).
2. For a ten-second GOP, require at least ten minutes on the intended
   authorized test ingest with zero warnings and zero drops. Otherwise
   restore two seconds and repeat the baseline.
3. For forced IDR, require 100 measured Takes per mode and supported codec,
   alignment within one frame, zero dropped frames and decoded p95 of at
   most 78 ms. Disable the dispatcher on failure.
4. Test hints on a real scene with only one sender. Inspect visible text,
   background quality and bitrate. Disable the sender and optional map on
   regression. Verify the baseline again after restart.
5. Keep zero-copy changes and software AV1 outside this decision. Record
   unresolved criteria as unverified. A local RTMP run cannot substitute
   for the target platform.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/GO-LIVE-15-JANVIER.md)
