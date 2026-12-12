# Publication across worker replacement

The [Go publisher](../../trinity/theseus/README.md) keeps one standby GOP bounded by 10 seconds, 32 MiB or 8,192 packets. A stalled video clock or disconnect can promote a compatible standby. Silence and repeated IDRs can preserve timestamps while content is missing. Inspect `generation_committed`, `failover`, `filler_started` and `theseus_stats` independently.

The publisher owns the downstream connection and credential.
Workers send media using local ingest identities. Warm the candidate
against the same input timeline and committed show state. Compare H.264
SPS/PPS, AAC AudioSpecificConfig, resolution, cadence and DTS/PTS.
Buffer privately, wait for a compatible IDR and audio boundary, then
switch generations. Keep the old worker until the candidate is admitted.

A publisher failure, downstream outage or incompatible stream can break
continuity. Verify platform reception, decoded pixels and VOD separately.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/theseus.md)
