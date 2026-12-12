# Historical VM integration — December 11, 2026

The earlier implementation reported 52/52 Concordia checks, 29/29
Theseus checks and one Continuum CTest. A 320×180 run lasted 1,852 seconds
with eight active-worker terminations and three five-second source pauses.
The receiver saw one session, maximum gaps of 34 ms video and 22 ms audio,
zero silence filler frames and mean volume of −24.5 dB. The journal verified
31 events. All 15 scenario checks passed. The VM degraded at 640×360.

The separate Linux suite recorded 13/14 before correcting the library search
path for the presentation probe. The isolated rerun passed twice. These are
historical prototype results. Repeat them against the local native binaries,
target GPU, actual media sources and intended downstream platform.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/max-integration.md)
