# Trinity mixer

The C++17 target `pulsar_mixer` renders one mix/effects bank from eight
synchronized, in-memory slots. The [cell](../cell/README.md) supplies
media for the active inputs and leaves unused slots empty. Link the target
and include [`mixer.hpp`](mixer.hpp). A worker owns the clock, input selection,
transition duration and frame-boundary commits. The mixer keeps no route
history and performs no I/O. Large frames can render multiview concurrently
and split compositing across four stripes. All jobs complete before return.
`render_into` writes into caller-owned Program and optional multiview
planes. `render_audio` remixes PCM when a cell reuses immutable pictures.

The [scanline path](../scanlines/README.md) uses `render_rows` in
`rows.inc`. The cell validates the input lengths and maps before dispatch.
The mixer runs the same SIMD kernel when the selected literal rows change.
It reuses the same monitor sampling, borders, tally and PCM operations.
The previous row can be referenced only within one immutable picture.
See `compare_rows` in [the cell test](../cell/prove.py) for the byte comparison.

## Frame contract

Call `pulsar::mixer::render` once for a selected frame. Hold all source
buffers and the state snapshot stable until it returns. Use separate
output storage for each concurrent call. The API borrows raw input
pointers and cannot validate buffer sizes, overlap, timing or format.

- Supply positive dimensions divisible by 8 horizontally and 4 vertically.
  Every image is full-size, tightly packed 8-bit BGRA in the same color
  space. The mixer works directly on those channel values. Program and
  multiview always have opaque alpha.
- Select Program and Preview by zero-based index. Cut by selecting the
  new Program with `mix = 0`. A dissolve uses `mix` from 0 to 1000 as the
  Preview weight in thousandths. Each bus ignores its source alpha. A
  missing bus image supplies black.
- Keys 0 and 1 apply in that order over the dissolve. Each takes a
  zero-based input index or -1 to disable it. Missing key images bypass
  the layer. The source supplies straight alpha, with 0 transparent and
  255 opaque. Each blend rounds to the nearest byte, ties upward.
- Each PCM buffer holds `stereo_frames` interleaved signed 16-bit L/R
  pairs at 48 kHz. Zero pairs are valid. At 60 fps use 800 pairs per
  frame. At fractional frame rates the caller supplies the appropriate
  varying block sizes. Missing PCM is silent. Gains default to mute,
  range from 0 to 1000 and affect both channels equally. The common
  Program audio route is independent of every video control. Each
  channel sums all weighted samples before rounding to nearest, ties
  away from zero, then saturates to signed 16-bit.
- Tally bit `1u << i` identifies input `i`. Preview always marks its
  selection. Program marks buses with nonzero weight, even during
  signal loss, and enabled keys with an image, regardless of opacity.
  Tally expresses routing and does not measure pixel visibility.
- Optional multiview uses the input order across four columns and two
  rows. Each thumbnail preserves aspect ratio at one-quarter width and
  height, centered vertically against black. Nearest sampling takes the
  pixel at offset (2, 2) in each 4 by 4 region. One pixel of the rim is
  red for Program, otherwise green for Preview or gray for idle. Very
  small thumbnails may contain only the border. Disabling multiview
  clears its length and preserves capacity.

Invalid dimensions, frame count, indices, gains or mix throw
`std::invalid_argument` before changing the output. The caller must bound
media sizes to available memory. Reuse an `Output` and warm it at the
largest required dimensions before starting a timed run.

## Implementation and tests

[`mixer.cpp`](mixer.cpp) owns validation, buses, key selection, tally,
monitoring and PCM. [`video.cpp`](video.cpp) uses the internal
[`video.hpp`](video.hpp) interface to build separate SSE2 and AVX2
kernels on MSVC x64. Windows reports whether AVX2 can run. Both kernels
use the same integer blend and rounding rules. Set
`-DPULSAR_MIXER_AVX2=OFF` for a baseline-only build.

Run from the repository root on Windows.

```powershell
cmake -S trinity/mixer -B build/native/mixertest -G "Visual Studio 17 2022" -A x64
cmake --build build/native/mixertest --config Release
ctest --test-dir build/native/mixertest -C Release --output-on-failure
./build/native/mixertest/Release/pulsar_mixer_tests.exe --benchmark
```

[`tests.cpp`](tests.cpp) compares every channel, sample, border and
tally against a separate scalar reference. The optional benchmark times
only synchronous renders of synthetic, resident inputs. It does not
exercise input capture, synchronization, encoding or publication.
