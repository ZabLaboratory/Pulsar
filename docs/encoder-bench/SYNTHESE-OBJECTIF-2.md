# Choosing an encoder experiment

Start with a two-second GOP, `PULSAR_TAKE_IDR_MODE=off` and no default
region map. Keep an unchanged control recording for each trial. Change one
factor at a time and match the actual build, device, rate control, cadence,
corpus, color conversion and decoder.

| Goal | Trial | Evidence to collect |
|---|---|---|
| Reduce keyframe overhead | [Long GOP](phase3/gop10/GOP10-ACTIVATION.md) | Observe the actual keyframe schedule and ingest health. |
| Align a Cut with an IDR | [Dispatcher](phase5/idr-unified/IDR-UNIFIED-2026-12-09.md) | Match frame IDs, packet timestamps, drops and decoded content. |
| Preserve text | [Solar hints](phase3/roi-solar/SOLAR-EMITTER-INTERFACE.md) or [Prism](phase3/roi-prism/PC-WINDOWS-CHECKLIST-ROI-PRISM.md) | One Program sender at a time. Compare text and background independently. |
| Qualify QSV | [QSV ROI](phase5/qsv-v1/QSV-V1-PHASE5-2026-12-09.md) | Test the actual Intel hardware. |
| Decide whether to deploy | [PC pack](phase4-validation/pc-pack/README-PC-PACK.md) and [live gates](GO-LIVE-15-JANVIER.md) | Verify the selected binary, workload and intended destination. |

## Historical results and decisions

The Linux x264 counter trial saved about 9.1% with a longer GOP. On the
30-second real-content corpus, scene detection matched forced cuts for the
hard transitions tested. This does not guarantee detection of every Take.
Combined ROI gained 8.84 dB on text at −0.1% bitrate and text-only gained
4.31 dB at +0.03% in the reported comparison. Reproduce the masks, reference
and rate control before comparing another encoder.

AQ mode 3 lost 2.08–2.86 dB on text in all ten real-content pairs despite
an earlier synthetic gain. A 4000k VBV reserve showed no useful effect.
The medium preset saved only 1.3% at 13.8 fps. Keep these out of the live
profile. Encoder recreation at Take breaks output continuity.

The AV1 software work targeted VOD. The libaom screen-content trial used
lag 25 and CRF 32. V2 recorded 199 kbps, 53.23 dB text and 99.58 VMAF.
V3 needed 1,885.6 kbps. Do not mix corpora. The original RTX 3070 test
host cannot validate hardware AV1 encoding.

See the [Linux rebase](REBASE-LINUX-2026-12-11.md) and [combined changes](phase7/ch2-fusion-finale.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/SYNTHESE-OBJECTIF-2.md)
