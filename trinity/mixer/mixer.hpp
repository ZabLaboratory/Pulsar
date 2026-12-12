#pragma once

#include <array>
#include <cstdint>
#include <cstddef>
#include <vector>

namespace pulsar::mixer {

// Borrowed for one render. Buffers must not alias any Output storage.
struct Input {
    const std::uint8_t* bgra = nullptr;
    const std::int16_t* pcm = nullptr;
};

struct State {
    int program = 0;
    int preview = 1;
    int mix = 0; // 0 = program, 1000 = preview
    std::array<int, 2> keys{-1, -1}; // straight-alpha overlays, back to front
    std::array<int, 8> gain{}; // independent stereo faders, 1000 = unity
};

struct MixResult {
    std::vector<std::int16_t> audio;
    std::uint32_t program_tally = 0, preview_tally = 0;
};

struct Output : MixResult {
    std::vector<std::uint8_t> program, multiview;
};

// Each non-null input is one validated, self-contained scanline plane.
// Write Program, interleaved stereo and optional monitor in that order.
// Each plane starts with its uint32 length and a low-bit-first row bitmap.
std::size_t render_rows(int width, int height, int stereo_frames,
                        const std::array<Input, 8>& inputs, const State& state, bool multiview,
                        std::uint8_t* dest, std::size_t capacity, MixResult& result);

// Recompute the stereo block independently when a clip render is reused.
void render_audio(const std::array<Input, 8>& inputs, const State& state, int stereo_frames,
                  std::vector<std::int16_t>& audio);

// The caller owns two disjoint planes, each with at least plane_bytes
// writable bytes. Pass nullptr for the monitor to omit it. No aliasing
// with any input or result. Both planes are complete on return.
void render_into(int width, int height, int stereo_frames, const std::array<Input, 8>& inputs,
                 const State& state, std::uint8_t* program, std::uint8_t* monitor,
                 std::size_t plane_bytes, MixResult& result);

// One synchronous frame and stereo_frames pairs at 48 kHz. Supply tightly
// packed full-size BGRA and interleaved S16 L/R. Missing buses are black,
// missing key images bypass their layer and missing audio contributes silence.
// Invalid dimensions or state throw std::invalid_argument before modifying out.
void render(int width, int height, int stereo_frames, const std::array<Input, 8>& inputs,
            const State& state, bool multiview, Output& out);

} // namespace pulsar::mixer
