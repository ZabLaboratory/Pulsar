#include "mixer.hpp"
#include "video.hpp"

#include <algorithm>
#include <cstddef>
#include <cstring>
#include <future>
#include <stdexcept>

#if defined(PULSAR_MIXER_AVX2)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace pulsar::mixer {
namespace {
using Byte = std::uint8_t;
using Inputs = std::array<Input, 8>;
using std::size_t;

void validate(int width, int height, int frames, const State& s)
{
    if (width <= 0 || width % 8 || height <= 0 || height % 4 || frames < 0)
        throw std::invalid_argument("mixer requires an 8x4 grid and a nonnegative audio length");
    if (s.program < 0 || s.program > 7 || s.preview < 0 || s.preview > 7 ||
        s.mix < 0 || s.mix > 1000)
        throw std::invalid_argument("invalid mixer bus or dissolve position");
    for (int key : s.keys)
        if (key < -1 || key > 7)
            throw std::invalid_argument("invalid mixer key");
    for (int gain : s.gain)
        if (gain < 0 || gain > 1000)
            throw std::invalid_argument("invalid mixer gain");
}

void audio_mix(const Inputs& inputs, const State& s, std::vector<std::int16_t>& audio)
{
    for (size_t i = 0; i < audio.size(); ++i) {
        // Eight full-scale samples times 1000 fit in a signed 32-bit sum.
        int sum = 0;
        for (size_t k = 0; k < inputs.size(); ++k)
            if (inputs[k].pcm && s.gain[k])
                sum += inputs[k].pcm[i] * s.gain[k];
        const int rounded = (sum + (sum < 0 ? -500 : 500)) / 1000;
        audio[i] = static_cast<std::int16_t>(std::clamp(rounded, -32768, 32767));
    }
}

// The raw and packed paths share the same 4x4 footprint, rim and
// straight-alpha semantics. A null source still receives its tally rim.
void tile(Byte* dst, size_t w, const Byte* row, bool bar, bool edge,
          size_t k, const MixResult& out)
{
    constexpr std::uint32_t black = 0xff000000u;
    const auto bit = 1u << k;
    const auto color = (out.program_tally & bit) ? 0xffff0000u :
                       (out.preview_tally & bit) ? 0xff00ff00u : 0xff303030u;
    if (bar || edge || !row) {
        const auto fill = edge ? color : black;
        for (size_t x = 0; x < w; ++x)
            std::memcpy(dst + 4 * x, &fill, 4);
        if (bar || edge) return;
    } else {
        for (size_t x = 1; x + 1 < w; ++x) {
            std::uint32_t pixel;
            std::memcpy(&pixel, row + 8 + x * 16, 4);
            pixel |= black;
            std::memcpy(dst + x * 4, &pixel, 4);
        }
    }
    std::memcpy(dst, &color, 4);
    std::memcpy(dst + 4 * (w - 1), &color, 4);
}

void monitor(size_t width, size_t height, const Inputs& inputs, const MixResult& out, Byte* pixels)
{
    const size_t w = width / 4, h = height / 4, top = h / 2;
    for (size_t k = 0; k < inputs.size(); ++k) {
        const auto src = inputs[k].bgra;
        const size_t origin = (k / 4) * width * 2 * h + (k % 4) * w;
        for (size_t y = 0; y < 2 * h; ++y) {
            const bool bar = y < top || y >= top + h;
            const auto* row = !bar && src ? src + 4 * (4 * (y - top) + 2) * width : nullptr;
            tile(pixels + 4 * (origin + width * y), w, row, bar,
                 y == top || y + 1 == top + h, k, out);
        }
    }
}

size_t prepare(int width, int height, int stereo_frames, const State& state, const MixResult& out)
{
    validate(width, height, stereo_frames, state);
    if (static_cast<size_t>(width) > std::vector<Byte>().max_size() / 4 / height ||
        static_cast<size_t>(stereo_frames) > out.audio.max_size() / 2)
        throw std::length_error("mixer output size exceeds addressable storage");
    return static_cast<size_t>(width) * height * 4;
}

void tally(const Inputs& inputs, const State& state, MixResult& out)
{
    out.preview_tally = 1u << state.preview;
    out.program_tally = state.mix == 1000 ? 0 : 1u << state.program;
    if (state.mix != 0)
        out.program_tally |= out.preview_tally;
    for (int k : state.keys)
        if (k >= 0 && inputs[k].bgra)
            out.program_tally |= 1u << k;
}

detail::Video* select_kernel()
{
#if defined(PULSAR_MIXER_AVX2)
    static const auto kernel = IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE)
                                   ? detail::avx2 : detail::baseline;
#else
    constexpr auto kernel = detail::baseline;
#endif
    return kernel;
}

void compose(int width, int height, int stereo_frames, const Inputs& inputs,
             const State& state, Byte* program, Byte* view, size_t bytes, MixResult& out)
{
    out.audio.resize(static_cast<size_t>(stereo_frames) * 2);

    tally(inputs, state, out);
    const auto key = [&](int k) { return k < 0 ? nullptr : inputs[k].bgra; };
    const auto* lower = key(state.keys[0]);
    const auto* upper = key(state.keys[1]);
    const auto* a = inputs[state.program].bgra;
    const auto* b = inputs[state.preview].bgra;
    const auto kernel = select_kernel();
    std::future<void> tiles;
    if (view && bytes >= (1u << 20))
        tiles = std::async(std::launch::async, [&] { monitor(width, height, inputs, out, view); });
    // Each quarter starts at a complete SIMD group (width % 8 and
    // height % 4 are checked before dispatch). No cross-stripe blending.
    if (bytes >= (2u << 20) && (lower || upper || (state.mix && state.mix != 1000))) {
        const auto stripe = [&](size_t index) {
            const size_t n = bytes / 4, offset = index * n;
            const auto part = [offset](const Byte* p) { return p ? p + offset : nullptr; };
            kernel(program + offset, n, part(a), part(b), state.mix, part(lower), part(upper));
        };
        std::array<std::future<void>, 3> other;
        for (size_t j = 0; j < other.size(); ++j)
            other[j] = std::async(std::launch::async, stripe, j);
        stripe(3);
        for (auto& job : other) job.get();
    } else {
        kernel(program, bytes, a, b, state.mix, lower, upper);
    }
    audio_mix(inputs, state, out.audio);
    if (tiles.valid())
        tiles.get();
    else if (view)
        monitor(width, height, inputs, out, view);
}
} // namespace

#include "rows.inc"

void render_audio(const Inputs& inputs, const State& state, int frames, std::vector<std::int16_t>& audio)
{
    if (frames < 0 || static_cast<size_t>(frames) > audio.max_size()/2)
        throw std::invalid_argument("invalid stereo block");
    for (int gain : state.gain)
        if (gain < 0 || gain > 1000)
            throw std::invalid_argument("invalid mixer gain");
    audio.resize(static_cast<size_t>(frames) * 2);
    audio_mix(inputs, state, audio);
}

void render_into(int width, int height, int stereo_frames, const Inputs& inputs,
                 const State& state, Byte* program, Byte* view, size_t plane_bytes, MixResult& out)
{
    const auto bytes = prepare(width, height, stereo_frames, state, out);
    if (!program || view == program || plane_bytes < bytes)
        throw std::invalid_argument("missing or undersized mixer output");
    compose(width, height, stereo_frames, inputs, state, program, view, bytes, out);
}

void render(int width, int height, int stereo_frames, const Inputs& inputs,
            const State& state, bool multiview, Output& out)
{
    const auto bytes = prepare(width, height, stereo_frames, state, out);
    out.program.resize(bytes);
    out.multiview.resize(multiview ? bytes : 0);
    compose(width, height, stereo_frames, inputs, state, out.program.data(),
            multiview ? out.multiview.data() : nullptr, bytes, out);
}
} // namespace pulsar::mixer
