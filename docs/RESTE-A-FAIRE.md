# Release and live qualification

## What the historical measurements establish

The Windows Program display work (#307) recorded 4,320 presentations and
4,320 DXGI refreshes in each of two 30-second runs at 144 Hz. Reported
p95 latency was 69.5 ms in bursts and 59.0 ms under continuous load.
The [harness](../tests/program-display-144/README.md) measures local RGB.
This leaves panel scanout, NV12 returns, Prism playback and encoded ingest
unverified. The [Linux rebase](encoder-bench/REBASE-LINUX-2026-12-11.md)
and [Trinity experiment](trinity/max-integration.md) have separate scopes.

## Before changing a live profile

- **R-01, R-02, R-05** — The Windows IDR and QSV ports need target builds,
  100 Takes per mode, real-scene ROI with one sender, Windows VMAF and
  independent ingest observation. Use the [validation pack](encoder-bench/phase4-validation/pc-pack/README-PC-PACK.md)
  and [go-live criteria](encoder-bench/GO-LIVE-15-JANVIER.md). Keep a
  two-second GOP, IDR dispatch off and the optional ROI map off pending results.
- **R-03** — Verify release assets, package availability and the host's
  extracted executable independently. This source revision is unpublished.
- **R-04** — The publishing process owns destination credentials. Keep them
  outside worker arguments and public logs. No identity service deployment
  forms part of the local build.
- **R-06, R-07** — GOP and IDR dispatch share one decision per Take. A
  successful Linux x264 run does not qualify hardware encoding or a platform.
- **R-08, R-09** — Revisit AQ mode 3 only with new real-content evidence.
  Check the installed libvmaf filter's model syntax before a quality run.
- **R-10, R-11** — Software AV1 belongs to offline trials. Keep H.264
  fallback and require a compatible hardware encoder before testing AV1
  live. The original RTX 3070 test target cannot exercise NVENC AV1.

For cross-product work, check the [authority rules](architecture/switch-authority.md)
and [engineering backlog](WORK-ITEMS.md). Record the exact executable, profile,
hardware, date and test duration with each new result.
