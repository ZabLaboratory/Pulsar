# Pulsar Continuum module

`src/plugin-main.cpp` subscribes to libobs and frontend events when a
journal destination is configured. The default installation is idle.
The Pulsar build includes this module with `PULSAR_BUILD_TRINITY=ON`.

| Environment variable | Effect |
| --- | --- |
| `PULSAR_STUDIO_PIPE` | Register the Windows-only `pulsar_studio` asynchronous video and audio input. Use a fresh private ID per renderer. |
| `PULSAR_CONTINUUM_JOURNAL` | Open one private writable journal per worker on Windows or POSIX. Create its parent directory first. |
| `PULSAR_CONTINUUM_SOCKET` | Connect to the POSIX writer at this Unix socket path. |
| `PULSAR_CONTINUUM_TOKEN` | Optional socket token matching the writer setting. |

The optional input in `src/studio-input.cpp` operates independently of
journal capture. It accepts a bounded, ordered Program stream from
[Studio](../../trinity/studio/README.md) on a local Windows named pipe.
Each PSV5 header contains the four-byte magic, uint32 width, height and
integer FPS, then uint64 tick, all little-endian. BGRA and stereo S16LE
follow. Match the engine canvas dimensions and integer FPS exactly. Each
connection starts at tick zero and advances by one. A bad header or a
disconnect ends the show. Complete packets drain before the input clears.

PSR5 uses the same header fields and a [scanline plane](../../trinity/scanlines/README.md)
followed by PCM. The reader validates and expands the plane before it
becomes visible to libobs. A connection cannot change packet formats.

The pipe reader fills a sixteen-slot FIFO. Playback starts at eight
complete packets for PSR5 at 60 fps and four otherwise. A shorter show
can start at end of stream. Including one interval for libobs selection,
these policies add about 133 or 67 ms at 60 Hz, plus phase and scheduling
delay. Each OBS video tick
submits at most one BGRA frame and its 48 kHz stereo block, both stamped
for the next OBS video tick. A full queue slows the reader. An empty
queue during playback leaves the last image in place without resending
audio. Allow the renderer to keep ticking after closing the pipe.

With `PULSAR_STUDIO_CLOCK` enabled the input keeps 512 associations
between OBS render time and the selected Studio tick. The local
`pulsar_studio_tick` procedure lets the frontend resolve an encoded
picture using its content timestamp, even when the encoder lags.
Use a dedicated active Studio scene and a fresh ID for each show.

Compare `received` with `submitted` and check `underruns` after drain.
`first_underrun_after` gives the number submitted before the first empty
tick, or zero when the input never ran dry. These counters cover input
submission only. Verify distinct frames and
audio timing independently at the encoded output.

Choose one journal destination. Setting both disables capture with an error.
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
