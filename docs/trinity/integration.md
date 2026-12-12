# End-to-end integration plan

Capture a timestamped source into Concordia. Feed a primary worker
and a warm standby. Record Orion intent and actual engine observations in
Continuum. Compare source cursors, Program frame and the packet observed
after Theseus. Keep local worker identities separate from the publishing key.

First test a planned change with matching headers. Then interrupt the active
worker and the source separately. Check session count, monotonic timestamps,
decoded content, A/V gaps, filler and journal recovery. Reject missing or
ambiguous correlations. Keep credentials out of public evidence. See the
[historical VM result](max-integration.md) for a bounded comparison.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/integration.md)
