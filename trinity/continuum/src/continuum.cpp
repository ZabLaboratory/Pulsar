// Continuum MVP implementation. POSIX file I/O (Linux/macOS); not yet wired
// into the Pulsar build, so Windows/Linux socle are untouched.
#include "continuum/continuum.h"

#include <array>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <stdexcept>
#include <sys/stat.h>
#include <unistd.h>

namespace continuum {
namespace {

// --- SHA-256 (FIPS 180-4), self-contained, no external dependency --------
struct Sha256 {
    uint32_t h[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                     0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    uint64_t len = 0;
    std::array<uint8_t,64> buf{};
    size_t buflen = 0;
    static uint32_t rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }
    void block(const uint8_t* p) {
        static const uint32_t K[64] = {
            0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
            0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
            0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
            0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
            0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
            0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
            0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
            0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
        uint32_t w[64];
        for (int i = 0; i < 16; i++)
            w[i] = (uint32_t(p[4*i]) << 24) | (uint32_t(p[4*i+1]) << 16) |
                   (uint32_t(p[4*i+2]) << 8) | uint32_t(p[4*i+3]);
        for (int i = 16; i < 64; i++) {
            uint32_t s0 = rotr(w[i-15],7) ^ rotr(w[i-15],18) ^ (w[i-15] >> 3);
            uint32_t s1 = rotr(w[i-2],17) ^ rotr(w[i-2],19) ^ (w[i-2] >> 10);
            w[i] = w[i-16] + s0 + w[i-7] + s1;
        }
        uint32_t a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
        for (int i = 0; i < 64; i++) {
            uint32_t S1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
            uint32_t ch = (e & f) ^ (~e & g);
            uint32_t t1 = hh + S1 + ch + K[i] + w[i];
            uint32_t S0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
            uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
            uint32_t t2 = S0 + mj;
            hh=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
        }
        h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=hh;
    }
    void update(const uint8_t* p, size_t n) {
        len += n;
        while (n) {
            size_t take = std::min(n, 64 - buflen);
            std::memcpy(buf.data() + buflen, p, take);
            buflen += take; p += take; n -= take;
            if (buflen == 64) { block(buf.data()); buflen = 0; }
        }
    }
    std::array<uint8_t,32> finish() {
        uint64_t bits = len * 8;
        uint8_t pad = 0x80; update(&pad, 1); len -= 1;
        uint8_t zero = 0;
        while (buflen != 56) { update(&zero, 1); len -= 1; }
        uint8_t lb[8];
        for (int i = 0; i < 8; i++) lb[i] = uint8_t(bits >> (56 - 8*i));
        // append length without touching len accounting
        std::memcpy(buf.data() + 56, lb, 8);
        block(buf.data());
        std::array<uint8_t,32> out;
        for (int i = 0; i < 8; i++)
            for (int j = 0; j < 4; j++) out[4*i+j] = uint8_t(h[i] >> (24 - 8*j));
        return out;
    }
};

std::string esc(const std::string& s) {
    std::string o;
    for (char c : s) {
        if (c == '%') o += "%25";
        else if (c == '\t') o += "%09";
        else if (c == '\n') o += "%0A";
        else if (c == '\r') o += "%0D";
        else o += c;
    }
    return o;
}
std::string unesc(const std::string& s) {
    std::string o;
    for (size_t i = 0; i < s.size(); i++) {
        if (s[i] == '%' && i + 2 < s.size() + 0 && i + 2 <= s.size() - 1) {
            std::string hex = s.substr(i + 1, 2);
            if (hex == "25") { o += '%'; i += 2; continue; }
            if (hex == "09") { o += '\t'; i += 2; continue; }
            if (hex == "0A") { o += '\n'; i += 2; continue; }
            if (hex == "0D") { o += '\r'; i += 2; continue; }
        }
        o += s[i];
    }
    return o;
}
std::vector<std::string> split(const std::string& s, char sep) {
    std::vector<std::string> v; size_t start = 0;
    for (size_t i = 0; i <= s.size(); i++)
        if (i == s.size() || s[i] == sep) { v.push_back(s.substr(start, i - start)); start = i + 1; }
    return v;
}
std::string genesis() { return std::string(64, '0'); }
std::string event_hash(const Event& e) {
    std::string c = e.prev_hash;
    auto add = [&](const std::string& f) { c += '\x1f'; c += f; };
    add(std::to_string(e.seq)); add(std::to_string(e.media_time_ns));
    add(std::to_string(e.wall_time_ns)); add(to_string(e.type));
    add(e.intent_id); add(e.output_id); add(e.source_id); add(e.payload);
    return sha256_hex(c);
}
[[noreturn]] void fail(const std::string& m) { throw std::runtime_error(m); }
std::string errno_str(const char* what) {
    return std::string(what) + ": " + std::strerror(errno);
}
}  // namespace

std::string sha256_hex(const std::string& data) {
    Sha256 s;
    s.update(reinterpret_cast<const uint8_t*>(data.data()), data.size());
    auto d = s.finish();
    static const char* hex = "0123456789abcdef";
    std::string o; o.reserve(64);
    for (uint8_t b : d) { o += hex[b >> 4]; o += hex[b & 15]; }
    return o;
}

std::string to_string(EventType t) {
    switch (t) {
        case EventType::Take: return "take";
        case EventType::Mutation: return "mutation";
        case EventType::Marker: return "marker";
        case EventType::OutputStart: return "output_start";
        case EventType::OutputEnd: return "output_end";
        case EventType::Discontinuity: return "discontinuity";
    }
    return "marker";
}
EventType event_type_from_string(const std::string& s) {
    if (s == "take") return EventType::Take;
    if (s == "mutation") return EventType::Mutation;
    if (s == "marker") return EventType::Marker;
    if (s == "output_start") return EventType::OutputStart;
    if (s == "output_end") return EventType::OutputEnd;
    if (s == "discontinuity") return EventType::Discontinuity;
    fail("unknown event type: " + s);
}

std::string canonical_line(const Event& e) {
    return "v1\t" + std::to_string(e.seq) + "\t" + std::to_string(e.media_time_ns) +
           "\t" + std::to_string(e.wall_time_ns) + "\t" + to_string(e.type) + "\t" +
           esc(e.intent_id) + "\t" + esc(e.output_id) + "\t" + esc(e.source_id) +
           "\t" + esc(e.payload) + "\t" + e.prev_hash + "\t" + e.hash;
}

LoadResult load_journal(const std::string& path, bool recover_truncate) {
    LoadResult r;
    int fd = ::open(path.c_str(), O_RDONLY);
    if (fd < 0) {
        if (errno == ENOENT) return r;
        fail(errno_str("open journal"));
    }
    std::string data;
    char chunk[65536]; ssize_t n;
    while ((n = ::read(fd, chunk, sizeof chunk)) > 0) data.append(chunk, size_t(n));
    ::close(fd);
    if (n < 0) fail(errno_str("read journal"));

    size_t valid_len = 0, pos = 0;
    std::string prev = genesis();
    int64_t last_media = INT64_MIN;
    uint64_t line_no = 0;
    while (pos < data.size()) {
        size_t nl = data.find('\n', pos);
        if (nl == std::string::npos) {  // unterminated tail = torn append
            r.torn_tail = true;
            r.torn_bytes = data.size() - pos;
            break;
        }
        std::string line = data.substr(pos, nl - pos);
        line_no++;
        auto f = split(line, '\t');
        auto bad = [&](const std::string& why) {
            fail("journal corrupt at line " + std::to_string(line_no) + ": " + why);
        };
        if (f.size() != 11 || f[0] != "v1") bad("bad field count/version");
        Event e;
        try {
            e.seq = std::stoull(f[1]); e.media_time_ns = std::stoll(f[2]);
            e.wall_time_ns = std::stoll(f[3]); e.type = event_type_from_string(f[4]);
        } catch (const std::exception&) { bad("bad numeric/type field"); }
        e.intent_id = unesc(f[5]); e.output_id = unesc(f[6]);
        e.source_id = unesc(f[7]); e.payload = unesc(f[8]);
        e.prev_hash = f[9]; e.hash = f[10];
        if (e.seq != r.events.size()) bad("seq gap/reorder");
        if (e.prev_hash != prev) bad("prev_hash chain break");
        if (e.media_time_ns < last_media) bad("media time regression");
        if (event_hash(e) != e.hash) bad("hash mismatch");
        prev = e.hash; last_media = e.media_time_ns;
        r.events.push_back(e);
        pos = nl + 1; valid_len = pos;
    }
    if (r.torn_tail && recover_truncate) {
        int wfd = ::open(path.c_str(), O_WRONLY);
        if (wfd < 0) fail(errno_str("open journal for recovery"));
        if (::ftruncate(wfd, off_t(valid_len)) != 0) { ::close(wfd); fail(errno_str("ftruncate")); }
        ::fsync(wfd); ::close(wfd);
    }
    return r;
}

Journal Journal::open(const std::string& path, JournalOptions opts) {
    Journal j;
    j.path_ = path; j.opts_ = opts;
    bool existed = ::access(path.c_str(), F_OK) == 0;
    LoadResult lr = load_journal(path, /*recover_truncate=*/true);
    j.events_ = std::move(lr.events);
    j.recovered_torn_bytes_ = lr.torn_bytes;
    j.fd_ = ::open(path.c_str(), O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (j.fd_ < 0) fail(errno_str("open journal for append"));
    if (!existed) {  // make the creation itself durable
        ::fsync(j.fd_);
        std::string dir = path.substr(0, path.find_last_of('/'));
        if (dir.empty() || dir == path) dir = ".";
        int dfd = ::open(dir.c_str(), O_RDONLY);
        if (dfd >= 0) { ::fsync(dfd); ::close(dfd); }
    }
    return j;
}
Journal::Journal(Journal&& o) noexcept
    : path_(std::move(o.path_)), opts_(o.opts_), events_(std::move(o.events_)),
      recovered_torn_bytes_(o.recovered_torn_bytes_), fd_(o.fd_) { o.fd_ = -1; }
Journal::~Journal() { if (fd_ >= 0) ::close(fd_); }

Event Journal::append(const EventInput& in) {
    if (!events_.empty() && in.media_time_ns < events_.back().media_time_ns)
        fail("media time regression on append");
    Event e;
    e.seq = events_.size();
    e.media_time_ns = in.media_time_ns; e.wall_time_ns = in.wall_time_ns;
    e.type = in.type; e.intent_id = in.intent_id; e.output_id = in.output_id;
    e.source_id = in.source_id; e.payload = in.payload;
    e.prev_hash = head_hash();
    e.hash = event_hash(e);
    std::string line = canonical_line(e) + "\n";
    // One write() for the whole line: a crash can only tear the tail, which
    // load_journal detects (unterminated) and recovery truncates.
    ssize_t w = ::write(fd_, line.data(), line.size());
    if (w < 0) fail(errno_str("write journal"));
    if (size_t(w) != line.size()) {  // partial write: finish it, same guarantee
        size_t off = size_t(w);
        while (off < line.size()) {
            ssize_t w2 = ::write(fd_, line.data() + off, line.size() - off);
            if (w2 < 0) fail(errno_str("write journal"));
            off += size_t(w2);
        }
    }
    if (opts_.fsync_each_append && ::fsync(fd_) != 0) fail(errno_str("fsync journal"));
    events_.push_back(e);
    return e;
}
std::string Journal::head_hash() const {
    return events_.empty() ? genesis() : events_.back().hash;
}
std::string Journal::sequence_hash() const {
    std::string all;
    for (auto& e : events_) all += e.hash;
    return sha256_hex(all);
}
std::vector<Event> Journal::replay(int64_t from_seq, int64_t to_seq,
                                   int64_t from_media_ns, int64_t to_media_ns) const {
    std::vector<Event> out;
    for (auto& e : events_) {
        if (from_seq >= 0 && int64_t(e.seq) < from_seq) continue;
        if (to_seq >= 0 && int64_t(e.seq) > to_seq) continue;
        if (from_media_ns >= 0 && e.media_time_ns < from_media_ns) continue;
        if (to_media_ns >= 0 && e.media_time_ns > to_media_ns) continue;
        out.push_back(e);
    }
    return out;
}

// --- EDL ------------------------------------------------------------------
namespace {
int64_t ns_to_frame(int64_t ns, int fps) {
    // round to nearest frame
    return (ns * fps + 500000000LL) / 1000000000LL;
}
std::string tc(int64_t frame, int fps) {
    int64_t f = frame % fps, s = (frame / fps) % 60, m = (frame / (fps * 60)) % 60,
            h = frame / (fps * 3600);
    char b[16];
    std::snprintf(b, sizeof b, "%02lld:%02lld:%02lld:%02lld",
                  (long long)h, (long long)m, (long long)s, (long long)f);
    return b;
}
int64_t parse_tc(const std::string& s, int fps) {
    auto p = split(s, ':');
    if (p.size() != 4) fail("bad timecode: " + s);
    return ((std::stoll(p[0]) * 60 + std::stoll(p[1])) * 60 + std::stoll(p[2])) * fps +
           std::stoll(p[3]);
}
std::string reel_name(const std::string& source) {
    std::string o;
    for (char c : source) {
        if (o.size() >= 8) break;
        if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) o += c;
        else if (c >= 'a' && c <= 'z') o += char(c - 'a' + 'A');
        else o += '_';
    }
    if (o.empty()) o = "AX";
    return o;
}
}  // namespace

std::vector<Segment> segments_from_events(const std::vector<Event>& events, int fps) {
    std::vector<Segment> segs;
    int64_t end_ns = events.empty() ? 0 : events.back().media_time_ns;
    for (auto& e : events)
        if (e.type == EventType::OutputEnd) end_ns = e.media_time_ns;
    for (size_t i = 0; i < events.size(); i++) {
        if (events[i].type != EventType::Take) continue;
        int64_t seg_end = end_ns;
        for (size_t k = i + 1; k < events.size(); k++)
            if (events[k].type == EventType::Take &&
                events[k].output_id == events[i].output_id) {
                seg_end = events[k].media_time_ns; break;
            }
        Segment s;
        s.source_id = events[i].source_id; s.output_id = events[i].output_id;
        s.in_frame = ns_to_frame(events[i].media_time_ns, fps);
        s.out_frame = ns_to_frame(seg_end, fps);
        s.take_seq = events[i].seq;
        if (s.out_frame > s.in_frame) segs.push_back(s);
    }
    return segs;
}

std::string export_edl(const std::vector<Event>& events, int fps, const std::string& title) {
    auto segs = segments_from_events(events, fps);
    std::string o = "TITLE: " + title + "\nFCM: NON-DROP FRAME\n\n";
    int n = 0;
    for (auto& s : segs) {
        n++;
        char head[64];
        std::snprintf(head, sizeof head, "%03d  %-8s V     C        ", n,
                      reel_name(s.source_id).c_str());
        // source TC = record TC (source clock assumed aligned to media time)
        o += head + tc(s.in_frame, fps) + " " + tc(s.out_frame, fps) + " " +
             tc(s.in_frame, fps) + " " + tc(s.out_frame, fps) + "\n";
        o += "* CONTINUUM source=" + s.source_id + " output=" + s.output_id +
             " take_seq=" + std::to_string(s.take_seq) + "\n";
    }
    return o;
}

std::vector<Segment> parse_edl(const std::string& text, int fps) {
    std::vector<Segment> segs;
    for (auto& line : split(text, '\n')) {
        if (line.rfind("* CONTINUUM ", 0) == 0 && !segs.empty()) {
            for (auto& kv : split(line.substr(12), ' ')) {
                auto eq = kv.find('=');
                if (eq == std::string::npos) continue;
                std::string k = kv.substr(0, eq), v = kv.substr(eq + 1);
                if (k == "source") segs.back().source_id = v;
                else if (k == "output") segs.back().output_id = v;
                else if (k == "take_seq") segs.back().take_seq = std::stoull(v);
            }
            continue;
        }
        // event line: NNN REEL V C src_in src_out rec_in rec_out
        std::vector<std::string> tok;
        for (auto& t : split(line, ' ')) if (!t.empty()) tok.push_back(t);
        if (tok.size() == 8 && tok[2] == "V" && tok[3] == "C") {
            Segment s;
            s.source_id = tok[1];
            s.in_frame = parse_tc(tok[6], fps);
            s.out_frame = parse_tc(tok[7], fps);
            segs.push_back(s);
        }
    }
    return segs;
}

}  // namespace continuum
