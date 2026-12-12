# One keyframe decision per Take

Select `PULSAR_TAKE_IDR_MODE` at startup. The default `off` leaves normal
encoding in place. `patch62` selects the optional libobs API now supplied
by patch 0066. `reconfigure` selects the NVENC workaround. An explicit mode
takes precedence over `PULSAR_TAKE_IDR_RECONFIGURE=1`. Unknown values fall
back to off. Never install a second Take hook.

Check the [frontend](../../../../plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp)
and [native inventory](../../../LIBOBS-CHANGES.md#platform-extensions).
Cold, unsupported or absent encoders must fail safely. A successful request
alone cannot establish keyframe timing. Run the [Windows checklist](IDR-UNIFIED-PC-CHECKLIST.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase5/idr-unified/IDR-UNIFIED-2026-12-09.md)
