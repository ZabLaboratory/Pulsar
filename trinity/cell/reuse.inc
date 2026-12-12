// Only immutable catalog pictures have stable identity across renders.
// Never cache a borrowed camera address or an arena slot. Recompute PCM,
// input hashes, cursors and the journal entry even on a full picture hit.
class RenderCache {
    struct Key {
        std::array<const uint8_t*,8> pictures{};
        int program, preview, mix;
        std::array<int,2> keys;
        bool operator==(const Key& k) const {
            return pictures==k.pictures && program==k.program && preview==k.preview &&
                   mix==k.mix && keys==k.keys;
        }
    };
    struct Entry {
        Key key;
        uint32_t program, preview;
        Bytes media;
        std::string hash;
    };
    std::vector<Entry> rows;
    size_t cursor = 0;
    size_t budget = 0;

public:
    RenderCache() {
        if (const char* value=std::getenv("PULSAR_STUDIO_REUSE_MIB")) {
            int mib;
            fields(View(value), mib);
            require(mib >= 0 && mib <= 256, "invalid render cache budget");
            budget = size_t(mib) << 20;
        }
    }
    std::string render(const Format& fmt, const std::array<mix::Input,8>& ins,
                       const mix::State& state, const Clips& clips,
                       uint8_t *dest, size_t size, mix::MixResult& output) {
        const size_t capacity = std::min<size_t>(64, budget / size);
        bool eligible = capacity > 0;
        Key key{{}, state.program, state.preview, state.mix, state.keys};
        for (size_t j=0; j<ins.size() && eligible; ++j) {
            key.pictures[j] = ins[j].bgra;
            if (ins[j].bgra && !clips.owns(ins[j].bgra)) eligible=false;
        }
        const int pairs = 48000/fmt.fps;
        if (eligible) {
            for (const auto& entry:rows) {
                if (!(entry.key==key)) continue;
                output.program_tally = entry.program;
                output.preview_tally = entry.preview;
                mix::render_audio(ins, state, pairs, output.audio);
                std::memcpy(dest, entry.media.data(), size);
                if (std::memcmp(dest+fmt.picture, output.audio.data(),fmt.sound)==0)
                    return entry.hash;
                std::memcpy(dest+fmt.picture, output.audio.data(),fmt.sound);
                return MediaHash(View(reinterpret_cast<const char*>(dest),size)).finish();
            }
        }
        mix::render_into(fmt.width,fmt.height,pairs,ins,state,dest,
                         fmt.view ? dest+fmt.picture+fmt.sound : nullptr,fmt.picture,output);
        std::memcpy(dest+fmt.picture,output.audio.data(),fmt.sound);
        MediaHash hash(View(reinterpret_cast<const char*>(dest),size));
        if (!eligible) return hash.finish();
        if (rows.size()<capacity) rows.emplace_back();
        auto& slot=rows[cursor++ % capacity];
        slot.key=key;
        slot.program=output.program_tally;
        slot.preview=output.preview_tally;
        slot.media.assign(dest,dest+size);
        slot.hash=hash.finish();
        return slot.hash;
    }
};
