# Replay, ISO and retention

The historical v2 design length-prefixes fields to remove delimiter
ambiguity. Link ISO ranges to source IDs and media time. Replay a verified
prefix into an isolated consumer and compare state against the expected
output. Preserve a checkpoint and chain boundary before compaction.
Report unavailable media explicitly. A successful state replay cannot
establish frame-identical rendering or authorize live output.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/continuum-complet.md)
