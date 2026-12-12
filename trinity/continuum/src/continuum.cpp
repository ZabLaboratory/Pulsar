// Continuum journal and platform I/O for POSIX and Windows.
#include "continuum/continuum.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <stdexcept>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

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
        std::memcpy(buf.data() + 56, lb, 8);
        block(buf.data());
        std::array<uint8_t,32> out;
        for (int i = 0; i < 8; i++)
            for (int j = 0; j < 4; j++) out[4*i+j] = uint8_t(h[i] >> (24 - 8*j));
        return out;
    }
};

[[noreturn]] void fail(const std::string& m) { throw std::runtime_error(m); }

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
// Strict inverse of esc(): any '%' not starting a known escape is corruption
// (the writer can never produce it), as is a raw control character.
std::string unesc_strict(const std::string& s, bool& ok) {
    std::string o; ok = true;
    for (size_t i = 0; i < s.size(); i++) {
        unsigned char c = (unsigned char)s[i];
        if (c == '%') {
            if (i + 2 >= s.size()) { ok = false; return o; }
            std::string hex = s.substr(i + 1, 2);
            if (hex == "25") o += '%';
            else if (hex == "09") o += '\t';
            else if (hex == "0A") o += '\n';
            else if (hex == "0D") o += '\r';
            else { ok = false; return o; }
            i += 2;
        } else if (c < 0x20 || c == 0x7f) { ok = false; return o; }
        else o += s[i];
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
bool is_hex64(const std::string& s) {
    if (s.size() != 64) return false;
    for (char c : s)
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    return true;
}
// Strict integer parse: optional '-', digits only, whole string, range-checked.
bool parse_i64(const std::string& s, int64_t& out) {
    if (s.empty() || s.size() > 20) return false;
    size_t i = (s[0] == '-') ? 1 : 0;
    if (i == s.size()) return false;
    uint64_t v = 0;
    const uint64_t lim = (s[0] == '-') ? (uint64_t)INT64_MAX + 1 : (uint64_t)INT64_MAX;
    for (; i < s.size(); i++) {
        if (s[i] < '0' || s[i] > '9') return false;
        uint64_t d = (uint64_t)(s[i] - '0');
        if (v > (lim - d) / 10) return false;
        v = v * 10 + d;
    }
    out = (s[0] == '-') ? (v == (uint64_t)INT64_MAX + 1 ? INT64_MIN : -(int64_t)v)
                        : (int64_t)v;
    return true;
}
bool parse_u64(const std::string& s, uint64_t& out) {
    int64_t v; if (!parse_i64(s, v) || v < 0) return false;
    out = (uint64_t)v; return true;
}

std::string event_hash_v1(const Event& e) {
    std::string c = e.prev_hash;
    auto add = [&](const std::string& f) { c += '\x1f'; c += f; };
    add(std::to_string(e.seq)); add(std::to_string(e.media_time_ns));
    add(std::to_string(e.wall_time_ns)); add(to_string(e.type));
    add(e.intent_id); add(e.output_id); add(e.source_id); add(e.payload);
    return sha256_hex(c);
}
std::string event_hash_v2(const Event& e) {
    // Length-prefixed fields: no separator ambiguity, domain-separated.
    std::string c = "continuum-v2";
    auto add = [&](const std::string& f) {
        c += '|'; c += std::to_string(f.size()); c += ':'; c += f;
    };
    add(e.prev_hash);
    add(std::to_string(e.seq)); add(std::to_string(e.media_time_ns));
    add(std::to_string(e.wall_time_ns)); add(to_string(e.type));
    add(e.intent_id); add(e.output_id); add(e.source_id); add(e.payload);
    return sha256_hex(c);
}
std::string event_hash(const Event& e) {
    return e.format_version == 1 ? event_hash_v1(e) : event_hash_v2(e);
}

// --- platform file layer ---------------------------------------------------
struct PlatFile {
#ifdef _WIN32
    HANDLE h = INVALID_HANDLE_VALUE;
#else
    int fd = -1;
#endif
    bool valid() const {
#ifdef _WIN32
        return h != INVALID_HANDLE_VALUE;
#else
        return fd >= 0;
#endif
    }
    void close() {
#ifdef _WIN32
        if (h != INVALID_HANDLE_VALUE) { CloseHandle(h); h = INVALID_HANDLE_VALUE; }
#else
        if (fd >= 0) { ::close(fd); fd = -1; }
#endif
    }
    ~PlatFile() { close(); }
    PlatFile() = default;
    PlatFile(const PlatFile&) = delete;
    PlatFile& operator=(const PlatFile&) = delete;
    PlatFile(PlatFile&& o) noexcept {
#ifdef _WIN32
        h = o.h; o.h = INVALID_HANDLE_VALUE;
#else
        fd = o.fd; o.fd = -1;
#endif
    }
    PlatFile& operator=(PlatFile&& o) noexcept {
        if (this != &o) {
            close();
#ifdef _WIN32
            h = o.h; o.h = INVALID_HANDLE_VALUE;
#else
            fd = o.fd; o.fd = -1;
#endif
        }
        return *this;
    }
};
std::string plat_error(const char* what) {
#ifdef _WIN32
    return std::string(what) + ": windows error " + std::to_string(GetLastError());
#else
    return std::string(what) + ": " + std::strerror(errno);
#endif
}
bool plat_exists(const std::string& path) {
#ifdef _WIN32
    return GetFileAttributesA(path.c_str()) != INVALID_FILE_ATTRIBUTES;
#else
    struct stat st; return ::lstat(path.c_str(), &st) == 0;
#endif
}
// Read whole file; returns false if it does not exist. Refuses symlinks and
// non-regular files on POSIX (journal path must not redirect writes).
bool plat_read_all(const std::string& path, std::string& out) {
#ifdef _WIN32
    HANDLE h = CreateFileA(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) {
        if (GetLastError() == ERROR_FILE_NOT_FOUND) return false;
        fail(plat_error("open journal"));
    }
    char chunk[65536]; DWORD n = 0;
    for (;;) {
        if (!ReadFile(h, chunk, sizeof chunk, &n, nullptr)) {
            const auto error = plat_error("read journal");
            CloseHandle(h);
            fail(error);
        }
        if (!n) break;
        out.append(chunk, n);
    }
    CloseHandle(h);
    return true;
#else
    int fd = ::open(path.c_str(), O_RDONLY | O_NOFOLLOW);
    if (fd < 0) {
        if (errno == ENOENT) return false;
        if (errno == ELOOP) fail("journal path is a symlink, refused: " + path);
        fail(plat_error("open journal"));
    }
    struct stat st;
    if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
        ::close(fd); fail("journal is not a regular file: " + path);
    }
    char chunk[65536]; ssize_t n;
    while ((n = ::read(fd, chunk, sizeof chunk)) > 0) out.append(chunk, size_t(n));
    ::close(fd);
    if (n < 0) fail(plat_error("read journal"));
    return true;
#endif
}
void plat_write_all(PlatFile& f, const std::string& data, const char* what) {
    size_t off = 0;
    while (off < data.size()) {
#ifdef _WIN32
        DWORD w = 0;
        if (!WriteFile(f.h, data.data() + off, DWORD(data.size() - off), &w, nullptr) || w == 0)
            fail(plat_error(what));
        off += w;
#else
        ssize_t w = ::write(f.fd, data.data() + off, data.size() - off);
        if (w < 0) { if (errno == EINTR) continue; fail(plat_error(what)); }
        off += size_t(w);
#endif
    }
}
void plat_fsync(PlatFile& f, const char* what) {
#ifdef _WIN32
    if (!FlushFileBuffers(f.h)) fail(plat_error(what));
#else
    if (::fsync(f.fd) != 0) fail(plat_error(what));
#endif
}
void plat_fsync_dir_of(const std::string& path) {
#ifndef _WIN32
    std::string dir = path.substr(0, path.find_last_of('/'));
    if (dir.empty() || dir == path) dir = ".";
    int dfd = ::open(dir.c_str(), O_RDONLY);
    if (dfd >= 0) { ::fsync(dfd); ::close(dfd); }
#else
    (void)path;  // NTFS rename durability differs; documented limitation
#endif
}
// Open for append (create 0600), exclusive writer lock, no symlink follow.
PlatFile plat_open_append(const std::string& path, bool exclusive, bool& created, bool create_new) {
    created = !plat_exists(path);
    PlatFile f;
#ifdef _WIN32
    // Share mode 0 = no second opener at all while we hold it (writer lock).
    f.h = CreateFileA(path.c_str(), FILE_APPEND_DATA | GENERIC_READ | GENERIC_WRITE,
                      exclusive ? 0 : (FILE_SHARE_READ | FILE_SHARE_WRITE),
                      nullptr, create_new ? CREATE_NEW : OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (f.h == INVALID_HANDLE_VALUE)
        fail(plat_error(exclusive ? "open journal for append (second writer?)"
                                  : "open journal for append"));
#else
    f.fd = ::open(path.c_str(), O_RDWR | O_CREAT | O_APPEND | O_NOFOLLOW | (create_new ? O_EXCL : 0), 0600);
    if (f.fd < 0) {
        if (errno == ELOOP) fail("journal path is a symlink, refused: " + path);
        fail(plat_error("open journal for append"));
    }
    struct stat st;
    if (::fstat(f.fd, &st) != 0 || !S_ISREG(st.st_mode)) {
        f.close(); fail("journal is not a regular file: " + path);
    }
    if (exclusive && ::flock(f.fd, LOCK_EX | LOCK_NB) != 0) {
        f.close();
        fail("journal already has a writer (flock held): " + path);
    }
#endif
    if (created) { plat_fsync(f, "fsync new journal"); plat_fsync_dir_of(path); }
    return f;
}
uint64_t plat_size(PlatFile& f) {
#ifdef _WIN32
    LARGE_INTEGER sz;
    if (!GetFileSizeEx(f.h, &sz)) return 0;
    return (uint64_t)sz.QuadPart;
#else
    struct stat st;
    return ::fstat(f.fd, &st) == 0 ? (uint64_t)st.st_size : 0;
#endif
}
void plat_truncate(const std::string& path, uint64_t size) {
#ifdef _WIN32
    HANDLE h = CreateFileA(path.c_str(), GENERIC_WRITE, 0, nullptr,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) fail(plat_error("open journal for recovery"));
    LARGE_INTEGER li; li.QuadPart = (LONGLONG)size;
    if (!SetFilePointerEx(h, li, nullptr, FILE_BEGIN) || !SetEndOfFile(h) ||
        !FlushFileBuffers(h)) {
        CloseHandle(h); fail(plat_error("truncate torn tail"));
    }
    CloseHandle(h);
#else
    int fd = ::open(path.c_str(), O_WRONLY | O_NOFOLLOW);
    if (fd < 0) fail(plat_error("open journal for recovery"));
    if (::ftruncate(fd, off_t(size)) != 0 || ::fsync(fd) != 0) {
        ::close(fd); fail(plat_error("truncate torn tail"));
    }
    ::close(fd);
#endif
}
// Atomic replace: write tmp in same dir (0600, no follow), fsync, rename.
void plat_atomic_write(const std::string& path, const std::string& data) {
    std::string tmp = path + ".tmp";
#ifdef _WIN32
    HANDLE h = CreateFileA(tmp.c_str(), GENERIC_WRITE, 0, nullptr,
                           CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) fail(plat_error("open tmp file"));
    PlatFile f; f.h = h;
    plat_write_all(f, data, "write tmp file");
    plat_fsync(f, "fsync tmp file");
    f.close();
    if (!MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING))
        fail(plat_error("rename tmp file"));
#else
    int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
    if (fd < 0) fail(plat_error("open tmp file"));
    PlatFile f; f.fd = fd;
    plat_write_all(f, data, "write tmp file");
    plat_fsync(f, "fsync tmp file");
    f.close();
    if (::rename(tmp.c_str(), path.c_str()) != 0) fail(plat_error("rename tmp file"));
    plat_fsync_dir_of(path);
#endif
}
bool plat_remove(const std::string& path) {
#ifdef _WIN32
    return DeleteFileA(path.c_str()) != 0;
#else
    return ::unlink(path.c_str()) == 0;
#endif
}
std::string basename_of(const std::string& path) {
    size_t p = path.find_last_of("/\\");
    return p == std::string::npos ? path : path.substr(p + 1);
}
bool valid_basename(const std::string& s) {
    return !s.empty() && s != "." && s != ".." &&
           s.find('/') == std::string::npos && s.find('\\') == std::string::npos;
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
std::string file_sha256_hex(const std::string& path) {
    std::string data;
    if (!plat_read_all(path, data)) fail("file not found: " + path);
    return sha256_hex(data);
}

std::string to_string(EventType t) {
    switch (t) {
        case EventType::Intent: return "intent";
        case EventType::Take: return "take";
        case EventType::Mutation: return "mutation";
        case EventType::Marker: return "marker";
        case EventType::OutputStart: return "output_start";
        case EventType::OutputEnd: return "output_end";
        case EventType::Discontinuity: return "discontinuity";
        case EventType::Abort: return "abort";
    }
    return "marker";
}
EventType event_type_from_string(const std::string& s) {
    if (s == "intent") return EventType::Intent;
    if (s == "take") return EventType::Take;
    if (s == "mutation") return EventType::Mutation;
    if (s == "marker") return EventType::Marker;
    if (s == "output_start") return EventType::OutputStart;
    if (s == "output_end") return EventType::OutputEnd;
    if (s == "discontinuity") return EventType::Discontinuity;
    if (s == "abort") return EventType::Abort;
    fail("unknown event type: " + s);
}

void validate_input(const EventInput& in) {
    if (in.media_time_ns < 0) fail("media_time_ns negative");
    if (in.wall_time_ns < 0) fail("wall_time_ns negative");
    if (in.intent_id.size() > kMaxIntentId) fail("intent_id too long");
    if (in.output_id.size() > kMaxOutputId) fail("output_id too long");
    if (in.source_id.size() > kMaxSourceId) fail("source_id too long");
    if (in.payload.size() > kMaxPayload) fail("payload too long");
    auto check = [](const std::string& f, const char* name) {
        for (unsigned char c : f)
            if ((c < 0x20 && c != '\t' && c != '\n' && c != '\r') || c == 0x7f)
                fail(std::string("control character in ") + name);
    };
    check(in.intent_id, "intent_id"); check(in.output_id, "output_id");
    check(in.source_id, "source_id"); check(in.payload, "payload");
    if (in.type == EventType::Intent && in.intent_id.empty())
        fail("intent event without intent_id");
    if (in.type == EventType::Abort && in.intent_id.empty())
        fail("abort event without intent_id");
}

std::string canonical_line(const Event& e) {
    return (e.format_version == 1 ? "v1\t" : "v2\t") +
           std::to_string(e.seq) + "\t" + std::to_string(e.media_time_ns) +
           "\t" + std::to_string(e.wall_time_ns) + "\t" + to_string(e.type) + "\t" +
           esc(e.intent_id) + "\t" + esc(e.output_id) + "\t" + esc(e.source_id) +
           "\t" + esc(e.payload) + "\t" + e.prev_hash + "\t" + e.hash;
}

namespace {
LoadResult load_journal_data(const std::string& data, const Anchor& anchor,
                             uint64_t& valid_len_out) {
    LoadResult r;
    r.first_seq = anchor.present ? anchor.first_seq : 0;
    size_t valid_len = 0, pos = 0;
    std::string prev = anchor.present ? anchor.prev_hash : genesis();
    if (anchor.present && !is_hex64(prev)) fail("anchor prev_hash not 64 hex");
    int64_t last_media = anchor.present ? anchor.min_media_ns : INT64_MIN;
    uint64_t line_no = 0;
    while (pos < data.size()) {
        size_t nl = data.find('\n', pos);
        if (nl == std::string::npos) {  // unterminated tail = torn append
            r.torn_tail = true;
            r.torn_bytes = data.size() - pos;
            break;
        }
        if (nl - pos > kMaxLineBytes)
            fail("journal corrupt at line " + std::to_string(line_no + 1) + ": line too long");
        std::string line = data.substr(pos, nl - pos);
        line_no++;
        auto f = split(line, '\t');
        auto bad = [&](const std::string& why) {
            fail("journal corrupt at line " + std::to_string(line_no) + ": " + why);
        };
        if (f.size() != 11 || (f[0] != "v1" && f[0] != "v2"))
            bad("bad field count/version");
        Event e;
        e.format_version = (f[0] == "v1") ? 1 : 2;
        if (!parse_u64(f[1], e.seq) || !parse_i64(f[2], e.media_time_ns) ||
            !parse_i64(f[3], e.wall_time_ns))
            bad("bad numeric field");
        try { e.type = event_type_from_string(f[4]); }
        catch (const std::exception&) { bad("unknown event type"); }
        bool ok = true;
        e.intent_id = unesc_strict(f[5], ok); if (!ok) bad("bad escaping in intent_id");
        e.output_id = unesc_strict(f[6], ok); if (!ok) bad("bad escaping in output_id");
        e.source_id = unesc_strict(f[7], ok); if (!ok) bad("bad escaping in source_id");
        e.payload = unesc_strict(f[8], ok);   if (!ok) bad("bad escaping in payload");
        e.prev_hash = f[9]; e.hash = f[10];
        if (!is_hex64(e.prev_hash) || !is_hex64(e.hash)) bad("hash not 64 lowercase hex");
        if (e.media_time_ns < 0 || e.wall_time_ns < 0) bad("negative time");
        if (e.intent_id.size() > kMaxIntentId || e.output_id.size() > kMaxOutputId ||
            e.source_id.size() > kMaxSourceId || e.payload.size() > kMaxPayload)
            bad("field too long");
        // Canonical re-encoding must reproduce the line byte for byte
        // (rejects non-canonical numbers/escapes that hash-check alone misses).
        if (canonical_line(e) != line) bad("non-canonical encoding");
        if (e.seq != r.first_seq + r.events.size()) bad("seq gap/reorder");
        if (e.prev_hash != prev) bad("prev_hash chain break");
        if (e.media_time_ns < last_media) bad("media time regression");
        if (event_hash(e) != e.hash) bad("hash mismatch");
        prev = e.hash; last_media = e.media_time_ns;
        r.events.push_back(e);
        pos = nl + 1; valid_len = pos;
    }
    valid_len_out = valid_len;
    return r;
}
}  // namespace

Event verify_record(const std::string& record, Anchor& next) {
    if (record.empty() || record.size() > kMaxLineBytes + 1 ||
        record.find('\n') != record.size() - 1)
        fail("expected one complete journal record");
    uint64_t valid_len = 0;
    auto parsed = load_journal_data(record, next, valid_len);
    auto& e = parsed.events.front();
    next = Anchor{true, e.seq + 1, e.hash, e.media_time_ns};
    return std::move(e);
}

LoadResult load_journal(const std::string& path, bool recover_truncate,
                        const Anchor& anchor) {
    std::string data;
    if (!plat_read_all(path, data)) {
        LoadResult r; r.first_seq = anchor.present ? anchor.first_seq : 0; return r;
    }
    uint64_t valid_len = 0;
    LoadResult r = load_journal_data(data, anchor, valid_len);
    if (r.torn_tail && recover_truncate) plat_truncate(path, valid_len);
    return r;
}

struct Journal::Impl {
    PlatFile file;
    std::mutex mutex;
};
Journal::Journal() : impl_(std::make_unique<Impl>()) {}
Journal::Journal(Journal&& o) noexcept
    : path_(std::move(o.path_)), opts_(o.opts_), events_(std::move(o.events_)),
      base_seq_(o.base_seq_), base_prev_hash_(std::move(o.base_prev_hash_)),
      base_min_media_ns_(o.base_min_media_ns_),
      recovered_torn_bytes_(o.recovered_torn_bytes_), broken_(o.broken_),
      impl_(std::move(o.impl_)) {}
Journal::~Journal() = default;

Journal Journal::open_impl(const std::string& path, const Anchor& anchor,
                         JournalOptions opts) {
    Journal j;
    j.path_ = path; j.opts_ = opts;
    j.base_seq_ = anchor.present ? anchor.first_seq : 0;
    j.base_prev_hash_ = anchor.present ? anchor.prev_hash : genesis();
    j.base_min_media_ns_ = anchor.present ? anchor.min_media_ns : 0;
    // Load+recover BEFORE taking the writer lock would race a live writer;
    // take the lock first when the file exists, then load under it. For a
    // fresh file there is nothing to load.
    bool created = false;
    j.impl_->file = plat_open_append(path, opts.exclusive_writer, created, opts.create_new);
    try {
        // Read and recover through the held handle: on Windows the exclusive
        // share mode would refuse a second open, and on POSIX this keeps
        // load+truncate atomic w.r.t. the writer lock.
        std::string data;
#ifdef _WIN32
        LARGE_INTEGER zero{}; 
        if (!SetFilePointerEx(j.impl_->file.h, zero, nullptr, FILE_BEGIN))
            fail(plat_error("seek journal"));
        char chunk[65536]; DWORD n = 0;
        for (;;) {
            if (!ReadFile(j.impl_->file.h, chunk, sizeof chunk, &n, nullptr))
                fail(plat_error("read journal"));
            if (!n) break;
            data.append(chunk, n);
        }
#else
        if (::lseek(j.impl_->file.fd, 0, SEEK_SET) < 0) fail(plat_error("seek journal"));
        char chunk[65536]; ssize_t n;
        while ((n = ::read(j.impl_->file.fd, chunk, sizeof chunk)) > 0)
            data.append(chunk, size_t(n));
        if (n < 0) fail(plat_error("read journal"));
#endif
        uint64_t valid_len = 0;
        LoadResult lr = load_journal_data(data, anchor, valid_len);
        if (lr.torn_tail) {
#ifdef _WIN32
            LARGE_INTEGER li; li.QuadPart = (LONGLONG)valid_len;
            if (!SetFilePointerEx(j.impl_->file.h, li, nullptr, FILE_BEGIN) ||
                !SetEndOfFile(j.impl_->file.h) ||
                !FlushFileBuffers(j.impl_->file.h))
                fail(plat_error("truncate torn tail"));
#else
            if (::ftruncate(j.impl_->file.fd, off_t(valid_len)) != 0 ||
                ::fsync(j.impl_->file.fd) != 0)
                fail(plat_error("truncate torn tail"));
#endif
        }
        j.events_ = std::move(lr.events);
        j.recovered_torn_bytes_ = lr.torn_bytes;
    } catch (...) {
        j.impl_->file.close();
        throw;
    }
    return j;
}
Journal Journal::open(const std::string& path, JournalOptions opts) {
    return open_impl(path, Anchor{}, opts);
}
Journal Journal::open_anchored(const std::string& path, const Anchor& anchor,
                               JournalOptions opts) {
    if (!anchor.present) fail("open_anchored without anchor");
    return open_impl(path, anchor, opts);
}

Event Journal::append(const EventInput& in) {
    std::lock_guard<std::mutex> lk(impl_->mutex);
    if (broken_) fail("journal broken by earlier write failure, reopen required");
    validate_input(in);
    int64_t last_media = events_.empty() ? base_min_media_ns_
                                         : events_.back().media_time_ns;
    if (!events_.empty() && in.media_time_ns < last_media)
        fail("media time regression on append");
    if (events_.empty() && base_seq_ > 0 && in.media_time_ns < last_media)
        fail("media time regression on append (before segment anchor)");
    Event e;
    e.format_version = 2;
    e.seq = next_seq();
    e.media_time_ns = in.media_time_ns; e.wall_time_ns = in.wall_time_ns;
    e.type = in.type; e.intent_id = in.intent_id; e.output_id = in.output_id;
    e.source_id = in.source_id; e.payload = in.payload;
    e.prev_hash = head_hash();
    e.hash = event_hash(e);
    std::string line = canonical_line(e) + "\n";
    try {
        // One write for the whole line where the platform allows it: a crash
        // can only tear the tail, which load detects and recovery truncates.
        plat_write_all(impl_->file, line, "write journal");
        if (opts_.fsync_each_append) plat_fsync(impl_->file, "fsync journal");
    } catch (...) {
        broken_ = true;  // file may hold a torn tail; never append past it
        throw;
    }
    events_.push_back(e);
    return e;
}
void Journal::flush() {
    std::lock_guard<std::mutex> lk(impl_->mutex);
    if (broken_) fail("journal broken by earlier write failure, reopen required");
    try {
        plat_fsync(impl_->file, "fsync journal group");
    } catch (...) {
        broken_ = true;
        throw;
    }
}
void Journal::forget_prefix() {
    std::lock_guard<std::mutex> lk(impl_->mutex);
    if (events_.empty()) return;
    base_prev_hash_ = events_.back().hash;
    base_min_media_ns_ = events_.back().media_time_ns;
    base_seq_ += events_.size();
    events_.clear();
}
std::string Journal::head_hash() const {
    return events_.empty() ? base_prev_hash_ : events_.back().hash;
}
std::string Journal::sequence_hash() const {
    std::string all;
    for (auto& e : events_) all += e.hash;
    return sha256_hex(all);
}
uint64_t Journal::file_bytes() const {
    return impl_ && impl_->file.valid() ? plat_size(impl_->file) : 0;
}
std::vector<Event> Journal::replay(int64_t from_seq, int64_t to_seq,
                                   int64_t from_media_ns, int64_t to_media_ns) const {
    return replay_range(events_, from_seq, to_seq, from_media_ns, to_media_ns);
}

std::vector<Event> replay_range(const std::vector<Event>& events, int64_t from_seq,
                                int64_t to_seq, int64_t from_media_ns, int64_t to_media_ns) {
    std::vector<Event> out;
    for (auto& e : events) {
        if (from_seq >= 0 && int64_t(e.seq) < from_seq) continue;
        if (to_seq >= 0 && int64_t(e.seq) > to_seq) continue;
        if (from_media_ns >= 0 && e.media_time_ns < from_media_ns) continue;
        if (to_media_ns >= 0 && e.media_time_ns > to_media_ns) continue;
        out.push_back(e);
    }
    return out;
}

// --- Retention / compaction ------------------------------------------------
namespace {
SegmentInfo info_of(const std::string& file, const std::vector<Event>& evs,
                    const std::string& bytes) {
    SegmentInfo si;
    si.file = basename_of(file);
    si.count = evs.size();
    if (!evs.empty()) {
        si.first_seq = evs.front().seq; si.last_seq = evs.back().seq;
        si.first_media_ns = evs.front().media_time_ns;
        si.last_media_ns = evs.back().media_time_ns;
        si.head_hash = evs.back().hash;
    }
    si.file_sha256 = sha256_hex(bytes);
    return si;
}
}  // namespace

void write_manifest(const std::string& path, const Manifest& m) {
    std::string o = "continuum-manifest v1\n";
    for (auto& s : m.segments) {
        if (!valid_basename(s.file)) fail("manifest segment file not a basename: " + s.file);
        o += "segment file=" + s.file +
             " first_seq=" + std::to_string(s.first_seq) +
             " last_seq=" + std::to_string(s.last_seq) +
             " count=" + std::to_string(s.count) +
             " first_media_ns=" + std::to_string(s.first_media_ns) +
             " last_media_ns=" + std::to_string(s.last_media_ns) +
             " head_hash=" + s.head_hash +
             " file_sha256=" + s.file_sha256 +
             " pruned=" + (s.pruned ? "1" : "0") + "\n";
    }
    plat_atomic_write(path, o);
}
Manifest read_manifest(const std::string& path) {
    std::string data;
    if (!plat_read_all(path, data)) fail("manifest not found: " + path);
    Manifest m;
    auto lines = split(data, '\n');
    if (lines.empty() || lines[0] != "continuum-manifest v1")
        fail("manifest bad header");
    for (size_t i = 1; i < lines.size(); i++) {
        if (lines[i].empty()) continue;
        auto tok = split(lines[i], ' ');
        if (tok.empty() || tok[0] != "segment") fail("manifest bad line: " + lines[i]);
        SegmentInfo si; bool seen_file = false;
        for (size_t k = 1; k < tok.size(); k++) {
            auto eq = tok[k].find('=');
            if (eq == std::string::npos) fail("manifest bad token: " + tok[k]);
            std::string key = tok[k].substr(0, eq), v = tok[k].substr(eq + 1);
            auto num = [&](uint64_t& dst) { if (!parse_u64(v, dst)) fail("manifest bad number " + key); };
            auto inum = [&](int64_t& dst) { if (!parse_i64(v, dst)) fail("manifest bad number " + key); };
            if (key == "file") { si.file = v; seen_file = true; }
            else if (key == "first_seq") num(si.first_seq);
            else if (key == "last_seq") num(si.last_seq);
            else if (key == "count") num(si.count);
            else if (key == "first_media_ns") inum(si.first_media_ns);
            else if (key == "last_media_ns") inum(si.last_media_ns);
            else if (key == "head_hash") si.head_hash = v;
            else if (key == "file_sha256") si.file_sha256 = v;
            else if (key == "pruned") { if (v != "0" && v != "1") fail("manifest bad pruned"); si.pruned = v == "1"; }
            else fail("manifest unknown key: " + key);
        }
        if (!seen_file || !valid_basename(si.file))
            fail("manifest segment file not a basename: " + si.file);
        if (!is_hex64(si.head_hash) || !is_hex64(si.file_sha256))
            fail("manifest segment hash not 64 hex: " + si.file);
        if (si.count == 0 || si.last_seq != si.first_seq + si.count - 1)
            fail("manifest segment seq range inconsistent: " + si.file);
        m.segments.push_back(si);
    }
    return m;
}

std::vector<SegmentInfo> compact_split(const std::string& path, uint64_t keep_from_seq,
                                       const std::string& archive_path) {
    if (plat_exists(archive_path)) fail("archive already exists: " + archive_path);
    LoadResult lr = load_journal(path, false);
    if (lr.torn_tail) fail("compact_split on torn journal, recover first");
    if (keep_from_seq == 0 || keep_from_seq > lr.events.size())
        fail("keep_from_seq out of range");
    std::string archive_bytes, suffix_bytes;
    std::vector<Event> archive_evs, suffix_evs;
    for (auto& e : lr.events) {
        if (e.seq < keep_from_seq) { archive_bytes += canonical_line(e) + "\n"; archive_evs.push_back(e); }
        else { suffix_bytes += canonical_line(e) + "\n"; suffix_evs.push_back(e); }
    }
    // Archive first (durable), then replace the active journal atomically.
    // A crash between the two leaves the original journal intact plus a
    // duplicate archive — detectable, never a lost prefix.
    plat_atomic_write(archive_path, archive_bytes);
    plat_atomic_write(path, suffix_bytes);
    return {info_of(archive_path, archive_evs, archive_bytes),
            info_of(path, suffix_evs, suffix_bytes)};
}

uint64_t verify_manifest(const std::string& dir, const Manifest& m) {
    uint64_t verified = 0;
    std::string prev_head = genesis();
    uint64_t expect_first = 0;
    int64_t last_media = INT64_MIN;
    bool first = true;
    for (auto& s : m.segments) {
        if (!valid_basename(s.file)) fail("manifest segment not basename: " + s.file);
        if (!first && s.first_seq != expect_first)
            fail("manifest seq discontinuity before " + s.file);
        if (s.first_media_ns < last_media)
            fail("manifest media discontinuity before " + s.file);
        if (!s.pruned) {
            std::string p = dir + "/" + s.file;
            if (file_sha256_hex(p) != s.file_sha256)
                fail("segment file sha256 mismatch: " + s.file);
            Anchor a; a.present = true; a.first_seq = s.first_seq;
            a.prev_hash = prev_head; a.min_media_ns = first ? 0 : last_media;
            LoadResult lr = load_journal(p, false, a);
            if (lr.torn_tail) fail("segment torn tail: " + s.file);
            if (lr.events.size() != s.count || lr.events.empty() ||
                lr.events.back().hash != s.head_hash ||
                lr.events.front().media_time_ns != s.first_media_ns ||
                lr.events.back().media_time_ns != s.last_media_ns)
                fail("segment content does not match manifest: " + s.file);
            verified += lr.events.size();
        }
        prev_head = s.head_hash;
        expect_first = s.last_seq + 1;
        last_media = s.last_media_ns;
        first = false;
    }
    return verified;
}

Manifest prune_segments(const std::string& dir, const std::string& manifest_path,
                        size_t keep) {
    Manifest on_disk = read_manifest(manifest_path);
    if (on_disk.segments.size() <= keep) return on_disk;
    size_t prune_n = on_disk.segments.size() - keep;
    // Anchors for everything we delete must already be durable in the
    // manifest on disk (they are: we just read them from it). Delete files
    // first, then rewrite manifest with pruned=1; a crash in between leaves
    // pruned=0 with a missing file, which verify_manifest reports loudly
    // rather than silently accepting.
    for (size_t i = 0; i < prune_n; i++) {
        auto& s = on_disk.segments[i];
        if (!s.pruned) {
            std::string p = dir + "/" + s.file;
            if (plat_exists(p) && !plat_remove(p))
                fail("prune: cannot delete " + p);
            s.pruned = true;
        }
    }
    write_manifest(manifest_path, on_disk);
    return on_disk;
}

// --- EDL ------------------------------------------------------------------
namespace {
int64_t ns_to_frame(int64_t ns, int fps) {
    return (ns * fps + 500000000LL) / 1000000000LL;
}
std::string tc(int64_t frame, int fps) {
    int64_t f = frame % fps, s = (frame / fps) % 60, m = (frame / (fps * 60)) % 60,
            h = frame / (fps * 3600);
    char b[32];
    std::snprintf(b, sizeof b, "%02lld:%02lld:%02lld:%02lld",
                  (long long)h, (long long)m, (long long)s, (long long)f);
    return b;
}
int64_t parse_tc(const std::string& s, int fps) {
    auto p = split(s, ':');
    if (p.size() != 4) fail("bad timecode: " + s);
    int64_t h, m, sec, f;
    if (!parse_i64(p[0], h) || !parse_i64(p[1], m) || !parse_i64(p[2], sec) ||
        !parse_i64(p[3], f))
        fail("bad timecode: " + s);
    return ((h * 60 + m) * 60 + sec) * fps + f;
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
    if (fps <= 0) fail("fps must be positive");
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
        o += head + tc(s.in_frame, fps) + " " + tc(s.out_frame, fps) + " " +
             tc(s.in_frame, fps) + " " + tc(s.out_frame, fps) + "\n";
        auto edl_esc = [](const std::string& v) {
            std::string r;
            for (char c : v) {
                if (c == '%') r += "%25";
                else if (c == ' ') r += "%20";
                else r += c;
            }
            return r;
        };
        o += "* CONTINUUM source=" + edl_esc(s.source_id) +
             " output=" + edl_esc(s.output_id) +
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
                auto edl_unesc = [](const std::string& x) {
                    std::string r;
                    for (size_t i = 0; i < x.size(); i++) {
                        if (x[i] == '%' && i + 2 < x.size() &&
                            x.substr(i + 1, 2) == "20") { r += ' '; i += 2; }
                        else if (x[i] == '%' && i + 2 < x.size() &&
                                 x.substr(i + 1, 2) == "25") { r += '%'; i += 2; }
                        else r += x[i];
                    }
                    return r;
                };
                if (k == "source") segs.back().source_id = edl_unesc(v);
                else if (k == "output") segs.back().output_id = edl_unesc(v);
                else if (k == "take_seq") {
                    uint64_t x; if (!parse_u64(v, x)) fail("bad take_seq in EDL");
                    segs.back().take_seq = x;
                }
            }
            continue;
        }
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
