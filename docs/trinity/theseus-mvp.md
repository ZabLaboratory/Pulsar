# First publisher trial

The prototype used local RTMP H.264/AAC contributions and one
downstream session. It checked sequence headers and waited for an IDR.
When a worker vanished, freeze and silence covered the gap until a
compatible producer returned. Bound filler duration and mark the gap.
This test did not cover failure of the publisher itself.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/theseus-mvp.md)
