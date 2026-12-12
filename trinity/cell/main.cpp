// Pulsar production cell. One framed request produces one mix.
// The external controller owns the requested state. It cannot provide the
// observed source cursors, media hashes or the measured tally.
#include "continuum/continuum.h"
#include "frames.hpp"
#include "mixer.hpp"
#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <future>
#include <mutex>
#include <condition_variable>
#include <deque>
#include <thread>
#include <filesystem>
#include <fstream>
#include <unordered_map>
#include <unordered_set>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <vector>
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <avrt.h>
#include <fcntl.h>
#include <io.h>
#endif

namespace {
namespace mix = pulsar::mixer;
namespace media = concordia::frames;
using Bytes = std::vector<uint8_t>;
using View = std::string_view;
constexpr size_t limit = 128u << 20;
constexpr int64_t billion = 1000000000;
void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

std::string digest(View data) {
#ifdef _WIN32
    // Hash directly from the packet. Windows can use hardware SHA instructions.
    struct Provider {
        BCRYPT_ALG_HANDLE handle = nullptr;
        Provider() {
            require(BCryptOpenAlgorithmProvider(&handle, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0,
                    "SHA256 unavailable");
        }
        ~Provider() { BCryptCloseAlgorithmProvider(handle, 0); }
    };
    static Provider provider;
    uint8_t bytes[32];
    require(BCryptHash(provider.handle, nullptr, 0,
                       reinterpret_cast<PUCHAR>(const_cast<char*>(data.data())),
                       static_cast<ULONG>(data.size()), bytes, sizeof(bytes)) >= 0, "SHA256 failure");
    const char* hex = "0123456789abcdef";
    std::string sum;
    sum.reserve(64);
    for (auto v : bytes) {
        sum += hex[v >> 4];
        sum += hex[v & 15];
    }
    return sum;
#else
    return continuum::sha256_hex(std::string(data));
#endif
}

// SHA-256 over four ordered, fixed-boundary SHA-256 hex strings for
// blocks >= 1 MiB. Keep smaller packets compatible with raw SHA-256.
class MediaHash {
    std::array<std::future<std::string>, 4> jobs;
    std::string simple_hash;
public:
    explicit MediaHash(View bytes) {
        if (bytes.size() < (1u << 20)) {
            simple_hash = digest(bytes);
            return;
        }
        for (size_t j=0; j<4; ++j) {
            const size_t start = j*bytes.size()/4, end = (j+1)*bytes.size()/4;
            jobs[j] = std::async(std::launch::async, digest, bytes.substr(start, end-start));
        }
    }
    std::string finish() {
        if (!simple_hash.empty()) return simple_hash;
        std::string leaves;
        for (auto& job : jobs) leaves += job.get();
        return digest(leaves);
    }
};

View line(View& data) {
    const auto i = data.find('\n');
    require(i > 0 && i < 2048, "missing or excessive header");
    View value = data.substr(0, i);
    require(value.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_ ") == View::npos,
            "noncanonical header");
    data.remove_prefix(i + 1);
    return value;
}

template<class... Args> void fields(View text, Args&... args) {
    std::istringstream parser{std::string(text)};
    require(bool((parser >> ... >> args)) && parser.peek() == EOF, "invalid header fields");
}

#include "arena.inc"
#include "clips.inc"

struct Route {
    int64_t intent = -1;
    mix::State state{};
    void set(View command, int n) {
        int64_t next;
        auto& m = state;
        auto& g = m.gain;
        fields(command, next, m.program, m.preview, m.mix, m.keys[0], m.keys[1],
               g[0], g[1], g[2], g[3], g[4], g[5], g[6], g[7]);
        require(next > intent && m.program >= 0 && m.program < n && m.preview >= 0 &&
                m.preview < n && m.mix >= 0 && m.mix <= 1000, "invalid route or repeated intent");
        for (auto key : m.keys) require(key >= -1 && key < n, "key out of range");
        for (int i = 0; i < 8; ++i)
            require(g[i] >= 0 && g[i] <= 1000 && (i < n || g[i] == 0), "invalid gain");
        intent = next;
    }
    std::string encode() const {
        std::ostringstream s;
        s << intent << ' ' << state.program << ' ' << state.preview << ' ' << state.mix;
        for (auto key : state.keys) s << ' ' << key;
        for (auto gain : state.gain) s << ' ' << gain;
        return s.str();
    }
};

struct Format {
    int width, height, fps, n, ring, age_ms, view;
    bool rows;
    size_t max_plane() const { return picture + (rows ? 4 + (height + 7) / 8 : 0); }
    size_t video_size(View data) const {
        if (!rows) return picture;
        const size_t start = 4 + (height + 7) / 8;
        require(data.size() >= start && (data[4] & 1), "missing first scanline");
        uint32_t length;
        std::memcpy(&length, data.data(), 4);
        require(length >= start && length <= max_plane() && length <= data.size(),
                "invalid scanline size");
        size_t used = start;
        for (int y = 0; y < height; ++y)
            if (data[4 + y / 8] & (1u << (y % 8))) used += size_t(width) * 4;
        require(used == length && (uint8_t(data[start-1]) >> ((height-1)%8 + 1)) == 0,
                "invalid scanline bitmap");
        return length;
    }
    size_t picture, sound;
    void read(View header, int64_t frame) {
        std::string tag;
        int64_t index;
        fields(header, tag, index, width, height, fps, n, ring, age_ms, view);
        rows = tag == "PCF5R";
        require((rows || tag == "PCF5") && frame == index && frame >= 0 && frame < (int64_t(1) << 42),
                "wrong version or frame order");
        require(width >= 8 && height >= 4 && width <= 4096 && height <= 2160 && width % 8 == 0 &&
                height % 4 == 0 && fps > 0 && fps <= 120 && 48000 % fps == 0 &&
                n >= 1 && n <= 8 && ring >= 2 && ring <= 240 && age_ms >= 0 && age_ms <= 60000 &&
                (view == 0 || view == 1), "invalid frame format");
        picture = size_t(width) * height * 4;
        sound = 48000 / fps * 4;
        require((max_plane() + sound + 2048) * n + 4096 <= limit &&
                (((max_plane() + 3) & ~size_t(3)) + sound) * n * ring <= (size_t(512) << 20), "format exceeds memory budget");
    }
    int64_t time(int64_t index) const {
        require(index / fps < std::numeric_limits<int64_t>::max() / billion, "show time overflow");
        return index / fps * billion + index % fps * billion / fps;
    }
};

#include "reuse.inc"
#include "commit.inc"

class Cell {
    CommitQueue& journal;
    bool first_event = true;
    const std::vector<continuum::Event>& prior;
    std::unique_ptr<media::Registry> sources;
    std::string format;
    bool packed = false;
    std::array<std::string,8> names{};
    Route route;
    mix::MixResult output;
    Clips clips;
    RenderCache renders;
    std::string bytes;
    // The Studio transport retains each mapped image for longer than
    // the registry can select it, including a concurrent warm restart.
    std::array<std::array<const uint8_t*, Arena::max_count>, 8> images{};

public:
    Cell(CommitQueue& j, const std::vector<continuum::Event>& history)
        : journal(j), prior(history) {}

    void render(int64_t i, View data, Arena& arena) {
        const auto header = line(data);
        Format fmt;
        fmt.read(header, i);
        const auto start = (fmt.rows ? "PCF5R " : "PCF5 ") + std::to_string(i) + " ";
        require(header.substr(0, start.size()) == start, "invalid header prefix");
        const auto spec = header.substr(start.size());
        if (!sources) {
            format = std::string(spec);
            packed = fmt.rows;
            sources = std::make_unique<media::Registry>(fmt.ring, size_t(512) << 20);
        }
        require(packed == fmt.rows && spec == format, "format changed during show");
        const auto request = line(data);
        const auto* expected = size_t(i) < prior.size() ? &prior[size_t(i)] : nullptr;
        const int before = route.state.program;
        bool changed = request != "-" && request != route.encode();
        if (expected) {
            // Recover from the recorded state, even with no control stream.
            View payload = expected->payload;
            auto stop = payload.find(';');
            require(stop != View::npos, "missing recorded state");
            const auto saved = payload.substr(0, stop);
            changed = route.encode() != saved;
            if (changed) route.set(saved, fmt.n);
        } else if (changed) {
            route.set(request, fmt.n);
        }
        require(route.intent >= 0, "first frame needs a route");
        const auto now = fmt.time(i);
        MediaHash input_hash(data);
        if (arena.base) {
            if (arena.lead)
                require(fmt.rows && arena.count == size_t(fmt.ring+2+arena.lead), "invalid commit arena");
            else require(arena.count == size_t(fmt.ring+2) || arena.count == size_t(fmt.ring+3), "invalid arena depth");
        }
        std::array<mix::Input,8> ins{};
        std::array<media::Pick,8> picks{};
        std::ostringstream cursors;
        uint32_t missing = 0;
        for (int slot = 0; slot < fmt.n; ++slot) {
            auto desc = line(data);
            const Bytes* cached = nullptr;
            // A 69-byte tag is longer than any legal source name.
            if (desc.size() > 69 && desc.substr(0, 5) == "clip." && desc.find(' ') == 69) {
                require(desc.substr(5, 64).find_first_not_of("0123456789abcdef") == View::npos,
                        "invalid video reference");
                require(!fmt.rows, "packed input cannot reference a clip");
                cached = &clips.get(std::string(desc.substr(5, 64)), fmt.picture);
                desc.remove_prefix(70);
                require(desc != "-" && desc.substr(0, 4) != "gap ", "invalid video reference");
            }
            auto& name = names[slot];
            if (arena.base) require(desc != "-", "mapped input needs full samples");
            if (desc != "-") {
                media::Sample sample;
                media::ClockMap clock{};
                int64_t epoch, seq, num, den;
                bool lost = desc.substr(0, 4) == "gap ";
                fields(lost ? desc.substr(4) : desc, sample.source, epoch, seq, sample.pts_ns, clock.pts_origin_ns,
                       clock.show_origin_ns, num, den);
                require(epoch >= 0 && seq >= 0 && num > 0 && num <= 1000000000 &&
                        den > 0 && den <= 1000000000 && sample.pts_ns >= 0 &&
                        clock.pts_origin_ns >= 0 && clock.show_origin_ns >= 0, "invalid sample clock");
                sample.epoch = epoch;
                sample.sequence = seq;
                clock.rate_num = uint32_t(num);
                clock.rate_den = uint32_t(den);
                sample.show_ns = clock.to_show(sample.pts_ns);
                if (name.empty()) {
                    require(sample.source.size() <= 48 && sample.source != "-" && sample.source != "gap" &&
                            std::find(names.begin(), names.end(), sample.source) == names.end(),
                            "invalid or duplicate source");
                    name = sample.source;
                }
                const auto inline_size = cached || lost ? size_t(0) : fmt.video_size(data);
                require(sample.source == name && (lost || data.size() >= inline_size + fmt.sound),
                        "source changed or sample truncated");
                if (arena.base) {
                    require(seq == i, "mapped input sequence mismatch");
                    images[slot][i % arena.count] = lost ? nullptr : cached ? cached->data() :
                        reinterpret_cast<const uint8_t*>(data.data());
                } else if (!lost) {
                    if (cached) sample.bgra = *cached;
                    else {
                        // Concordia accounts in complete BGRA words. The
                        // private alignment padding is never transmitted.
                        sample.bgra.resize((inline_size + 3) & ~size_t(3));
                        std::memcpy(sample.bgra.data(), data.data(), inline_size);
                    }
                }
                if (lost) {
                    // A gap occupies a clock slot and invalidates the picture.
                    sample.pcm.resize(2);
                } else {
                    sample.pcm.resize(fmt.sound / 2);
                    std::memcpy(sample.pcm.data(), data.data() + inline_size, fmt.sound);
                    data.remove_prefix(inline_size + fmt.sound);
                }
                sources->push(std::move(sample));
            }
            require(!name.empty(), "all inputs must register on first frame");
            auto& p = picks[slot];
            p = sources->select(name, now, int64_t(fmt.age_ms) * 1000000);
            cursors << ';' << name << '=';
            if (!p.sample) {
                missing |= 1u << slot;
                cursors << "missing";
                continue;
            }
            const auto& s = *p.sample;
            const auto* picture = arena.base ? images[slot][s.sequence % arena.count] :
                                  s.bgra.empty() ? nullptr : s.bgra.data();
            if (picture) ins[slot] = {picture, p.repeated ? nullptr : s.pcm.data()};
            else {
                missing |= 1u << slot;
                cursors << "gap,";
            }
            cursors << s.epoch << ',' << s.sequence << ',' << s.pts_ns << ',' << s.show_ns
                    << ',' << p.repeated << ',' << p.skipped;
        }
        require(data.empty(), "trailing sample bytes");
        size_t size = (1+fmt.view)*fmt.max_plane() + fmt.sound;
        if (arena.base) require(size == arena.output_size, "invalid arena output");
        else bytes.resize(size);
        char* dest = arena.base ? arena.result() : bytes.data();
        auto* plane = reinterpret_cast<uint8_t*>(dest);
        std::string output_hash;
        if (fmt.rows) {
            size = mix::render_rows(fmt.width, fmt.height, 48000/fmt.fps, ins, route.state,
                                    fmt.view != 0, plane, size, output);
            output_hash = MediaHash(View(dest, size)).finish();
            if (!arena.base) bytes.resize(size);
        } else {
            output_hash = renders.render(fmt, ins, route.state, clips, plane, size, output);
        }

        continuum::EventInput e;
        e.type = changed && (first_event || before != route.state.program) ? continuum::EventType::Take :
                 changed ? continuum::EventType::Mutation : continuum::EventType::Marker;
        e.output_id = "PGM";
        e.media_time_ns = now;
        e.wall_time_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                            std::chrono::system_clock::now().time_since_epoch()).count();
        e.intent_id = std::to_string(route.intent);
        e.source_id = names[route.state.program];
        std::ostringstream payload;
        payload << route.encode() << ";format=" << format << ";frame=" << i
                << (fmt.rows ? ";rows=1" : "") << ";tally=" << output.program_tally << ',' << output.preview_tally
                << ";missing=" << missing << ";input=" << input_hash.finish() << ";output=" << output_hash
                << ";cursors" << cursors.str();
        e.payload = payload.str();
        if (expected)
            require(expected->payload == e.payload && expected->type == e.type &&
                    expected->media_time_ns == now && expected->source_id == e.source_id &&
                    expected->intent_id == e.intent_id && expected->output_id == e.output_id,
                    "reconstruction diverged");
        const auto through = journal.append(i, e);
        first_event = false;
        const std::string prefix = arena.lead ? "PGQ5 " + std::to_string(through) + " " :
                                   (fmt.rows ? "PGR5 " : "PGM5 ");
        const std::string reply = prefix + std::to_string(i) + " " + format +
                                  (fmt.rows ? " " + std::to_string(size) : "") + "\n" + e.payload + "\n";
        const uint32_t length = uint32_t(reply.size()+(arena.base ? 0 : bytes.size()));
        std::cout.write(reinterpret_cast<const char*>(&length),4);
        std::cout.write(reply.data(),reply.size());
        if (!arena.base) std::cout.write(bytes.data(),bytes.size());
        std::cout.flush();
        require(bool(std::cout), "output closed");
    }
};
} // namespace


int main(int argc, char **argv) {
    try {
        require((argc == 3 || (argc == 5 && (View(argv[3]) == "--restore" || View(argv[3]) == "--resume-at"))) &&
                View(argv[1]) == "--journal", "usage: pulsar-cell --journal NEW_FILE [--restore FILE | --resume-at INDEX]");
#ifdef _WIN32
        require(_setmode(_fileno(stdin),_O_BINARY) != -1 &&
                _setmode(_fileno(stdout),_O_BINARY) != -1, "binary mode unavailable");
#endif
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        continuum::LoadResult history;
        int64_t index = 0;
        if (argc == 5 && View(argv[3]) == "--resume-at") {
            const auto end = argv[4] + std::strlen(argv[4]);
            const auto parsed = std::from_chars(argv[4], end, index);
            require(parsed.ec == std::errc{} && parsed.ptr == end && index > 0, "invalid checkpoint");
        } else if (argc == 5) {
            history = continuum::load_journal(argv[4], false);
            require(!history.torn_tail && !history.events.empty(), "incomplete restore journal");
        }
        continuum::JournalOptions opts;
        opts.create_new = true;
        Arena arena(argv[2]);
        opts.fsync_each_append = arena.lead == 0;
        require(!arena.lead || index <= arena.total - arena.lead, "invalid pipelined restore");
        // Validate the entire source chain and the announced show length
        // before opening a destination journal or answering PRIME5.
        require(!arena.lead || history.events.empty() ||
                history.events.size() == static_cast<size_t>(arena.total),
                "restore journal length differs from show");
        auto journal = continuum::Journal::open(argv[2], opts);
#ifdef _WIN32
        // Only the mixing thread joins Playback. The journal writer keeps
        // normal scheduling and still gates every release on its flush.
        struct Playback {
            DWORD task = 0;
            HANDLE handle = nullptr;
            ~Playback() { if (handle) AvRevertMmThreadCharacteristics(handle); }
        } playback;
        if (arena.lead)
            playback.handle = AvSetMmThreadCharacteristicsW(L"Playback", &playback.task);
#endif
        CommitQueue commits(journal, arena, index);
        Cell engine(commits, history.events);
        std::string request;
        const auto first = index;
        int64_t drained = 0;
        bool prepared = false;
        for (;;) {
            uint32_t length = 0;
            if (!std::cin.read(reinterpret_cast<char*>(&length), 4)) {
                require(std::cin.eof() && std::cin.gcount() == 0 && !std::cin.bad(), "short prefix");
                break;
            }
            require(length && length <= limit, "packet size out of range");
            request.resize(length);
            require(bool(std::cin.read(request.data(), length)), "short frame");
            if (!index && !prepared && request == "PRIME5") {
                // Force the hash provider and journal to be ready before
                // Studio starts the clock. This is not a frame or an intent.
                (void)digest(request);
#ifdef _WIN32
                if (GetPriorityClass(GetCurrentProcess()) == NORMAL_PRIORITY_CLASS)
                    SetPriorityClass(GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS);
                if (!playback.handle) SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL);
#endif
                prepared = true;
                std::cout.write(reinterpret_cast<const char*>(&length), 4);
                std::cout.write(request.data(), length);
                std::cout.flush();
                require(bool(std::cout), "prepare reply closed");
                continue;
            }
            if (arena.lead && index == arena.total) {
                const auto release = index - arena.lead + drained;
                require(drained < arena.lead && request == "PGD5 " + std::to_string(release),
                        "invalid journal drain");
                commits.wait_for(release);
                ++drained;
                std::cout.write(reinterpret_cast<const char*>(&length), 4);
                std::cout.write(request.data(), length);
                std::cout.flush();
                require(bool(std::cout), "drain reply closed");
                continue;
            }
            require(history.events.empty() || size_t(index) < history.events.size(), "restore input exceeds history");
            engine.render(index, arena.input(index, request), arena);
            ++index;
        }
        require(size_t(index) >= history.events.size(), "incomplete reconstruction");
        require(!arena.lead || (index == arena.total && drained == arena.lead), "incomplete pipelined show");
        std::cerr << "{\"committed\":" << index - first << "}\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "pulsar-cell: " << e.what() << '\n';
        return 1;
    }
}
