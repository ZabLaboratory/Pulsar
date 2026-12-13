// continuum_tool — CLI over the Continuum journal (proof/demo surface).
//   append-many <journal> <count> [--no-fsync] [--ack] [--payload-bytes N]
//   resume-append <journal> <count>          (markers continuing seq/chain)
//   verify <journal>                         (read-only, reports torn tail)
//   salvage <inputs.pcf> <journal> <new_directory> [--frames N]
//   replay <journal> [--from-seq N] [--to-seq N] [--from-media-ns N] [--to-media-ns N]
//   export-edl <journal> <out.edl> [--fps 25]
//   parse-edl <in.edl> [--fps 25]
//   compact <journal> <keep_from_seq> <archive> <manifest>
//   verify-manifest <dir> <manifest>
//   prune <dir> <manifest> <keep_segments>
//   verify-anchored <journal> <first_seq> <prev_hash> <min_media_ns>
//   inputs-v1 NEW PROFILE BASIS_SHA256      (stdin input orders)
//   timeline-v1 BASE [--load PLAN] [--save NEW_PLAN] (private pipes)
#include "timeline.h"
#include "continuum/continuum.h"
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <filesystem>
#include <stdexcept>
#include <iostream>
#include <sstream>
using namespace continuum;

void salvage(const char* inputs, const char* journal, const char* destination, const char* cap);

static EventInput scenario_event(int64_t i, int64_t count, size_t payload_bytes) {
    EventInput in;
    in.media_time_ns = i * 40000000LL;                    // 25 fps frame grid
    in.wall_time_ns = 1765483200000000000LL + in.media_time_ns;  // fixed: deterministic
    in.output_id = "PGM";
    if (i == 0) { in.type = EventType::OutputStart; in.payload = "output=PGM;format=1080p25"; }
    else if (i == count - 1) { in.type = EventType::OutputEnd; in.payload = "output=PGM"; }
    else if (i == count / 2) { in.type = EventType::Discontinuity; in.source_id = "CAM07";
                               in.payload = "reason=source_resync;epoch=2"; }
    else if (i % 50 == 1) {
        in.type = EventType::Take;
        in.source_id = (i / 50) % 2 ? "CAM03" : "CAM07";
        in.intent_id = "take-" + std::to_string(i / 50);
        in.payload = "transition=cut;frame=" + std::to_string(i);
    } else if (i % 37 == 0) { in.type = EventType::Marker; in.payload = "marker=beat-" + std::to_string(i); }
    else { in.type = EventType::Mutation; in.intent_id = "mut-" + std::to_string(i);
           in.payload = "scene=wide;gain_db=-" + std::to_string(i % 12); }
    if (payload_bytes > in.payload.size())
        in.payload += ";" + std::string(payload_bytes - in.payload.size() - 1, 'x');
    return in;
}
static bool has(int argc, char** argv, const char* f) {
    for (int i = 0; i < argc; i++) if (std::string(argv[i]) == f) return true;
    return false;
}
static int64_t opt_ll(int argc, char** argv, const char* f, int64_t dflt) {
    for (int i = 0; i + 1 < argc; i++)
        if (std::string(argv[i]) == f) return std::stoll(argv[i + 1]);
    return dflt;
}
static void print_stats(const Journal& j, std::vector<double> lat_us) {
    std::sort(lat_us.begin(), lat_us.end());
    auto pct = [&](double p) {
        return lat_us.empty() ? 0.0 : lat_us[size_t(p * (lat_us.size() - 1))];
    };
    std::printf("count=%zu head=%s sequence_hash=%s recovered_torn_bytes=%llu\n",
                j.events().size(), j.head_hash().c_str(), j.sequence_hash().c_str(),
                (unsigned long long)j.recovered_torn_bytes());
    if (!lat_us.empty())
        std::printf("append_latency_us p50=%.1f p95=%.1f max=%.1f n=%zu\n",
                    pct(0.50), pct(0.95), lat_us.back(), lat_us.size());
}

int main(int argc, char** argv) {
    if (argc < 3) { std::fprintf(stderr, "usage: see header comment\n"); return 2; }
    std::string cmd = argv[1], path = argv[2];
    namespace fs = std::filesystem;
    int required = 3;
    if (cmd == "compact" || cmd == "verify-anchored") required = 6;
    else if (cmd == "prune") required = 5;
    else if (cmd == "append-many" || cmd == "resume-append" ||
             cmd == "export-edl" || cmd == "verify-manifest") required = 4;
    if (argc < required) { std::fprintf(stderr, "missing arguments for %s\n", cmd.c_str()); return 2; }
    try {
        if ((cmd == "verify" || cmd == "verify-anchored" || cmd == "replay" ||
             cmd == "export-edl" || cmd == "parse-edl" || cmd == "compact") &&
            !fs::is_regular_file(path)) throw std::runtime_error("input file missing");
        auto read_events = [&] {
            auto lr = load_journal(path, false);
            if (lr.torn_tail) throw std::runtime_error("torn journal, verify before recovery");
            return std::move(lr.events);
        };
        auto fps = [&] {
            auto value = opt_ll(argc, argv, "--fps", 25);
            if (value <= 0 || value > 99) throw std::runtime_error("EDL fps must be in 1..99");
            return int(value);
        };
        if (cmd == "inputs-v1" || cmd == "timeline-v1") {
            timeline::run(argc, argv);
        } else if (cmd == "salvage") {
            if (argc != 5 && !(argc == 7 && std::string(argv[5]) == "--frames")) {
                std::fprintf(stderr, "usage: salvage INPUTS JOURNAL NEW_DIR [--frames N]\n");
                return 2;
            }
            salvage(argv[2], argv[3], argv[4], argc == 7 ? argv[6] : nullptr);
        } else if (cmd == "append-many" || cmd == "resume-append") {
            int64_t count = std::stoll(argv[3]);
            JournalOptions opts; opts.fsync_each_append = !has(argc, argv, "--no-fsync");
            Journal j = Journal::open(path, opts);
            int64_t base_media = j.events().empty() ? 0
                                 : j.events().back().media_time_ns + 40000000LL;
            std::vector<double> lat;
            for (int64_t i = 0; i < count; i++) {
                EventInput in = (cmd == "append-many")
                    ? scenario_event(i, count, size_t(opt_ll(argc, argv, "--payload-bytes", 0)))
                    : EventInput{};
                if (cmd == "resume-append") {
                    in.type = EventType::Marker; in.output_id = "PGM";
                    in.media_time_ns = base_media + i * 40000000LL;
                    in.wall_time_ns = 1765483200000000000LL + in.media_time_ns;
                    in.payload = "marker=resumed-" + std::to_string(i);
                }
                auto t0 = std::chrono::steady_clock::now();
                Event e = j.append(in);
                auto t1 = std::chrono::steady_clock::now();
                lat.push_back(std::chrono::duration<double, std::micro>(t1 - t0).count());
                if (has(argc, argv, "--ack")) { std::printf("ACK %llu\n", (unsigned long long)e.seq); std::fflush(stdout); }
            }
            print_stats(j, lat);
        } else if (cmd == "verify") {
            LoadResult lr = load_journal(path, false);
            std::string all; for (auto& e : lr.events) all += e.hash;
            std::printf("count=%zu head=%s sequence_hash=%s torn_tail=%d torn_bytes=%llu\n",
                        lr.events.size(),
                        lr.events.empty() ? std::string(64, '0').c_str() : lr.events.back().hash.c_str(),
                        sha256_hex(all).c_str(), lr.torn_tail ? 1 : 0,
                        (unsigned long long)lr.torn_bytes);
        } else if (cmd == "replay") {
            auto events = read_events();
            for (auto& e : replay_range(events, opt_ll(argc, argv, "--from-seq", -1),
                                    opt_ll(argc, argv, "--to-seq", -1),
                                    opt_ll(argc, argv, "--from-media-ns", -1),
                                    opt_ll(argc, argv, "--to-media-ns", -1)))
                std::cout << canonical_line(e) << "\n";
        } else if (cmd == "export-edl") {
            auto events = read_events();
            const auto rate = fps();
            const auto text = export_edl(events, rate, "CONTINUUM");
            if (fs::exists(argv[3]) && fs::equivalent(path, argv[3]))
                throw std::runtime_error("output aliases journal");
            std::ofstream out(argv[3]);
            out << text;
            out.close();
            if (!out) throw std::runtime_error("cannot write EDL");
            std::printf("segments=%zu\n", segments_from_events(events, rate).size());
        } else if (cmd == "parse-edl") {
            std::ifstream in(path);
            if (!in) throw std::runtime_error("cannot open EDL");
            std::stringstream ss; ss << in.rdbuf();
            for (auto& s : parse_edl(ss.str(), fps()))
                std::printf("segment source=%s output=%s in_frame=%lld out_frame=%lld take_seq=%llu\n",
                            s.source_id.c_str(), s.output_id.c_str(), (long long)s.in_frame,
                            (long long)s.out_frame, (unsigned long long)s.take_seq);
        } else if (cmd == "compact") {
            if ((fs::exists(argv[4]) && fs::equivalent(path, argv[4])) ||
                (fs::exists(argv[5]) && fs::equivalent(path, argv[5])) ||
                fs::weakly_canonical(argv[4]) == fs::weakly_canonical(argv[5]) ||
                (fs::exists(argv[4]) && fs::exists(argv[5]) && fs::equivalent(argv[4], argv[5])))
                throw std::runtime_error("journal, archive and manifest must be distinct");
            auto infos = compact_split(path, std::stoull(argv[3]), argv[4]);
            Manifest m; m.segments = infos;
            write_manifest(argv[5], m);
            for (auto& si : infos)
                std::printf("segment file=%s first_seq=%llu last_seq=%llu count=%llu head=%s file_sha256=%s\n",
                            si.file.c_str(), (unsigned long long)si.first_seq,
                            (unsigned long long)si.last_seq, (unsigned long long)si.count,
                            si.head_hash.c_str(), si.file_sha256.c_str());
        } else if (cmd == "verify-manifest") {
            Manifest m = read_manifest(argv[3]);
            uint64_t n = verify_manifest(path, m);
            std::printf("manifest_ok segments=%zu verified_events=%llu\n",
                        m.segments.size(), (unsigned long long)n);
        } else if (cmd == "prune") {
            Manifest m = prune_segments(path, argv[3], size_t(std::stoull(argv[4])));
            size_t pruned = 0; for (auto& si : m.segments) if (si.pruned) pruned++;
            std::printf("pruned_segments=%zu retained_segments=%zu\n", pruned,
                        m.segments.size() - pruned);
        } else if (cmd == "verify-anchored") {
            Anchor a; a.present = true; a.first_seq = std::stoull(argv[3]);
            a.prev_hash = argv[4]; a.min_media_ns = std::stoll(argv[5]);
            LoadResult lr = load_journal(path, false, a);
            std::printf("anchored_ok count=%zu first_seq=%llu torn_tail=%d\n",
                        lr.events.size(), (unsigned long long)lr.first_seq,
                        lr.torn_tail ? 1 : 0);
        } else { std::fprintf(stderr, "unknown command %s\n", cmd.c_str()); return 2; }
    } catch (const std::exception& e) {
        std::fprintf(stderr, "ERROR: %s\n", e.what());
        return 1;
    }
    return 0;
}
