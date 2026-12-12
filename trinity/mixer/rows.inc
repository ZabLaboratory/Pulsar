// Input lifetime belongs to the selected registry samples. The cell
// validates every bitmap and length before a plane reaches the mixer.
namespace {
struct RowCursor {
    const Byte *mask = nullptr, *next = nullptr, *row = nullptr;
    size_t index = 0;
    const Byte* at(size_t target, size_t stride)
    {
        if (!mask) return nullptr;
        for (; index <= target; ++index) {
            if (mask[index / 8] & (1u << (index % 8))) {
                row = next;
                next += stride;
            }
        }
        return row;
    }
};

struct RowPlane {
    Byte *base, *next;
    explicit RowPlane(Byte* start, size_t height) : base(start), next(start + 4 + (height + 7) / 8)
    {
        std::memset(base, 0, size_t(next - base));
    }
    Byte* literal(size_t y, size_t stride)
    {
        base[4 + y / 8] |= Byte(1u << (y % 8));
        auto* p = next;
        next += stride;
        return p;
    }
    Byte* finish()
    {
        const auto n = static_cast<std::uint32_t>(next - base);
        std::memcpy(base, &n, sizeof(n));
        return next;
    }
};
} // namespace

size_t render_rows(int width, int height, int stereo_frames, const Inputs& inputs,
                   const State& state, bool multiview, Byte* dest, size_t capacity, MixResult& out)
{
    const auto bytes = prepare(width, height, stereo_frames, state, out);
    if (!dest || width > 4096 || height > 2160 ||
        capacity < (bytes + 4 + (height + 7) / 8) * (1 + multiview) + 4 * size_t(stereo_frames))
        throw std::invalid_argument("invalid scanline dimensions or capacity");
    const size_t stride = size_t(width) * 4;
    std::array<RowCursor,8> sources{};
    for (size_t j = 0; j < sources.size(); ++j) {
        const Byte* p = inputs[j].bgra;
        if (p) sources[j] = {p + 4, p + 4 + (height + 7) / 8};
    }
    tally(inputs, state, out);
    const auto kernel = select_kernel();
    auto pgm = sources;
    RowPlane program(dest, height);
    std::array<const Byte*,4> last{};
    for (int y = 0; y < height; ++y) {
        const auto line = [&](int k) { return k < 0 ? nullptr : pgm[k].at(y, stride); };
        const std::array<const Byte*,4> rows{
            line(state.mix == 1000 ? -1 : state.program), line(state.mix ? state.preview : -1),
            line(state.keys[0]), line(state.keys[1])};
        // Addresses are comparable only inside this immutable input frame.
        if (y && last == rows) continue;
        kernel(program.literal(y, stride), stride, rows[0], rows[1], state.mix, rows[2], rows[3]);
        last = rows;
    }
    auto* audio = program.finish();
    render_audio(inputs, state, stereo_frames, out.audio);
    if (stereo_frames) std::memcpy(audio, out.audio.data(), 4 * size_t(stereo_frames));
    auto* end = audio + 4 * size_t(stereo_frames);
    if (!multiview) return size_t(end - dest);

    RowPlane monitor_plane(end, height);
    const size_t h = height / 4, top = h / 2, w = width / 4;
    for (size_t bank = 0; bank < 2; ++bank) {
        enum Region { bar, edge, picture };
        auto previous = bar;
        for (size_t y = 0; y < 2 * h; ++y) {
            const auto part = y < top || y >= top + h ? bar :
                              y == top || y + 1 == top + h ? edge : picture;
            std::array<const Byte*,4> rows{};
            if (part == picture)
                for (size_t k = 0; k < 4; ++k)
                    rows[k] = sources[4 * bank + k].at(4 * (y - top) + 2, stride);
            if (y && previous == part && rows == last) continue;
            auto* dst = monitor_plane.literal(2 * bank * h + y, stride);
            for (size_t k = 0; k < 4; ++k)
                tile(dst + 4 * k * w, w, rows[k], part == bar, part == edge, 4 * bank + k, out);
            previous = part;
            last = rows;
        }
    }
    return size_t(monitor_plane.finish() - dest);
}
