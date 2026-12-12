# Historical alignment algorithm

The [current Go relay](../../trinity/theseus/README.md) uses its own audio-gap policy. Its isolation threshold is two seconds or a bounded timestamp gap. The historical 500 ms experiment below does not define the native default.

A shared egress fed multiple clients. The prototype correlated recent
standby arrivals against the active timeline over one second. It replayed
video from an IDR with monotonic timestamps and dropped already-heard audio.
Independent audio offsets addressed observed skew up to three seconds.
When correlation failed, the recorded fallback resumed at the last timestamp
plus 33 ms. A stale audio packet did not invalidate the entire video GOP.

The experiment waited 500 ms before filling an audio gap because ordinary
arrival bursts had triggered false positives at 150 ms. One AAC frame at
48 kHz spans 1,024 samples or about 21.33 ms. Replaying a GOP can repeat
visible content even with continuous timestamps. Measure that repetition.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/max-egress-frameaccurate.md)
