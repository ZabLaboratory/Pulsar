# Store, cursors and admission

Separate a short switching ring from compressed ISO retention. Bound
memory and disk by quota, report evictions, reject unreadable payloads
and journal gaps. Exercise readers at different cursors including a slow
reader, a stale epoch and a seek outside the retained range. A producer
restart must preserve the identity of earlier media. The [multi-client
trial](max-egress-frameaccurate.md) tested workers sharing a timeline.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia-complet.md)
