// continuum_writer — the single writer of a Continuum journal.
//
// Why a writer service: several emitters (controller decisions, Pulsar engine
// facts, ISO recorder, replay driver) must land in ONE causal order with
// ONE hash chain. They send JSON-lines over a Unix socket (0600); this
// process validates the controller/Continuum frontier per emitter, correlates
// engine takes with pending controller intents, appends, and acks the seq.
// Arrival order at the writer IS the causal order of the journal.
//
// Protocol (one JSON object per line, flat):
//   {"emitter":"controller|engine|iso|replay","type":"intent|take|...",
//    "media_time_ns":123,"wall_time_ns":456,"intent_id":"...",
//    "output_id":"PGM","source_id":"...","payload":"k=v;k2=v2",
//    "token":"..."}                       (token only if writer requires it)
//   -> {"ok":true,"seq":N,"hash":"..."}  or  {"ok":false,"error":"..."}
//
// Frontier enforced here (docs/trinity/continuum-orion-contract.md):
//   controller  : intent, abort, marker        (decides, never claims execution)
//   engine : take, mutation, output_start, output_end, discontinuity, marker
//   iso    : marker, discontinuity        (references media, never decides)
//   replay : marker
// media_time_ns may be -1 ("writer assigns last known media time");
// a regressing media time is clamped to the last journal media time and
// noted in the payload, never silently reordered or dropped.
#include "continuum/continuum.h"

#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include <poll.h>

using namespace continuum;

namespace {
volatile sig_atomic_t g_stop = 0;
void on_signal(int) { g_stop = 1; }

std::string json_escape(const std::string& s) {
    std::string o;
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') { o += '\\'; o += char(c); }
        else if (c == '\n') o += "\\n";
        else if (c == '\t') o += "\\t";
        else if (c == '\r') o += "\\r";
        else if (c < 0x20) { char b[8]; std::snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += char(c);
    }
    return o;
}
// Minimal flat-JSON field extraction (string or integer values only).
bool json_string(const std::string& s, const char* key, std::string& out) {
    std::string pat = std::string("\"") + key + "\"";
    size_t p = s.find(pat);
    if (p == std::string::npos) return false;
    p = s.find(':', p + pat.size());
    if (p == std::string::npos) return false;
    p++;
    while (p < s.size() && (s[p] == ' ' || s[p] == '\t')) p++;
    if (p >= s.size() || s[p] != '"') return false;
    out.clear();
    for (p++; p < s.size(); p++) {
        if (s[p] == '"') return true;
        if (s[p] == '\\' && p + 1 < s.size()) {
            char e = s[++p];
            if (e == 'n') out += '\n';
            else if (e == 't') out += '\t';
            else if (e == 'r') out += '\r';
            else if (e == 'u' && p + 4 < s.size()) {
                unsigned cp = 0;
                for (int i = 0; i < 4; i++) {
                    char h = s[++p]; cp <<= 4;
                    cp += (h >= '0' && h <= '9') ? h - '0'
                          : (h >= 'a' && h <= 'f') ? h - 'a' + 10
                          : (h >= 'A' && h <= 'F') ? h - 'A' + 10 : 0;
                }
                if (cp < 0x80) out += char(cp);
                else if (cp < 0x800) {
                    out += char(0xC0 | (cp >> 6)); out += char(0x80 | (cp & 63));
                } else {
                    out += char(0xE0 | (cp >> 12));
                    out += char(0x80 | ((cp >> 6) & 63));
                    out += char(0x80 | (cp & 63));
                }
            } else out += e;
        } else out += s[p];
    }
    return false;  // unterminated
}
bool json_int(const std::string& s, const char* key, int64_t& out) {
    std::string pat = std::string("\"") + key + "\"";
    size_t p = s.find(pat);
    if (p == std::string::npos) return false;
    p = s.find(':', p + pat.size());
    if (p == std::string::npos) return false;
    p++;
    while (p < s.size() && (s[p] == ' ' || s[p] == '\t')) p++;
    size_t start = p;
    if (p < s.size() && s[p] == '-') p++;
    while (p < s.size() && s[p] >= '0' && s[p] <= '9') p++;
    if (p == start || (p == start + 1 && s[start] == '-')) return false;
    try { out = std::stoll(s.substr(start, p - start)); } catch (...) { return false; }
    return true;
}
int64_t wall_now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::system_clock::now().time_since_epoch()).count();
}
bool emitter_may(const std::string& emitter, EventType t) {
    if (emitter == "controller" || emitter == "orion")
        return t == EventType::Intent || t == EventType::Abort || t == EventType::Marker;
    if (emitter == "engine")
        return t == EventType::Take || t == EventType::Mutation ||
               t == EventType::OutputStart || t == EventType::OutputEnd ||
               t == EventType::Discontinuity || t == EventType::Marker;
    if (emitter == "iso")
        return t == EventType::Marker || t == EventType::Discontinuity;
    if (emitter == "replay") return t == EventType::Marker;
    return false;
}
std::string dirname_of(const std::string& p) {
    size_t i = p.find_last_of('/');
    return i == std::string::npos ? "." : p.substr(0, i);
}
std::string basename_of(const std::string& p) {
    size_t i = p.find_last_of('/');
    return i == std::string::npos ? p : p.substr(i + 1);
}

struct Pending {
    std::string intent_id, output_id, source_id;
    int64_t media_ns = 0;
    int64_t wall_ns = 0;  // expiry is wall-based: media stamps of intents
                          // are estimates, decision age is a wall fact
};
struct Writer {
    std::string journal_path, manifest_path;
    JournalOptions opts;
    std::unique_ptr<Journal> journal;
    Manifest manifest;
    uint64_t rotate_bytes = 0;      // 0 = rotation off
    size_t keep_segments = kKeepSegments;
    int64_t intent_window_ns = 30000000000LL;
    std::deque<Pending> pending;
    std::set<std::string> seen_intents;
    int64_t last_media_ns = 0;
    int64_t last_wall_ns = 0;
    uint64_t appended = 0, correlated = 0, expired = 0, rejected = 0, clamped = 0;

    void open_journal() {
        if (manifest.segments.empty()) {
            journal = std::make_unique<Journal>(Journal::open(journal_path, opts));
        } else {
            auto& last = manifest.segments.back();
            Anchor a; a.present = true; a.first_seq = last.last_seq + 1;
            a.prev_hash = last.head_hash; a.min_media_ns = last.last_media_ns;
            journal = std::make_unique<Journal>(
                Journal::open_anchored(journal_path, a, opts));
        }
        if (!journal->events().empty())
            last_media_ns = journal->events().back().media_time_ns;
    }
    // Rotate active segment into the manifest and start an anchored one.
    void maybe_rotate() {
        if (!rotate_bytes || journal->events().empty()) return;
        if (journal->file_bytes() < rotate_bytes) return;
        auto evs = journal->events();  // copy before close
        std::string seg_name = "segment-" + std::to_string(evs.front().seq) + "-" +
                               std::to_string(evs.back().seq) + ".journal";
        std::string seg_path = dirname_of(journal_path) + "/" + seg_name;
        journal.reset();  // release flock before rename
        if (::rename(journal_path.c_str(), seg_path.c_str()) != 0) {
            std::fprintf(stderr, "continuum_writer: rotate rename failed: %s\n",
                         std::strerror(errno));
            open_journal();  // reopen original path (still there if rename failed)
            return;
        }
        SegmentInfo si;
        si.file = seg_name; si.first_seq = evs.front().seq;
        si.last_seq = evs.back().seq; si.count = evs.size();
        si.first_media_ns = evs.front().media_time_ns;
        si.last_media_ns = evs.back().media_time_ns;
        si.head_hash = evs.back().hash;
        si.file_sha256 = file_sha256_hex(seg_path);
        manifest.segments.push_back(si);
        write_manifest(manifest_path, manifest);  // anchor durable before prune
        if (manifest.segments.size() > keep_segments)
            manifest = prune_segments(dirname_of(journal_path), manifest_path,
                                      keep_segments);
        open_journal();
        std::printf("continuum_writer rotated segment=%s seq=%llu..%llu\n",
                    seg_name.c_str(), (unsigned long long)si.first_seq,
                    (unsigned long long)si.last_seq);
        std::fflush(stdout);
    }
    Event append_event(EventInput in) {
        if (in.wall_time_ns <= 0) in.wall_time_ns = wall_now_ns();
        if (in.media_time_ns < 0) {
            // Estimate show media from wall elapsed since the last event
            // (controller does not own the engine frame clock).
            int64_t est = last_media_ns;
            if (last_wall_ns > 0 && in.wall_time_ns > last_wall_ns)
                est += in.wall_time_ns - last_wall_ns;
            in.media_time_ns = est;
            in.payload += ";media_estimated=writer";
        }
        if (in.media_time_ns < last_media_ns) {
            in.payload += ";media_clamped_from=" + std::to_string(in.media_time_ns);
            in.media_time_ns = last_media_ns;
            clamped++;
        }
        Event e = journal->append(in);
        last_media_ns = e.media_time_ns;
        last_wall_ns = e.wall_time_ns;
        appended++;
        return e;
    }
    void expire_pending(int64_t now_media_ns, int64_t wall_ns) {
        if (wall_ns <= 0) wall_ns = wall_now_ns();
        while (!pending.empty() &&
               wall_ns - pending.front().wall_ns > intent_window_ns) {
            Pending p = pending.front(); pending.pop_front();
            EventInput in;
            in.type = EventType::Abort; in.intent_id = p.intent_id;
            in.output_id = p.output_id; in.source_id = p.source_id;
            in.media_time_ns = now_media_ns; in.wall_time_ns = wall_ns;
            in.payload = "reason=intent_expired;window_ns=" +
                         std::to_string(intent_window_ns);
            append_event(in);
            expired++;
        }
    }
    // Returns ack JSON line.
    std::string handle(const std::string& line) {
        auto err = [&](const std::string& m) {
            rejected++;
            return std::string("{\"ok\":false,\"error\":\"") + json_escape(m) + "\"}";
        };
        if (line.size() > kMaxLineBytes) return err("line too long");
        std::string emitter, type_s, token;
        if (!json_string(line, "emitter", emitter)) return err("missing emitter");
        if (!json_string(line, "type", type_s)) return err("missing type");
        if (!token_.empty()) {
            json_string(line, "token", token);
            if (token != token_) return err("bad token");
        }
        EventInput in;
        try { in.type = event_type_from_string(type_s); }
        catch (const std::exception& e) { return err(e.what()); }
        if (!emitter_may(emitter, in.type))
            return err("emitter " + emitter + " may not emit " + type_s +
                       " (controller/Continuum frontier)");
        json_string(line, "intent_id", in.intent_id);
        json_string(line, "output_id", in.output_id);
        json_string(line, "source_id", in.source_id);
        json_string(line, "payload", in.payload);
        in.media_time_ns = -1; json_int(line, "media_time_ns", in.media_time_ns);
        in.wall_time_ns = 0;   json_int(line, "wall_time_ns", in.wall_time_ns);
        if (in.payload.empty()) in.payload = "emitter=" + emitter;
        else in.payload = "emitter=" + emitter + ";" + in.payload;
        try {
            int64_t eff_media = in.media_time_ns < 0
                ? last_media_ns + (last_wall_ns > 0
                      ? std::max<int64_t>(0, (in.wall_time_ns > 0 ? in.wall_time_ns
                                             : wall_now_ns()) - last_wall_ns)
                      : 0)
                : std::max(in.media_time_ns, last_media_ns);
            expire_pending(eff_media, in.wall_time_ns);
            if (in.type == EventType::Intent) {
                if (in.intent_id.empty()) return err("intent without intent_id");
                if (seen_intents.count(in.intent_id))
                    return err("duplicate intent_id " + in.intent_id);
                seen_intents.insert(in.intent_id);
                Event e = append_event(in);
                pending.push_back({in.intent_id, in.output_id, in.source_id,
                                   e.media_time_ns, e.wall_time_ns});
                maybe_rotate();
                return ack(e);
            }
            if (in.type == EventType::Abort) {
                bool found = false;
                for (auto it = pending.begin(); it != pending.end(); ++it)
                    if (it->intent_id == in.intent_id) { pending.erase(it); found = true; break; }
                in.payload += found ? ";pending=1" : ";pending=0";
                Event e = append_event(in);
                maybe_rotate();
                return ack(e);
            }
            if (in.type == EventType::Take && in.intent_id.empty()) {
                for (auto it = pending.begin(); it != pending.end(); ++it) {
                    if (it->source_id == in.source_id &&
                        (it->output_id.empty() || it->output_id == in.output_id)) {
                        in.intent_id = it->intent_id;
                        in.payload += ";correlated=writer";
                        pending.erase(it);
                        correlated++;
                        break;
                    }
                }
            } else if (in.type == EventType::Take) {
                for (auto it = pending.begin(); it != pending.end(); ++it)
                    if (it->intent_id == in.intent_id) {
                        pending.erase(it); correlated++; break;
                    }
            }
            Event e = append_event(in);
            maybe_rotate();
            return ack(e);
        } catch (const std::exception& e) {
            return err(e.what());
        }
    }
    std::string ack(const Event& e) {
        return "{\"ok\":true,\"seq\":" + std::to_string(e.seq) +
               ",\"hash\":\"" + e.hash + "\"}";
    }
    std::string token_;
};
}  // namespace

int main(int argc, char** argv) {
    std::string journal_path, socket_path;
    Writer w;
    for (int i = 1; i + 1 < argc; i += 2) {
        std::string k = argv[i], v = argv[i + 1];
        if (k == "--journal") journal_path = v;
        else if (k == "--socket") socket_path = v;
        else if (k == "--rotate-bytes") w.rotate_bytes = std::stoull(v);
        else if (k == "--keep-segments") w.keep_segments = std::stoull(v);
        else if (k == "--intent-window-ms") w.intent_window_ns = std::stoll(v) * 1000000LL;
        else if (k == "--no-fsync") { w.opts.fsync_each_append = false; i--; }
        else { std::fprintf(stderr, "unknown arg %s\n", k.c_str()); return 2; }
    }
    if (journal_path.empty() || socket_path.empty()) {
        std::fprintf(stderr, "usage: continuum_writer --journal P --socket P "
                             "[--rotate-bytes N] [--keep-segments K] "
                             "[--intent-window-ms N] [--no-fsync]\n");
        return 2;
    }
    if (const char* t = std::getenv("CONTINUUM_WRITER_TOKEN")) w.token_ = t;
    w.journal_path = journal_path;
    w.manifest_path = journal_path + ".manifest";
    struct stat st;
    if (::stat(w.manifest_path.c_str(), &st) == 0)
        w.manifest = read_manifest(w.manifest_path);
    try { w.open_journal(); }
    catch (const std::exception& e) {
        std::fprintf(stderr, "continuum_writer: %s\n", e.what());
        return 1;
    }
    int srv = ::socket(AF_UNIX, SOCK_STREAM, 0);
    if (srv < 0) { std::perror("socket"); return 1; }
    sockaddr_un addr{}; addr.sun_family = AF_UNIX;
    if (socket_path.size() >= sizeof addr.sun_path) {
        std::fprintf(stderr, "socket path too long\n"); return 2;
    }
    std::strncpy(addr.sun_path, socket_path.c_str(), sizeof addr.sun_path - 1);
    ::unlink(socket_path.c_str());
    if (::bind(srv, (sockaddr*)&addr, sizeof addr) != 0) { std::perror("bind"); return 1; }
    ::chmod(socket_path.c_str(), 0600);
    if (::listen(srv, 16) != 0) { std::perror("listen"); return 1; }
    std::signal(SIGTERM, on_signal);
    std::signal(SIGINT, on_signal);
    std::signal(SIGPIPE, SIG_IGN);
    std::printf("continuum_writer ready journal=%s socket=%s next_seq=%llu\n",
                journal_path.c_str(), socket_path.c_str(),
                (unsigned long long)w.journal->next_seq());
    std::fflush(stdout);

    std::map<int, std::string> bufs;
    while (!g_stop) {
        std::vector<pollfd> pfds;
        pfds.push_back({srv, POLLIN, 0});
        for (auto& kv : bufs) pfds.push_back({kv.first, POLLIN, 0});
        int r = ::poll(pfds.data(), pfds.size(), 200);
        if (r < 0) { if (errno == EINTR) continue; break; }
        if (pfds[0].revents & POLLIN) {
            int c = ::accept(srv, nullptr, nullptr);
            if (c >= 0) bufs[c] = "";
        }
        for (size_t i = 1; i < pfds.size(); i++) {
            int fd = pfds[i].fd;
            if (!(pfds[i].revents & (POLLIN | POLLHUP | POLLERR))) continue;
            char chunk[8192];
            ssize_t n = ::read(fd, chunk, sizeof chunk);
            if (n <= 0) { ::close(fd); bufs.erase(fd); continue; }
            bufs[fd].append(chunk, size_t(n));
            size_t nl;
            while ((nl = bufs[fd].find('\n')) != std::string::npos) {
                std::string line = bufs[fd].substr(0, nl);
                bufs[fd].erase(0, nl + 1);
                if (line.empty()) continue;
                std::string ack = w.handle(line) + "\n";
                size_t off = 0;
                while (off < ack.size()) {
                    ssize_t s = ::write(fd, ack.data() + off, ack.size() - off);
                    if (s <= 0) break;
                    off += size_t(s);
                }
            }
            if (bufs[fd].size() > kMaxLineBytes) {  // unterminated flood
                std::string ack = "{\"ok\":false,\"error\":\"line too long\"}\n";
                (void)::write(fd, ack.data(), ack.size());
                ::close(fd); bufs.erase(fd);
            }
        }
    }
    for (auto& kv : bufs) ::close(kv.first);
    ::close(srv);
    ::unlink(socket_path.c_str());
    std::printf("continuum_writer stop appended=%llu correlated=%llu expired=%llu "
                "rejected=%llu clamped=%llu head=%s\n",
                (unsigned long long)w.appended, (unsigned long long)w.correlated,
                (unsigned long long)w.expired, (unsigned long long)w.rejected,
                (unsigned long long)w.clamped, w.journal->head_hash().c_str());
    return 0;
}
