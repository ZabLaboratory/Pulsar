# Concordia decoded frame registry

The native production worker can retain decoded BGRA pixels and signed 16-bit
PCM in memory, then choose one sample for each source at a show timestamp.
[frames.hpp](frames.hpp) is the C++17 API. [frames.cpp](frames.cpp) owns
admission, timing, eviction and live cursor state. The [Concordia service](../README.md)
separately handles encoded access units, persistence and transport.
Use the source name, epoch and sequence together to identify a sample.
The [cell](../../cell/README.md) records these cursors in each frame receipt.

## Feed and read a source

Link the CMake target `concordia_frames` after adding this directory with
`add_subdirectory`. The target exports its include directory.

```cpp
#include "frames.hpp"

int main() {
    using namespace concordia::frames;
    Registry feeds(4, 256 * 1024 * 1024);
    ClockMap camera{5000000, 1000000000, 1, 1};
    const auto show = camera.to_show(5000000);
    feeds.push({"cam-7", 0, 0, 5000000, show, {24, 16, 8, 255}, {-42, 42}});
    auto live = feeds.select("cam-7", show, 17000000);
    auto same = feeds.seek("cam-7", 0, show, 17000000);
    return live.sample && live.sample == same ? 0 : 1;
}
```

- Supply decoded frames in presentation order. Keep the same source name
  across restarts. Names contain 1–255 bytes without NUL. The first push
  registers a source, up to 256 identities for the registry lifetime.
- A sample needs at least one BGRA pixel or PCM value. The BGRA length must
  be divisible by four. The caller validates geometry, stride, audio format
  and channel layout, and schedules audio independently on video repeats.
- Within one epoch, sequence numbers strictly increase. Both timestamps
  are nonnegative and nondecreasing. Sequence jumps are permitted. A larger
  epoch atomically clears retained history and live cursor state for that
  identity. Zero is valid for both epoch and sequence. A delayed older
  epoch cannot replace current state.
- Pass raw source PTS and mapped show time in nanoseconds. For a known
  clock relation, `ClockMap::to_show` adds the show origin to the floor of
  `(pts - pts_origin) * rate_num / rate_den`. Both terms of the ratio must
  be positive. PTS must be at least the source origin. The integer calculation
  handles large deltas and reports out-of-range results with `std::overflow_error`.
  Gateways supply measured origins, rate and clock health.

## Selection and retention

Each source has one live cursor. Call `select` once per source per output tick
and share the result with consumers. Queries for registered sources must
advance or repeat the requested time, including after a miss. A duplicate
query evaluates the data then available. A newly arrived eligible frame may
replace the previous selection. `seek` takes an explicit epoch, permits
backward access and leaves the live cursor and counters untouched.

Both operations choose the greatest retained show time at or before the
request. The highest sequence breaks ties. The age limit is inclusive.
Unknown, future-only, evicted or stale data yields an empty pointer. A miss
leaves the previous successful sequence intact. A first success has zero
skips. Later successes report each intervening sequence number as skipped,
even after eviction or a producer gap. Reselecting the same sequence sets
`repeated`. A skipped sequence alone cannot identify the cause of the gap.

A ring holds 1–65,536 slots. The registry charges the allocated capacities of
both media vectors against its shared byte budget. It drops the oldest
samples of the incoming source to satisfy either limit. Admission fails
if the remaining sources and the incoming sample alone exceed the budget.
Reserve enough room for every active input before a show. Metadata, incoming
buffers and samples still held by readers after eviction use additional
memory. Release picks promptly. `stats()` snapshots occupancy and cumulative
saturating counters. Evictions include frames retired during epoch changes.
Unavailable counts misses without a candidate. Stale counts age failures.

Invalid arguments and order violations throw `std::invalid_argument`.
Capacity failures throw `std::length_error`. Rejections preserve the
registry. A mutex serializes each call. Selection uses binary search over
the wrapped ring and shares immutable data without copying payloads. Calls
for several inputs can interleave with pushes. Coordinate producers above
the registry if a show requires a single atomic snapshot across inputs.

## Verify on Windows

From the repository root, use a Visual Studio 2022 x64 installation.

```powershell
cmake -S trinity/concordia/frames -B build/native/ringtest -G "Visual Studio 17 2022" -A x64 -DBUILD_TESTING=ON
cmake --build build/native/ringtest --config Release
ctest --test-dir build/native/ringtest -C Release --output-on-failure
./build/native/ringtest/Release/concordia_frames_tests.exe hd
```

[frames_tests.cpp](frames_tests.cpp) exercises admission and lifetime,
randomized comparison with a linear history, concurrent readers and writers,
mixed-rate selection and synthetic 640×360 payloads. The concurrency test
pins all eight initial samples, then releases eight reader and eight writer
threads together. The optional `hd` run uses 1920×1080 with 1,600 signed PCM values per input per tick. Both load
runs use 240 unpaced ticks at a nominal 60 Hz. Batch percentiles include
selection and content checks. Elapsed time also includes allocating, filling
and pushing synthetic frames. These runs exclude capture, compositing,
encoding, output deadlines and receiver timing.
