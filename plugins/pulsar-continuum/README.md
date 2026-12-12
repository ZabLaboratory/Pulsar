# Journal events and receive Studio media

The `PULSAR_BUILD_TRINITY` option includes this engine module.
[plugin-main.cpp](src/plugin-main.cpp) registers event capture when a journal
destination is configured. The Windows [Studio input](src/studio-input.cpp)
can operate without journaling. See [Trinity](../../docs/trinity/README.md)
for the surrounding processes.

## Choose a journal destination

| Setting | Use |
|---|---|
| `PULSAR_CONTINUUM_JOURNAL` | Open one exclusive journal per worker on Windows or POSIX. Create its private parent directory first. |
| `PULSAR_CONTINUUM_SOCKET` | Connect to a POSIX writer at this Unix socket path. |
| `PULSAR_CONTINUUM_TOKEN` | Match the optional writer token for socket mode. Keep it private. |

Leaving both destinations empty disables capture. Supplying both, or
requesting socket mode on Windows, fails module loading. Check registration
and the actual journal after starting the worker.

Events enter a bounded queue of 4,096 entries. On shutdown compare
`enqueued`, `acked` and `dropped`. Inspect discontinuities after restart
and verify the closed [journal](../../trinity/continuum/README.md).
A forced exit can lose queued events. A journal entry alone cannot
establish remote playback.

## Feed Studio on Windows

1. Set `PULSAR_STUDIO_PIPE` to a fresh identifier of 16–48 ASCII letters,
   digits, dots, underscores or hyphens. Check that `pulsar_studio` registers.
   Match the [Studio producer](../../trinity/studio/README.md) to the
   engine canvas and integer frame rate.
2. Use one format per connection. The little-endian header carries the
   four-byte magic, 32-bit width, height and fps, then a 64-bit tick.
   Start at tick zero and advance by one. Width must be 8–4096 and divisible
   by eight. Height must be 4–2160 and divisible by four. The rate must
   divide 48,000 and be between 1 and 120.
3. `PSV5` carries BGRA pixels and `PSR5` carries a
   [scanline plane](../../trinity/scanlines/README.md). Follow either with
   one tick of stereo signed 16-bit little-endian PCM at 48 kHz.
4. Keep the renderer ticking after pipe closure so complete packets drain.
   A bad header or disconnect ends that show. A full 16-slot queue slows
   the reader. An underrun holds the picture without repeating audio.

For packed PSR5 at 60 fps, `PULSAR_STUDIO_PRIME_FRAMES` sets the initial
reserve to a single digit from 2 through 8, default 8. Invalid settings
prevent input registration. Other formats and rates prime at four packets.
A shorter completed show can start at end of stream.

Each OBS tick submits at most one frame and matching audio block stamped
for the next video tick. With `PULSAR_STUDIO_CLOCK` set, the module keeps
512 associations between render time and Studio tick for the frontend's
`pulsar_studio_tick` lookup. Use a dedicated active Studio scene.
See the [frontend marker requirements](../pulsar-frontend-stub/README.md)
for the additional H.264 and show ID checks.

Compare received and submitted counts after drain. Inspect `underruns`,
`first_underrun_after`, `queue_p95_ms` and `queue_peak_us`. Verify decoded
video identity and audio timing at the actual output separately.
