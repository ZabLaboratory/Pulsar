# Software clock and RTP experiments

The [Go tools](../../trinity/concordia/README.md) operate a private virtual clock. The ST 2110 receiver uses a four-frame window with an 8 MiB frame limit. Its wall-clock wrap recovery is independent of the PTP process and reports no hardware lock.

The historical design bounded frame assemblies, filtered SSRC and
checked interval coverage before accepting a complete image. PTP ingestion
requires validated message sizes, bounded offsets and rate-limited delay
requests. Exercise reorder, duplicate segments, incomplete frames and
clock loss. A software receiver trial leaves NIC timestamping, ST 2059-2,
ST 2022-7, NMOS and ST 2110 audio and ancillary integration unqualified.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/concordia-ptp2110-soft.md)
