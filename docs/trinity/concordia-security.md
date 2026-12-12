# Media ingress review

Treat senders and media metadata as untrusted. Restrict listeners to
their intended interfaces. Bound connections, queue depth, assembly windows,
frame geometry, file retention and per-client statistics. Verify exact source
identity and discard incomplete frames. Keep credentials out of arguments
and diagnostics. Exercise malformed input, a stalled consumer, disk pressure
and source replacement before expanding the deployment boundary.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia-security.md)
