# Linux OBS patch stack

[build-linux-fork.sh](../scripts/build-linux-fork.sh) defines the order.
The stack applies 23 portable changes, four libobs extracts, one warning
fix and six platform extensions. Count successful applications and check
the pin before reusing a build tree.

| Extract | Retained behavior |
|---|---|
| 0009 | Atomic view swap with floor, cancellation and main-view access |
| 0017 | Borrowed video callback registration and removal |
| 0019 | Pipelined Program and Preview readback |
| 0050 | Content timestamp propagation through video and encoding |
| 0056 fixup | Guard variables used only by the Windows hardware readback path |

These extracts omit Windows DirectShow sections. Do not copy the full
Windows series into a Linux build. The [inventory](../docs/LIBOBS-CHANGES.md#platform-extensions)
describes the IDR and QSV counterparts. Reserve new identifiers in the
[allocation register](../docs/linux-port/NUMEROTATION-PATCHES.md).

## Presentation and return

0068 allows `PULSAR_EGL_SWAP_INTERVAL=0` (default) or `1`. Read
`pulsar_opengl_program_present_snapshot` for submission diagnostics. EGL
scheduling belongs to the compositor. These counters cannot prove scanout.

0069 uses `shm_open`, read-only consumer mappings and an exclusive writer
semaphore. The three-slot layout reserves fields for magic, metadata
version and header size. Named returns use a sequence lock and 576-byte
metadata. The legacy virtual camera keeps its 32-byte header. The writer
holds an exclusive file lock and records PID, process start time and
protocol version. Recovery requires a free lock and a demonstrably dead
or reused writer, or a stopped queue. Unstamped legacy queues use STOPPING
or the 300-second age rule. Exercise both live-writer exclusion and recovery
after an abrupt exit.

## Encoding and audio

0070 attaches `AV_FRAME_DATA_REGIONS_OF_INTEREST` with `qoffset = -priority`
on copy and texture paths for H.264/HEVC. AV1 remains excluded. Without
regions the encoder receives no side data. Driver support still matters.

0071 targets contention between the 21 ms audio tick and slow software
rendering. The initial local 35-second trial reported audio PTS through
35.03 s, a maximum video gap of 34 ms and zero dropped frames. Software
composition still lagged at 720p30. These historical figures cannot validate
later synchronization changes. Inspect the active patch and run concurrency
tests alongside a fresh audio/video capture.
