# Prism ROI validation on Windows

Disable the Solar sender. Check the Prism build's `PRISM_SCENE_HINTS_EMIT`
support, then inspect `GetVideoSettings`, Program dimensions and instance ID.
Use x264 and NVENC H.264 at 2500k CBR for 60 seconds with at least two Takes.
Log hints, applied regions, rejections, expiration, text quality and bitrate.
Repeat after changing the child instance. Remove the opt-in and restart Prism
to verify rollback. See [sender differences](SOLAR-VS-PRISM-2026-12-09.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase3/roi-prism/PC-WINDOWS-CHECKLIST-ROI-PRISM.md)
