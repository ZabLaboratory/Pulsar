# Source identity and time

A camera keeps a stable `source_id` across ports and worker restarts.
Start a new `epoch` after a format change or irreconcilable discontinuity.
A source reference describes its clock domain, format hash, essences,
transport, redundant legs, admission state and health. Address a sample
by source, epoch and media time. Record sequence, duration, discontinuity
and payload location separately.

An asynchronous source needs a measured relation to show time. Expose jitter,
drift, age and lock state. Preserve repeated, dropped or unavailable samples
as explicit outcomes. A cursor can identify a missing sample without making
its pixels recoverable.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia.md)
