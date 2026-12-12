# Pulsar Continuum module

`src/plugin-main.cpp` subscribes to libobs and frontend events when a
journal destination is configured. The default installation is idle.
The Pulsar build includes this module with `PULSAR_BUILD_TRINITY=ON`.

| Environment variable | Effect |
| --- | --- |
| `PULSAR_CONTINUUM_JOURNAL` | Open one private writable journal per worker on Windows or POSIX. Create its parent directory first. |
| `PULSAR_CONTINUUM_SOCKET` | Connect to the POSIX writer at this Unix socket path. |
| `PULSAR_CONTINUUM_TOKEN` | Optional socket token matching the writer setting. |

Choose one destination. Setting both disables capture with an error.
Use distinct paths for workers. In direct mode a background thread drains
a queue of up to 4,096 entries. A full queue drops events. Check the
`enqueued`, `acked` and `dropped` counters on shutdown. Inspect
discontinuities after a restart or writer failure. A forced exit can lose
queued events. Archive and verify closed journals before retention.

The frontend Take records the observed Program change. The separate
`pulsar_take_committed` signal records a `kind=take_committed` marker
with the vendor command, intent, scene, frame and presentation time.
A replayed request must not add another commit. A scene change can
also occur outside the command path, so count commits by intent.

See the [journal guide](../../trinity/continuum/README.md) for readback
and [integration rehearsal](../../trinity/README.md) for two workers.
The Windows probe checks both journals. The Take probe checks the vendor
response and its relationship to the recorded image.
