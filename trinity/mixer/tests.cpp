#include "mixer.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string_view>

namespace {
using namespace pulsar::mixer;
using std::size_t;
using Byte = std::uint8_t;
using Sample = std::int16_t;
using Inputs = std::array<Input, 8>;

void check(bool ok, const char* message)
{
    if (!ok)
        throw std::runtime_error(message);
}

struct Fixture {
    std::array<std::vector<Byte>, 8> video;
    std::array<std::vector<Sample>, 8> pcm;
    Inputs inputs{};

    Fixture(int width, int height, int frames)
    {
        std::mt19937 prng(0x50554c53);
        for (size_t i = 0; i < inputs.size(); ++i) {
            // Different unaligned starts exercise the SIMD buffer contract.
            video[i].resize(size_t(width) * height * 4 + i);
            pcm[i].resize(size_t(frames) * 2);
            for (auto& v : video[i])
                v = static_cast<Byte>(prng());
            for (auto& s : pcm[i])
                s = static_cast<Sample>(static_cast<int>(prng() % 65536) - 32768);
            inputs[i] = {video[i].data() + i, pcm[i].data()};
        }
    }
};

// Floating-point reference rounds each layer separately. No packed arithmetic,
// fixed-point reciprocal or production helper is shared with the renderer.
void verify(int width, int height, int frames, const Inputs& inputs, const State& s,
            bool mv, const Output& out)
{
    const size_t bytes = size_t(width) * height * 4;
    check(out.program.size() == bytes && out.multiview.size() == (mv ? bytes : 0) &&
          out.audio.size() == size_t(frames) * 2, "wrong dimensions");
    unsigned pgm = 0;
    for (int k = 0; k < 8; ++k)
        if ((s.program == k && s.mix < 1000) || (s.preview == k && s.mix > 0) ||
            ((s.keys[0] == k || s.keys[1] == k) && inputs[k].bgra))
            pgm += 1u << k;
    check(pgm == out.program_tally && out.preview_tally == (1u << s.preview), "wrong tally");
    for (size_t i = 0; i < bytes; ++i) {
        const auto channel = [&](int k) { return inputs[k].bgra ? inputs[k].bgra[i] : 0; };
        auto expected = std::lround((channel(s.program) * (1000 - s.mix) +
                                     channel(s.preview) * s.mix) / 1000.0);
        for (int k : s.keys) {
            if (k >= 0 && inputs[k].bgra) {
                const int alpha = inputs[k].bgra[i | 3];
                expected = std::lround((expected * (255 - alpha) + channel(k) * alpha) / 255.0);
            }
        }
        check(out.program[i] == (i % 4 == 3 ? 255 : expected), "wrong Program channel");
    }
    for (size_t i = 0; i < out.audio.size(); ++i) {
        double sum = 0;
        for (size_t k = 0; k < 8; ++k)
            if (inputs[k].pcm)
                sum += inputs[k].pcm[i] * s.gain[k];
        check(out.audio[i] == std::clamp(std::lround(sum / 1000.0), -32768L, 32767L),
              "wrong audio sample");
    }
    if (!mv)
        return;

    constexpr Byte red[] = {0, 0, 255}, green[] = {0, 255, 0}, gray[] = {48, 48, 48};
    const int tw = width / 4, th = height / 2;
    for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
            const int k = x / tw + 4 * (y / th), row = y % th - th / 4, col = x % tw;
            const Byte* border = (pgm & (1u << k)) ? red : (s.preview == k ? green : gray);
            for (int c = 0; c < 4; ++c) {
                int value = 0;
                if (c == 3)
                    value = 255;
                else if (row >= 0 && row < th / 2) {
                    if (col == 0 || col == tw - 1 || row == 0 || row == th / 2 - 1)
                        value = border[c];
                    else if (inputs[k].bgra)
                        value = inputs[k].bgra[((4 * row + 2) * width + 4 * col + 2) * 4 + c];
                }
                check(out.multiview[(y * width + x) * 4 + c] == value, "wrong monitor pixel");
            }
        }
    }
}

void correctness()
{
    Fixture f(40, 28, 17);
    Output out;
    for (int i = 0; i <= 1000; ++i) {
        State s{i % 8, (i + 5) % 8, i};
        const int shape = i % 4;
        if (shape & 1)
            s.keys[0] = 3;
        if (shape & 2)
            s.keys[1] = 4;
        Inputs inputs = f.inputs;
        if (i % 5 == 0)
            inputs[4].bgra = nullptr;
        if (i % 11 == 0)
            inputs[3].bgra = nullptr;
        if (i % 7 == 0)
            inputs[6].pcm = nullptr;
        for (int k = 0; k < 8; ++k)
            s.gain[k] = (i * 41 + k * 199) % 1001;
        render(40, 28, 17, inputs, s, i % 2 == 0, out);
        verify(40, 28, 17, inputs, s, i % 2 == 0, out);
        MixResult direct;
        const auto n = out.program.size();
        std::vector<Byte> planes(2 * n + 3, 0x7d);
        auto* pgm = planes.data() + 1;
        auto* mv = pgm + n + 1;
        render_into(40, 28, 17, inputs, s, pgm, out.multiview.empty() ? nullptr : mv, n, direct);
        check(std::equal(out.program.begin(), out.program.end(), pgm) &&
              std::equal(out.multiview.begin(), out.multiview.end(), mv) &&
              direct.audio == out.audio && direct.program_tally == out.program_tally &&
              direct.preview_tally == out.preview_tally, "borrowed plane mismatch");
        check(planes.front() == 0x7d && planes[n+1] == 0x7d && planes.back() == 0x7d,
              "borrowed plane overrun");
        if (!i) {
            bool refused = false;
            try { render_into(40, 28, 17, inputs, s, pgm, mv, n-1, direct); }
            catch (const std::invalid_argument&) { refused = true; }
            check(refused, "short output accepted");
        }
        s.keys = {-1, -1};
        render(40, 28, 17, f.inputs, s, false, out);
        verify(40, 28, 17, f.inputs, s, false, out);
    }
    {
        Fixture large(1032, 516, 800);
        const State split{2, 3, 517, {4, 6}};
        Output result;
        render(1032, 516, 800, large.inputs, split, true, result);
        verify(1032, 516, 800, large.inputs, split, true, result);
    }
    const auto* video = out.program.data();
    const auto* audio = out.audio.data();
    const auto capacity = out.multiview.capacity();
    for (State s : {State{7, 7, 500, {2, 2}}, State{0, 1, 1000, {3, 5}},
                    State{0, 1, 0, {5, 3}}, State{0, 1, 999, {4, 5}}}) {
        for (Inputs inputs : {f.inputs, Inputs{}}) {
            render(8, 4, 0, inputs, s, true, out);
            verify(8, 4, 0, inputs, s, true, out);
            render(40, 28, 17, inputs, s, true, out);
            verify(40, 28, 17, inputs, s, true, out);
        }
    }
    check(out.program.data() == video && out.audio.data() == audio &&
          out.multiview.capacity() == capacity, "lost output capacity");

    // A disconnected key must never hide Program or light that key's tally.
    Inputs disconnected = f.inputs;
    disconnected[4].bgra = nullptr;
    render(40, 28, 17, disconnected, State{0, 1, 0, {4, -1}}, true, out);
    check(out.program_tally == 1, "absent key tallied");
    const auto unkeyed = out.program;
    render(40, 28, 17, f.inputs, {}, true, out);
    check(out.program == unkeyed, "absent key hid Program");
    for (int i = 0; i < 256; ++i) {
        f.video[3][3 + 4 * i + 3] = static_cast<Byte>(i);
        f.video[4][4 + 4 * i + 3] = static_cast<Byte>(255 - i);
    }
    for (State keyed : {State{0, 1, 500, {3, -1}}, State{0, 1, 500, {-1, 4}},
                        State{0, 1, 500, {3, 4}}, State{0, 1, 500, {4, 3}}}) {
        render(40, 28, 17, f.inputs, keyed, true, out);
        verify(40, 28, 17, f.inputs, keyed, true, out);
    }
    for (auto& pcm : f.pcm) {
        pcm[0] = 32767;
        pcm[1] = -32768;
        pcm[2] = 1;
        pcm[3] = -1;
    }
    State s;
    s.gain.fill(1000);
    render(40, 28, 17, f.inputs, s, true, out);
    check(out.audio[0] == 32767 && out.audio[1] == -32768, "missing saturation");
    s.gain.fill(0);
    s.gain[7] = 500;
    render(40, 28, 17, f.inputs, s, true, out);
    check(out.audio[2] == 1 && out.audio[3] == -1, "wrong signed tie rounding");
    const auto unchanged = out;
    auto reject = [&](int w, int h, int n, State bad) {
        try {
            render(w, h, n, f.inputs, bad, false, out);
        } catch (const std::invalid_argument&) {
            check(out.program == unchanged.program && out.audio == unchanged.audio &&
                  out.multiview == unchanged.multiview && out.program_tally == unchanged.program_tally &&
                  out.preview_tally == unchanged.preview_tally, "invalid state changed output");
            return;
        }
        throw std::runtime_error("invalid input accepted");
    };
    reject(0, 28, 0, {});
    reject(39, 28, 0, {});
    reject(40, 26, 0, {});
    reject(40, 28, -1, {});
    for (auto bad : {State{-1, 2}, State{0, 8}, State{1, 2, -1}, State{1, 2, 1001},
                     State{1, 2, 0, {-2, 0}}, State{1, 2, 0, {1, 8}}})
        reject(40, 28, 17, bad);
    for (int gain : {-1, 1001}) {
        s.gain[7] = gain;
        reject(40, 28, 17, s);
    }
    std::cout << "Passed 1001 dissolve positions with and without keys, PCM, multiview, "
                 "missing media, tally, capacity and validation checks.\n";
}

void benchmark()
{
    using Clock = std::chrono::steady_clock;
    constexpr int width = 1920, height = 1080, frames = 800;
    Fixture f(width, height, frames);
    Output out;
    for (int mode = 0; mode <= 2; ++mode) {
        State s;
        s.gain.fill(1000);
        if (mode)
            s.keys = {6, 7};
        std::array<double, 180> times{};
        for (int i = -10; i < int(times.size()); ++i) {
            s.program = (i + 10) % 6;
            s.preview = (s.program + 1) % 6;
            s.mix = mode ? 1 + ((i + 10) * 17) % 999 : 0;
            const auto start = Clock::now();
            render(width, height, frames, f.inputs, s, mode == 2, out);
            const auto end = Clock::now();
            if (i >= 0)
                times[i] = std::chrono::duration<double, std::milli>(end - start).count();
        }
        verify(width, height, frames, f.inputs, s, mode == 2, out);
        std::sort(times.begin(), times.end());
        std::cout << (mode == 0 ? "cut" : mode == 1 ? "dissolve+2keys" : "dissolve+2keys+multiview")
                  << " n=180 ms p50=" << times[89] << " p95=" << times[170]
                  << " p99=" << times[178] << " max=" << times.back()
                  << " over16.667ms=" << std::count_if(times.begin(), times.end(),
                      [](double t) { return t > 1000.0 / 60.0; }) << '\n';
    }
}
} // namespace

int main(int argc, char** argv)
{
    try {
        correctness();
        if (argc == 2 && std::string_view(argv[1]) == "--benchmark")
            benchmark();
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
