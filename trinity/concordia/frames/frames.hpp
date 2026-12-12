#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace concordia::frames {

// Supply a measured origin and a rate in show nanoseconds per source nanosecond.
// Maps PTS at or after the origin, rounded down, without floating-point drift.
struct ClockMap {
    std::int64_t pts_origin_ns;
    std::int64_t show_origin_ns;
    std::uint32_t rate_num = 1;
    std::uint32_t rate_den = 1;

    std::int64_t to_show(std::int64_t pts_ns) const;
};

struct Sample {
    std::string source;
    std::uint64_t epoch = 0;
    std::uint64_t sequence = 0;
    std::int64_t pts_ns = 0;
    std::int64_t show_ns = 0;
    std::vector<std::uint8_t> bgra;
    std::vector<std::int16_t> pcm;
};

struct Pick {
    std::shared_ptr<const Sample> sample;
    bool repeated = false;
    std::uint64_t skipped = 0;
};

struct Stats {
    std::size_t sources = 0;
    std::size_t samples = 0;
    std::size_t payload_bytes = 0;
    std::uint64_t evicted = 0;
    std::uint64_t epoch_changes = 0;
    std::uint64_t unavailable = 0;
    std::uint64_t stale = 0;
    std::uint64_t repeated = 0;
    std::uint64_t skipped = 0;
};

// One live cursor per source. All operations are synchronized. A pick remains
// valid after eviction, an epoch change or destruction of the registry.
class Registry {
public:
    Registry(std::size_t capacity_per_source, std::size_t max_total_bytes);
    ~Registry();
    Registry(const Registry&) = delete;
    Registry& operator=(const Registry&) = delete;

    // Newer epochs replace history. A rejected push leaves every cursor intact.
    void push(Sample sample);

    // Nondecreasing requests, inclusive age limit. Equal requests are re-evaluated.
    Pick select(const std::string& source, std::int64_t show_ns, std::int64_t max_age_ns);

    // Random access to retained data without advancing the live cursor.
    std::shared_ptr<const Sample> seek(const std::string& source, std::uint64_t epoch,
                                       std::int64_t show_ns, std::int64_t max_age_ns) const;
    Stats stats() const;

private:
    struct State;
    std::unique_ptr<State> state_;
};

} // namespace concordia::frames
