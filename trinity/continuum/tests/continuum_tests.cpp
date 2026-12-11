// Continuum unit tests (no framework: exit code + line per check).
#include "continuum/continuum.h"
#include <cstdio>
#include <fstream>
#include <iostream>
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
    CHECK(sha256_hex("") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "sha256 empty");
    CHECK(sha256_hex("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", "sha256 abc");
    const std::string path = "/tmp/continuum_test.journal";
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
        std::ofstream out(path, std::ios::trunc); out << data; out.close();
        bool threw = false;
        try { load_journal(path, false); } catch (...) { threw = true; }
        CHECK(threw, "middle corruption detected via hash chain");
    }
    std::printf(failures ? "FAILURES=%d\n" : "ALL PASS\n", failures);
    return failures ? 1 : 0;
}
