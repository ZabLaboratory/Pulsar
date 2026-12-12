# Handoff checks

Test planned replacement, abrupt worker loss, late audio, a stale
standby and an incompatible codec header. Preserve decode order and
monotonic timestamps. Record generation, IDR age, replay, discarded
samples, silence duration and downstream reconnects. A stable socket
can still carry repeated video or silence. Verify each essence and the
receiver independently. See the [earlier alignment trial](max-egress-frameaccurate.md).

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/theseus-complet.md)
