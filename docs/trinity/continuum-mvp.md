# Journal integrity

Use one ordered writer per journal. Persist a sequence number and
previous hash. Verify the chain before reconstructing pending decisions
and committed output state. Exercise partial writes, duplicate intents,
corruption and restart at the last coherent commit. A hash chain alone
provides neither encryption nor independent authentication of its origin.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/continuum-mvp.md)
