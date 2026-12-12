// Continuum unit tests (no framework: exit code + line per check).
#include "continuum/continuum.h"
#include <cstdio>
#include <fstream>
#include <iostream>
#include <thread>
#include <filesystem>
#include <random>
#ifndef _WIN32
#include <sys/stat.h>
#include <unistd.h>
#endif
using namespace continuum;
static int failures = 0;
#define CHECK(cond, name) do { bool ok = (cond); \
    std::printf("%s %s\n", ok ? "PASS" : "FAIL", name); if (!ok) failures++; } while (0)

static EventInput ev(int64_t frame, EventType t, const std::string& src = "",
                     const std::string& payload = "") {
    EventInput in; in.media_time_ns = frame * 40000000LL;
    in.wall_time_ns = 1765483200000000000LL + in.media_time_ns;
    in.type = t; in.output_id = "PGM"; in.source_id = src; in.payload = payload;
    return in;
}
int main() {
    namespace fs = std::filesystem;
    const auto temp = fs::temp_directory_path() / ("continuum-" + std::to_string(std::random_device{}()));
    if (!fs::create_directory(temp)) return 1;
    const auto root = temp.generic_string();
    CHECK(sha256_hex("") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "sha256 empty"); // pragma: allowlist secret
    CHECK(sha256_hex("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", "sha256 abc"); // pragma: allowlist secret
    const std::string path = root + "/continuum_test.journal";
    std::remove(path.c_str());
    std::string seq_hash;
    {
        Journal j = Journal::open(path);
        j.append(ev(0, EventType::OutputStart));
        auto in = ev(1, EventType::Take, "CAM07", "transition=cut\tweird\npayload%");
        in.intent_id = "take-0"; j.append(in);
        j.append(ev(50, EventType::Marker, "", "marker=beat"));
        j.append(ev(51, EventType::Take, "CAM03"));
        j.append(ev(100, EventType::OutputEnd));
        seq_hash = j.sequence_hash();
        CHECK(j.events().size() == 5 && j.events()[4].seq == 4, "seq monotone");
        CHECK(j.events()[1].prev_hash == j.events()[0].hash, "hash chain link");
        CHECK(j.replay(1, 2).size() == 2, "replay cursor seq");
        CHECK(j.replay(-1, -1, 50LL*40000000, -1).size() == 3, "replay cursor media");
        bool threw = false;
        try { j.append(ev(10, EventType::Marker)); } catch (...) { threw = true; }
        CHECK(threw, "media regression rejected");
    }
    {   // reopen: identical replay, escaping round-trip
        Journal j = Journal::open(path);
        CHECK(j.sequence_hash() == seq_hash, "reopen sequence hash identical");
        CHECK(j.events()[1].payload == "transition=cut\tweird\npayload%", "payload escaping round-trip");
        auto segs = segments_from_events(j.events(), 25);
        CHECK(segs.size() == 2 && segs[0].source_id == "CAM07" && segs[0].in_frame == 1 &&
              segs[0].out_frame == 51 && segs[1].out_frame == 100, "segments from takes");
        auto rt = parse_edl(export_edl(j.events(), 25, "T"), 25);
        CHECK(rt.size() == 2 && rt[0].source_id == "CAM07" && rt[0].output_id == "PGM" &&
              rt[0].in_frame == 1 && rt[0].out_frame == 51 && rt[1].take_seq == 3, "EDL round-trip");
    }
    {   // torn tail: partial line appended (crash mid-write), then recovery
        std::ofstream f(path, std::ios::app); f << "v1\t5\t4040000000\tpartial-no-newline";
        f.close();
        LoadResult lr = load_journal(path, false);
        CHECK(lr.torn_tail && lr.events.size() == 5, "torn tail detected, valid prefix kept");
        Journal j = Journal::open(path);  // truncates torn tail
        CHECK(j.recovered_torn_bytes() > 0 && j.events().size() == 5, "recovery truncates torn tail");
        j.append(ev(101, EventType::Marker, "", "marker=after-crash"));
        CHECK(j.events().back().seq == 5, "append resumes seq after recovery");
    }
    {   // corruption in a complete line must be detected, never silently kept
        std::ifstream in(path); std::string data((std::istreambuf_iterator<char>(in)),
                                                  std::istreambuf_iterator<char>());
        size_t pos = data.find("CAM07"); data[pos] = 'X';
        in.close();
        std::ofstream out(path, std::ios::trunc | std::ios::binary); out << data; out.close();
        bool threw = false;
        try { load_journal(path, false); } catch (...) { threw = true; }
        CHECK(threw, "middle corruption detected via hash chain");
    }

    // --- v2 hardening / retention (complete pass 2026-12-11) ---
    {
        const std::string p2 = root + "/continuum_test2.journal";
        std::remove(p2.c_str());
        Journal j = Journal::open(p2);
#ifndef _WIN32
        struct stat st; ::stat(p2.c_str(), &st);
        CHECK((st.st_mode & 0777) == 0600, "journal created 0600");
#endif
        bool threw = false;
        try { Journal j2 = Journal::open(p2); } catch (...) { threw = true; }
        CHECK(threw, "second concurrent writer refused (flock)");
        threw = false;
        auto big = ev(0, EventType::Marker, "", std::string(kMaxPayload + 1, 'x'));
        try { j.append(big); } catch (...) { threw = true; }
        CHECK(threw, "oversized payload rejected");
        threw = false;
        auto ctl = ev(0, EventType::Marker, "", std::string("a\x1f" "b"));
        try { j.append(ctl); } catch (...) { threw = true; }
        CHECK(threw, "0x1f control char rejected");
        threw = false;
        try { j.append(ev(0, EventType::Intent)); } catch (...) { threw = true; }
        CHECK(threw, "intent without intent_id rejected");
        auto intent = ev(0, EventType::Intent, "CAM07", "action=take");
        intent.intent_id = "orion-1"; j.append(intent);
        auto take = ev(1, EventType::Take, "CAM07"); take.intent_id = "orion-1";
        j.append(take);
        CHECK(j.events()[0].format_version == 2, "new appends are v2");
        // concurrent appends from threads: seq stays gapless
        std::vector<std::thread> th;
        for (int t = 0; t < 4; t++)
            th.emplace_back([&j, t] {
                for (int i = 0; i < 50; i++) {
                    auto m = ev(2, EventType::Mutation, "", "t=" + std::to_string(t));
                    j.append(m);
                }
            });
        for (auto& t : th) t.join();
        CHECK(j.events().size() == 202 && j.events().back().seq == 201,
              "threaded appends gapless");
    }
#ifndef _WIN32
    {   // symlink at journal path refused
        const std::string target = root + "/continuum_symlink_target.journal";
        const std::string link = root + "/continuum_symlink.journal";
        std::remove(target.c_str()); std::remove(link.c_str());
        { Journal j = Journal::open(target); j.append(ev(0, EventType::Marker)); }
        ::symlink(target.c_str(), link.c_str());
        bool threw = false;
        try { Journal j = Journal::open(link); } catch (...) { threw = true; }
        CHECK(threw, "symlink journal path refused");
        threw = false;
        try { load_journal(link, false); } catch (...) { threw = true; }
        CHECK(threw, "symlink journal load refused");
    }
#endif
    {   // v1 journal (MVP format) still loads and continues in v2
        const std::string p1 = root + "/continuum_v1.journal";
        std::remove(p1.c_str());
        std::string prev(64, '0');
        std::string pre = prev + "\x1f" "0" "\x1f" "0" "\x1f" "1765483200000000000"
                          "\x1f" "output_start" "\x1f" "\x1f" "PGM" "\x1f" "\x1f" "output=PGM";
        std::string h = sha256_hex(pre);
        { std::ofstream f(p1, std::ios::binary);
          f << "v1\t0\t0\t1765483200000000000\toutput_start\t\tPGM\t\toutput=PGM\t"
            << prev << "\t" << h << "\n"; }
        LoadResult lr = load_journal(p1, false);
        CHECK(lr.events.size() == 1 && lr.events[0].format_version == 1 &&
              canonical_line(lr.events[0]).rfind("v1\t", 0) == 0,
              "v1 journal loads, byte-replayable");
        {
        Journal j = Journal::open(p1);
        j.append(ev(1, EventType::Take, "CAM07"));
        CHECK(j.events()[1].format_version == 2 &&
              j.events()[1].prev_hash == h, "v1 journal continues in v2, chain intact");
        }
        // strict parsing: non-canonical number / bad escape rejected
        std::string data; { std::ifstream in(p1); data.assign(
            std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()); }
        std::string badnum = data; badnum.replace(badnum.find("\t0\t0\t"), 5, "\t00\t0\t");
        { std::ofstream f(p1, std::ios::trunc | std::ios::binary); f << badnum; }
        bool threw = false;
        try { load_journal(p1, false); } catch (...) { threw = true; }
        CHECK(threw, "non-canonical number rejected");
    }
    {   // compaction split + manifest + prune + anchored verify + tamper
        const std::string dir = root + "/continuum_retention";
        fs::create_directory(dir);
        const std::string jp = dir + "/show.journal";
        {
            Journal j = Journal::open(jp, {false});
            for (int i = 0; i < 100; i++)
                j.append(ev(i, i % 10 == 0 ? EventType::Take : EventType::Mutation,
                            "CAM07", "i=" + std::to_string(i)));
        }
        auto infos = compact_split(jp, 60, dir + "/segment-0-59.journal");
        CHECK(infos.size() == 2 && infos[0].count == 60 && infos[1].count == 40 &&
              infos[1].first_seq == 60, "compact_split counts");
        Manifest m; m.segments = infos;
        write_manifest(jp + ".manifest", m);
        CHECK(verify_manifest(dir, read_manifest(jp + ".manifest")) == 100,
              "manifest verifies across split");
        Anchor a; a.present = true; a.first_seq = 60;
        a.prev_hash = infos[0].head_hash; a.min_media_ns = infos[0].last_media_ns;
        CHECK(load_journal(jp, false, a).events.size() == 40,
              "suffix anchored load");
        bool threw = false;
        Anchor wrong = a; wrong.prev_hash = std::string(64, '0');
        try { load_journal(jp, false, wrong); } catch (...) { threw = true; }
        CHECK(threw, "wrong anchor rejected");
        Manifest pruned = prune_segments(dir, jp + ".manifest", 1);
        CHECK(pruned.segments[0].pruned &&
              !fs::exists(dir + "/segment-0-59.journal"),
              "prune deletes oldest, keeps anchor");
        CHECK(verify_manifest(dir, read_manifest(jp + ".manifest")) == 40,
              "retained chain verifies after prune");
        // tamper retained segment -> manifest verify must fail
        { std::fstream f(jp, std::ios::in | std::ios::out);
          f.seekp(20); f.put('9'); }
        threw = false;
        try { verify_manifest(dir, read_manifest(jp + ".manifest")); }
        catch (...) { threw = true; }
        CHECK(threw, "tampered retained segment detected");
        // path traversal in manifest rejected
        Manifest evil = m; evil.segments[0].file = "../etc/passwd";
        threw = false;
        try { write_manifest(dir + "/evil.manifest", evil); } catch (...) { threw = true; }
        CHECK(threw, "manifest path traversal rejected");
    }
    {
        const auto file = root + "/bounded.journal";
        JournalOptions options;
        options.create_new = true;
        {
            auto j = Journal::open(file, options);
            auto first = j.append(ev(4, EventType::Marker));
            j.forget_prefix();
            j.forget_prefix();
            CHECK(j.events().empty() && j.next_seq() == 1 && j.head_hash() == first.hash,
                  "eviction keeps the current anchor");
            bool rejected = false;
            try { j.append(ev(1, EventType::Marker)); } catch (...) { rejected = true; }
            CHECK(rejected, "eviction cannot hide time regression");
            auto next = j.append(ev(5, EventType::Marker));
            CHECK(next.seq == 1 && next.prev_hash == first.hash, "chain after eviction");
        }
        bool rejected = false;
        try { auto j = Journal::open(file, options); } catch (...) { rejected = true; }
        CHECK(rejected && load_journal(file, false).events.size() == 2,
              "create_new cannot truncate or reopen a production journal");
    }
    fs::remove_all(temp);
    std::printf(failures ? "FAILURES=%d\n" : "ALL PASS\n", failures);
    return failures ? 1 : 0;
}
