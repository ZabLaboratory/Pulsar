# IDR checks on Windows

1. Rebuild the patched core, modules and host together. Confirm the selected
   mode and native support. Keep the unmodified control recording.
2. Check 100 Takes per supported encoder and mode. Compare IDRs with the
   actual committed frame within ±1 frame, zero lost frames and decoded
   p95 at most 78 ms. Investigate codec differences over 10 ms.
3. For NVENC CBR reconfiguration verify the armed log, call duration below
   5 ms, post-Take PSNR over ten frames at least as good as the reference,
   IDR bitrate within maxrate and no loss over 0.5 dB for two-second Takes.
   Confirm no reconfiguration on CQP and x264. Record the actual preset and tune.
4. For patch 0066 exercise x264, NVENC H.264 and HEVC where supported.
   Require the SDK force-IDR flag to compile. Check rejection on missing
   callbacks and uninitialized encoders.
5. On a failed gate set the mode to `off`, clear the legacy alias, restart
   and verify baseline behavior. Preserve [separate results](../../phase4-validation/pc-pack/RESULTS-TEMPLATE.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase5/idr-unified/IDR-UNIFIED-PC-CHECKLIST.md)
