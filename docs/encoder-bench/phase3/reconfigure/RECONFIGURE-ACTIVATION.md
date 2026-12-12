# Evaluate NVENC reconfiguration

Use `PULSAR_TAKE_IDR_MODE=reconfigure` at startup on a test instance
with NVENC CBR. Confirm the selected route from the engine log and
inspect actual keyframes on both ordinary and closely spaced Takes.
The historical `PULSAR_TAKE_IDR_RECONFIGURE=1` alias applies only when
the mode variable is absent. Remove the alias and set the mode to `off`
before a fresh spawn to roll back. Apply the [full checklist](../../phase5/idr-unified/IDR-UNIFIED-PC-CHECKLIST.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase3/reconfigure/RECONFIGURE-ACTIVATION.md)
