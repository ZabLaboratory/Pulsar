// Offline recovery of Studio's retained PCF5R stream and one cell chain.
// Read each source once. Never open a Journal writer over the originals.
#include "continuum/continuum.h"
#include <algorithm>
#include <array>
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string_view>

namespace {
namespace fs = std::filesystem;
using View = std::string_view;
using namespace continuum;
constexpr size_t packet_limit = 128u << 20;
constexpr uint64_t frame_limit = uint64_t(1) << 40;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

uint32_t le32(const char* data) {
    const auto p = reinterpret_cast<const unsigned char*>(data);
    return p[0] | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

// The journal hashes descriptors and media, excluding the packet header
// and request. The restore route is authoritative in the journal.
std::string media_digest(View samples) {
    if (samples.size() < (1u << 20)) return sha256_hex(std::string(samples));
    std::string hashes;
    for (size_t j = 0; j < 4; ++j) {
        const size_t a = j * samples.size() / 4, b = (j+1) * samples.size() / 4;
        hashes += sha256_hex(std::string(samples.substr(a, b-a)));
    }
    return sha256_hex(hashes);
}

View line(View& body) {
    auto n = body.find('\n');
    check(n && n < 2048, "missing or excessive PCF5R header");
    auto result = body.substr(0, n);
    check(result.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_ ") == View::npos,
          "invalid PCF5R header");
    body.remove_prefix(n + 1);
    return result;
}

template<class... T> void fields(View value, T&... values) {
    std::istringstream parser{std::string(value)};
    check(bool((parser >> ... >> values)) && parser.peek() == EOF, "invalid PCF5R fields");
}

struct Show {
    std::string format;
    int width{}, height{}, fps{}, slots{};
    std::array<std::string,8> names{};

    void set_format(View spec) {
        if (!format.empty()) {
            check(format == spec, "show format changed");
            return;
        }
        int ring, age, view;
        fields(spec, width, height, fps, slots, ring, age, view);
        check(width >= 8 && width <= 4096 && width%8 == 0 &&
              height >= 4 && height <= 2160 && height%4 == 0 &&
              fps > 0 && fps <= 120 && 48000%fps == 0 &&
              slots >= 1 && slots <= 8 && ring >= 2 && ring <= 240 &&
              age >= 0 && age <= 60000 && (view == 0 || view == 1), "invalid show format");
        const uint64_t plane = 4 + (height+7)/8 + width*height*4;
        const auto audio = 48000/fps*4;
        check((plane+audio+2048)*slots+4096 <= packet_limit &&
              (((plane+3) & ~uint64_t(3))+audio)*slots*ring <= (512u << 20), "show exceeds cell limits");
        format = spec;
    }

    View packet(View body, uint64_t frame) {
        const auto header = line(body);
        const auto prefix = "PCF5R " + std::to_string(frame) + " ";
        check(header.substr(0, prefix.size()) == prefix, "wrong PCF5R version or frame");
        set_format(header.substr(prefix.size()));
        line(body); // Recorded requests are ignored during restore.
        const auto samples = body;
        for (int j = 0; j < slots; ++j) {
            auto desc = line(body);
            if (desc == "-" && frame) continue;
            bool gap = desc.substr(0,4) == "gap ";
            if (gap) desc.remove_prefix(4);
            std::string name;
            int64_t epoch, seq, pts, origin, offset, num, den;
            fields(desc, name, epoch, seq, pts, origin, offset, num, den);
            check(epoch >= 0 && seq >= 0 && pts >= 0 && origin >= 0 && offset >= 0 &&
                  num > 0 && num <= 1000000000 && den > 0 && den <= 1000000000, "invalid PCF5R clock");
            if (!frame) {
                check(name != "-" && name != "gap" && name.size() <= 48 &&
                      std::find(names.begin(), names.end(), name) == names.end(), "invalid source name");
                names[j] = name;
            }
            check(name == names[j], "PCF5R source changed");
            if (gap) continue;
            size_t bytes = 4 + (height+7)/8;
            check(body.size() >= bytes && (body[4]&1) &&
                  (uint8_t(body[bytes-1]) >> ((height-1)%8 + 1)) == 0, "invalid scanline bitmap");
            for (int y = 0; y < height; ++y)
                if (body[4+y/8] & (1u << (y%8))) bytes += width*4;
            check(le32(body.data()) == bytes && body.size() >= bytes+48000/fps*4, "invalid plane or PCM length");
            body.remove_prefix(bytes+48000/fps*4);
        }
        check(body.empty(), "trailing PCF5R data");
        return samples;
    }

    void receipt(const Event& e, View samples) {
        const View payload = e.payload;
        const auto route = payload.find(';');
        const auto end = payload.find(';', route + 1);
        check(e.output_id == "PGM" && (e.type == EventType::Take || e.type == EventType::Mutation ||
              e.type == EventType::Marker) && route && route != View::npos && end != View::npos &&
              payload.substr(route,8) == ";format=" && end > route+8, "expected cell receipt");
        set_format(payload.substr(route+8, end-route-8));
        const auto tick = ";frame=" + std::to_string(e.seq) + ";rows=1;tally=";
        check(e.seq/fps < uint64_t(INT64_MAX / 1000000000), "show time overflow");
        const auto expected_ns = int64_t(e.seq/fps)*1000000000 + int64_t(e.seq%fps)*1000000000/fps;
        check(e.media_time_ns == expected_ns && payload.substr(end,tick.size()) == tick, "wrong cell tick");
        const auto input = payload.find(";input=", end+tick.size());
        check(input != View::npos && payload.find(";missing=",end+tick.size()) < input &&
              payload.substr(input+71,8) == ";output=" && payload.substr(input+143,9) == ";cursors;" &&
              payload.substr(input+7,64).find_first_not_of("0123456789abcdef") == View::npos &&
              payload.substr(input+79,64).find_first_not_of("0123456789abcdef") == View::npos,
              "invalid cell digests");
        if (!samples.empty())
            check(payload.substr(input+7,64) == media_digest(samples), "retained input digest mismatch");
    }
};

struct Source {
    std::ifstream file;
    uint64_t count = 0, torn = 0;
    explicit Source(const fs::path& path) {
        check(fs::is_regular_file(path), "expected regular file");
        file.open(path, std::ios::binary);
        check(file.is_open(), "cannot open recovery source");
        file.exceptions(std::ios::badbit);
    }

    bool packet(std::string& bytes) {
        bytes.resize(4);
        if (!file.read(bytes.data(),4)) {
            check(file.eof(), "input prefix read error");
            torn = file.gcount();
            return false;
        }
        const auto n = le32(bytes.data());
        check(n && n <= packet_limit, "PCF5R packet length out of range");
        bytes.resize(n+4);
        if (!file.read(bytes.data()+4,n)) {
            check(file.eof(), "input body read error");
            torn = 4 + file.gcount();
            return false;
        }
        ++count;
        return true;
    }

    bool record(std::string& bytes) {
        bytes.clear();
        char c;
        while (file.get(c)) {
            bytes += c;
            if (c == '\n') {
                ++count;
                return true;
            }
            check(bytes.size() <= kMaxLineBytes, "journal line too long");
        }
        check(file.eof(), "journal read error");
        torn = bytes.size();
        return false;
    }
};
} // namespace

void salvage(const char* inputs, const char* journal, const char* destination, const char* cap) {
    uint64_t limit = frame_limit;
    if (cap) {
        const char* end = cap + std::char_traits<char>::length(cap);
        const auto parsed = std::from_chars(cap, end, limit);
        check(parsed.ec == std::errc{} && parsed.ptr == end && limit && limit <= frame_limit,
              "invalid recovery frame limit");
    }
    Source media(inputs), chain(journal);
    check(!fs::equivalent(inputs,journal), "recovery sources alias");
    const fs::path dir(destination);
    const auto pcf = dir / "inputs.pcf", log = dir / "worker.journal";
    const auto partial = dir / "inputs.partial", pending = dir / "journal.partial";
    check(fs::create_directory(dir), "recovery directory already exists");
    uint64_t frame = 0, kept = 0;
    try {
        std::ofstream out, records;
        out.exceptions(std::ios::failbit | std::ios::badbit);
        records.exceptions(std::ios::failbit | std::ios::badbit);
        out.open(partial, std::ios::binary);
        records.open(pending, std::ios::binary);
        Show show;
        Anchor next;
        std::string bytes, record;
        bool have_media = true, have_record = true;
        for (;; ++frame) {
            have_media = have_media && media.packet(bytes);
            have_record = have_record && chain.record(record);
            if (!have_media && !have_record) break;
            check(frame < frame_limit, "show too long");
            View samples;
            if (have_media) samples = show.packet(View(bytes).substr(4),frame);
            if (have_record) show.receipt(verify_record(record,next), samples);
            if (have_media && have_record && frame < limit) {
                out.write(bytes.data(), bytes.size());
                records.write(record.data(), record.size());
                ++kept;
            }
        }
        check(kept != 0, "no matching complete frame");
        out.close();
        records.close();
        fs::rename(partial,pcf);
        fs::rename(pending,log);
    } catch (const std::exception& e) {
        std::error_code ec;
        for (const auto& file : {partial,pending,pcf,log,dir}) fs::remove(file, ec);
        throw std::runtime_error("recovery at frame " + std::to_string(frame) + ": " + e.what());
    }
    std::cout << "frames=" << kept << " input_frames=" << media.count << " journal_frames=" << chain.count
              << " input_torn_bytes=" << media.torn << " journal_torn_bytes=" << chain.torn
              << " on_air=unknown\n";
}
