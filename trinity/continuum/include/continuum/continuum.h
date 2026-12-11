// Continuum MVP — causal show journal (Pulsar Trinity).
// Orion decides; Continuum only records intent/execution and replays it.
// Standalone module: no dependency on Pulsar, Orion, LSDP or Blue.
#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace continuum {

enum class EventType { Take, Mutation, Marker, OutputStart, OutputEnd, Discontinuity };
std::string to_string(EventType t);
EventType event_type_from_string(const std::string& s);  // throws on unknown

struct EventInput {
    int64_t media_time_ns = 0;   // show/media clock, non-decreasing
    int64_t wall_time_ns = 0;    // wall clock (unix ns), supplied by caller
    EventType type = EventType::Marker;
    std::string intent_id;       // decision/intent this event belongs to (may be empty)
    std::string output_id;       // e.g. "PGM" (may be empty)
    std::string source_id;       // e.g. "CAM07" (may be empty)
    std::string payload;         // free-form, caller-defined (e.g. "scene=wide")
};

struct Event {
    uint64_t seq = 0;            // monotone, starts at 0, no gaps
    int64_t media_time_ns = 0;
    int64_t wall_time_ns = 0;
    EventType type = EventType::Marker;
    std::string intent_id, output_id, source_id, payload;
    std::string prev_hash;       // hex sha256 of previous event, genesis = 64 '0'
    std::string hash;            // hex sha256 over canonical encoding incl. prev_hash
};

std::string sha256_hex(const std::string& data);
std::string canonical_line(const Event& e);  // exact on-disk line, without trailing '\n'

struct LoadResult {
    std::vector<Event> events;
    uint64_t torn_bytes = 0;     // incomplete tail bytes (crash mid-append)
    bool torn_tail = false;
};
// Validates seq continuity, media monotonicity and the hash chain.
// A torn (unterminated) final line is reported, and truncated from the file
// when recover_truncate is true. Any invalid complete line throws.
LoadResult load_journal(const std::string& path, bool recover_truncate);

struct JournalOptions { bool fsync_each_append = true; };

class Journal {
  public:
    // Opens (creating if needed), recovers a torn tail, resumes seq/chain.
    static Journal open(const std::string& path, JournalOptions opts = {});
    Event append(const EventInput& in);  // single write() + optional fsync
    const std::vector<Event>& events() const { return events_; }
    std::string head_hash() const;
    std::string sequence_hash() const;   // sha256 over concatenated event hashes
    uint64_t recovered_torn_bytes() const { return recovered_torn_bytes_; }
    // Deterministic replay cursor: inclusive bounds, -1 = unbounded.
    std::vector<Event> replay(int64_t from_seq = -1, int64_t to_seq = -1,
                              int64_t from_media_ns = -1, int64_t to_media_ns = -1) const;
  private:
    std::string path_;
    JournalOptions opts_;
    std::vector<Event> events_;
    uint64_t recovered_torn_bytes_ = 0;
    int fd_ = -1;
  public:
    ~Journal();
    Journal(Journal&& o) noexcept;
    Journal& operator=(Journal&&) = delete;
    Journal(const Journal&) = delete;
    Journal& operator=(const Journal&) = delete;
  private:
    Journal() = default;
};

// --- EDL (CMX3600-style) -------------------------------------------------
struct Segment {
    std::string source_id, output_id;
    int64_t in_frame = 0, out_frame = 0;  // record timeline, [in, out)
    uint64_t take_seq = 0;
};
// One segment per Take, ending at the next Take on the same output, else at
// OutputEnd / last event. Media times are rounded to the nearest frame.
std::vector<Segment> segments_from_events(const std::vector<Event>& events, int fps);
std::string export_edl(const std::vector<Event>& events, int fps, const std::string& title);
std::vector<Segment> parse_edl(const std::string& text, int fps);  // round-trip reader

}  // namespace continuum
