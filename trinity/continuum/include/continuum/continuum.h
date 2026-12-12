// Continuum — causal show journal (Pulsar Trinity).
// The controller owns intent. This library records events without a controller dependency.
//
// Format v2 (this version writes v2, reads v1 and v2):
//   v1 hash preimage joined fields with 0x1f (ambiguous if a field contains
//   0x1f); v2 length-prefixes every field. v1 journals stay readable and
//   byte-replayable; new appends to a v1 journal continue in v2 (the chain
//   link prev_hash is format-independent).
#pragma once
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace continuum {

// Field caps (security review 2026-12-11): a journal line is bounded, so a
// hostile/buggy emitter cannot grow the journal or memory without limit.
constexpr size_t kMaxIntentId = 128;
constexpr size_t kMaxOutputId = 128;
constexpr size_t kMaxSourceId = 128;
constexpr size_t kMaxPayload = 8192;
constexpr size_t kMaxLineBytes = 16384;

enum class EventType {
    Intent,       // Orion decision, before execution (intent_id set)
    Take,         // engine executed a program change (commit)
    Mutation,     // engine state change (source update, transition, ...)
    Marker,       // operator/automation marker
    OutputStart, OutputEnd, Discontinuity,
    Abort,        // intent admitted but never executed / explicitly aborted
};
std::string to_string(EventType t);
EventType event_type_from_string(const std::string& s);  // throws on unknown

struct EventInput {
    int64_t media_time_ns = 0;   // show/media clock, non-decreasing, >= 0
    int64_t wall_time_ns = 0;    // wall clock (unix ns), supplied by caller
    EventType type = EventType::Marker;
    std::string intent_id;       // decision/intent this event belongs to (may be empty)
    std::string output_id;       // e.g. "PGM" (may be empty)
    std::string source_id;       // e.g. "CAM07" / scene name (may be empty)
    std::string payload;         // free-form, caller-defined (e.g. "scene=wide")
};

struct Event {
    uint64_t seq = 0;            // monotone, no gaps (may start > 0 in a rotated segment)
    int64_t media_time_ns = 0;
    int64_t wall_time_ns = 0;
    EventType type = EventType::Marker;
    std::string intent_id, output_id, source_id, payload;
    std::string prev_hash;       // hex sha256 of previous event, genesis = 64 '0'
    std::string hash;            // hex sha256 over canonical encoding incl. prev_hash
    int format_version = 2;      // on-disk line version (1 or 2)
};

std::string sha256_hex(const std::string& data);
std::string canonical_line(const Event& e);  // exact on-disk line, without trailing '\n'
// Throws std::runtime_error on any cap/control-character violation.
void validate_input(const EventInput& in);

// Anchor for a rotated/pruned segment: the first event must have
// seq == first_seq and prev_hash == prev_hash (head of the previous segment,
// retained in the retention manifest even after that segment is pruned).
struct Anchor {
    bool present = false;
    uint64_t first_seq = 0;
    std::string prev_hash;       // 64 hex chars
    int64_t min_media_ns = 0;    // media time of last event before the segment
};

struct LoadResult {
    std::vector<Event> events;
    uint64_t torn_bytes = 0;     // incomplete tail bytes (crash mid-append)
    bool torn_tail = false;
    uint64_t first_seq = 0;
};
// Validates seq continuity, media monotonicity, field caps, strict escaping
// and the hash chain. A torn (unterminated) final line is reported, and
// truncated from the file when recover_truncate is true. Any invalid
// complete line throws. Without an anchor the journal must start at seq 0
// with the genesis prev_hash.
LoadResult load_journal(const std::string& path, bool recover_truncate,
                        const Anchor& anchor = {});

// Verify exactly one LF-terminated record against the next expected link.
// On success advance next. A default anchor starts at genesis.
Event verify_record(const std::string& record, Anchor& next);

// Shared by the read-only CLI and the active journal. Bounds are inclusive.
std::vector<Event> replay_range(const std::vector<Event>& events, int64_t from_seq,
                                int64_t to_seq, int64_t from_media_ns, int64_t to_media_ns);

struct JournalOptions {
    bool fsync_each_append = true;
    // Create the file 0600 (POSIX) and refuse to follow a symlink at path.
    // A second concurrent writer is refused (exclusive flock on POSIX,
    // share-mode denial on Windows).
    bool exclusive_writer = true;
    // Refuse existing paths before recovery. Use a unique journal per cell.
    bool create_new = false;
};

class Journal {
  public:
    // Opens (creating if needed), recovers a torn tail, resumes seq/chain.
    static Journal open(const std::string& path, JournalOptions opts = {});
    // Opens a fresh segment continuing an existing chain (rotation): the
    // file must not exist, be empty, or be an anchored segment matching
    // `anchor`.
    static Journal open_anchored(const std::string& path, const Anchor& anchor,
                                 JournalOptions opts = {});
    Event append(const EventInput& in);
    // Durability barrier for an explicitly batched writer. Errors poison the writer.
    void flush();
    // Drop the resident prefix after durable append. File and chain stay
    // intact. events(), first_seq(), replay() and sequence_hash() then
    // describe only the remaining in-memory window.
    void forget_prefix();
    const std::vector<Event>& events() const { return events_; }
    uint64_t first_seq() const { return base_seq_; }
    uint64_t next_seq() const { return base_seq_ + events_.size(); }
    std::string head_hash() const;
    std::string sequence_hash() const;   // sha256 over concatenated event hashes (this segment)
    uint64_t recovered_torn_bytes() const { return recovered_torn_bytes_; }
    uint64_t file_bytes() const;         // current on-disk size (for rotation policy)
    // Deterministic replay cursor: inclusive bounds, -1 = unbounded.
    std::vector<Event> replay(int64_t from_seq = -1, int64_t to_seq = -1,
                              int64_t from_media_ns = -1, int64_t to_media_ns = -1) const;
  private:
    std::string path_;
    JournalOptions opts_;
    std::vector<Event> events_;
    uint64_t base_seq_ = 0;
    std::string base_prev_hash_;         // prev_hash expected for first event
    int64_t base_min_media_ns_ = 0;
    uint64_t recovered_torn_bytes_ = 0;
    bool broken_ = false;                // a write failed: refuse further appends
    struct Impl;
    std::unique_ptr<Impl> impl_;         // platform file handle + mutex
  public:
    ~Journal();
    Journal(Journal&& o) noexcept;
    Journal& operator=(Journal&&) = delete;
    Journal(const Journal&) = delete;
    Journal& operator=(const Journal&) = delete;
  private:
    Journal();
    static Journal open_impl(const std::string& path, const Anchor& anchor, JournalOptions opts);
};

// --- Retention / compaction ------------------------------------------------
// Suggested policy (trinity/continuum/README.md): rotate the active segment at
// kRotateBytes or kRotateMediaNs of show time, keep the newest
// kKeepSegments segments on disk; older segments may be pruned only after
// their anchor (seq range, head hash, file sha256) is fsynced into the
// manifest, so the retained chain stays verifiable end-to-end.
constexpr uint64_t kRotateBytes = 64ull * 1024 * 1024;
constexpr int64_t kRotateMediaNs = 3600ll * 1000000000ll;  // 1 h of show
constexpr size_t kKeepSegments = 24;                       // ~24 h at 1 h/segment

struct SegmentInfo {
    std::string file;            // basename only (no path traversal)
    uint64_t first_seq = 0, last_seq = 0, count = 0;
    int64_t first_media_ns = 0, last_media_ns = 0;
    std::string head_hash;       // hash of last event in segment
    std::string file_sha256;     // sha256 of the segment file bytes
    bool pruned = false;         // file deleted, anchor retained
};
struct Manifest {
    std::vector<SegmentInfo> segments;  // in seq order
};
// Manifest is a text file (key=value lines), written atomically
// (tmp + fsync + rename + dir fsync on POSIX).
void write_manifest(const std::string& path, const Manifest& m);
Manifest read_manifest(const std::string& path);  // strict parse, throws on junk
std::string file_sha256_hex(const std::string& path);

// Byte-preserving split: events with seq < keep_from_seq go to archive_path,
// the rest stay in `path` (rewritten via tmp+rename). Both files keep their
// original lines/hashes; the suffix is verifiable with the returned anchor.
// Returns info for [archive, suffix]. Refuses to overwrite existing archive.
std::vector<SegmentInfo> compact_split(const std::string& path, uint64_t keep_from_seq,
                                       const std::string& archive_path);
// Verify a manifest against segment files in `dir`: every non-pruned file's
// sha256, chain continuity across segments (anchored loads), seq/media
// continuity. Pruned segments contribute their retained anchor only.
// Returns total verified (retained) events; throws with a literal reason.
uint64_t verify_manifest(const std::string& dir, const Manifest& m);
// Mark all but the newest `keep` segments pruned and delete their files.
// Caller must write_manifest() BEFORE calling this (anchor durable first);
// this function re-reads the manifest file and refuses if it does not
// already contain the anchors it is about to prune.
Manifest prune_segments(const std::string& dir, const std::string& manifest_path,
                        size_t keep);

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
