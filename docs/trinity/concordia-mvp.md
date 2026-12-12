# Source restart trial

The original CPU-only VM trial stored 180/180 frames, followed by
60/60 on another port under the same source ID. Epoch advanced from 0 to
1 and one transport-loss gap was recorded. No backpressure drops were
observed. Mean PTS steps were 33,335 and 33,339 microseconds. The two
sessions test identity and ordered timestamps, leaving long-term clock
discipline and multi-camera performance open.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia-mvp.md)
