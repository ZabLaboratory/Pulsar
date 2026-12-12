# Checking QSV ROI support

Inspect copy and texture variants across old and new encoder registrations.
Check `OBS_ENCODER_CAP_ROI` before sending regions, then compare baseline
and hinted encodes on Intel hardware. Verify accepted rectangles, text
quality, background quality, bitrate and driver behavior. An advertised
capability cannot establish a quality gain. See [QSV v1](../../phase5/qsv-v1/QSV-V1-PHASE5-2026-12-09.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase3/roi-qsv/ROI-QSV-CAP-2026-12-09.md)
