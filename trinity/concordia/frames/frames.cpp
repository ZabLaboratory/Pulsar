#include "frames.hpp"

#include <algorithm>
#include <limits>
#include <map>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <utility>

namespace concordia::frames {
namespace {

using Frame = std::shared_ptr<const Sample>;
constexpr std::size_t max_sources = 256;
constexpr std::size_t max_name_bytes = 255;
constexpr std::size_t max_slots = 65536;

void add_count(std::uint64_t& count, std::uint64_t amount = 1)
{
    count += std::min(amount, std::numeric_limits<std::uint64_t>::max() - count);
}

void check_time(std::int64_t show_ns, std::int64_t max_age_ns)
{
    if (show_ns < 0 || max_age_ns < 0)
        throw std::invalid_argument("negative show time or age limit");
}

// Charge the allocations held by the registry, including unused vector capacity.
std::size_t payload_bytes(const Sample& sample)
{
    const auto video = sample.bgra.capacity();
    const auto audio = sample.pcm.capacity();
    if (audio > (std::numeric_limits<std::size_t>::max() - video) / sizeof(std::int16_t))
        throw std::length_error("frame payload size overflow");
    return video + audio * sizeof(std::int16_t);
}

struct Ring {
    explicit Ring(std::size_t capacity) : slots(capacity) {}

    std::vector<Frame> slots;
    std::size_t head = 0;
    std::size_t size = 0;
    std::size_t bytes = 0;
    std::int64_t last_request_ns = -1;
    std::optional<std::uint64_t> last_sequence;

    Frame& at(std::size_t index) { return slots[(head + index) % slots.size()]; }

    // Upper bound on mapped time. The larger sequence wins an equal-time tie.
    Frame candidate(std::int64_t show_ns) const
    {
        std::size_t left = 0, right = size;
        while (left < right) {
            const auto middle = left + (right - left) / 2;
            if (slots[(head + middle) % slots.size()]->show_ns <= show_ns)
                left = middle + 1;
            else
                right = middle;
        }
        return left == 0 ? nullptr : slots[(head + left - 1) % slots.size()];
    }
};

} // namespace

std::int64_t ClockMap::to_show(std::int64_t pts_ns) const
{
    if (pts_origin_ns < 0 || show_origin_ns < 0 || pts_ns < pts_origin_ns ||
        rate_num == 0 || rate_den == 0)
        throw std::invalid_argument("invalid source clock origin, time or rate");

    // Split before multiplying. The remainder and rate each fit in 32 bits.
    const auto delta = static_cast<std::uint64_t>(pts_ns - pts_origin_ns);
    const auto whole = delta / rate_den;
    const auto fraction = ((delta % rate_den) * rate_num) / rate_den;
    const auto room = static_cast<std::uint64_t>(
        std::numeric_limits<std::int64_t>::max() - show_origin_ns);
    if (fraction > room || whole > (room - fraction) / rate_num)
        throw std::overflow_error("mapped show time overflow");
    return show_origin_ns + static_cast<std::int64_t>(whole * rate_num + fraction);
}

struct Registry::State {
    State(std::size_t slots, std::size_t budget) : capacity(slots), limit(budget) {}
    const std::size_t capacity;
    const std::size_t limit;
    std::mutex mutex;
    std::map<std::string, Ring> rings;
    Stats totals;
};

Registry::Registry(std::size_t capacity_per_source, std::size_t max_total_bytes)
{
    if (capacity_per_source == 0 || capacity_per_source > max_slots || max_total_bytes == 0)
        throw std::invalid_argument("invalid frame capacity or payload budget");
    state_ = std::make_unique<State>(capacity_per_source, max_total_bytes);
}

Registry::~Registry() = default;

void Registry::push(Sample sample)
{
    if (sample.source.empty() || sample.source.size() > max_name_bytes ||
        sample.source.find('\0') != std::string::npos || sample.pts_ns < 0 ||
        sample.show_ns < 0 || sample.bgra.size() % 4 != 0 ||
        (sample.bgra.empty() && sample.pcm.empty()))
        throw std::invalid_argument("invalid frame identity, timestamp or payload");

    auto& state = *state_;
    const auto bytes = payload_bytes(sample);
    if (bytes > state.limit)
        throw std::length_error("frame exceeds payload budget");
    if (sample.source.capacity() > max_name_bytes)
        std::string(sample.source).swap(sample.source);
    auto frame = std::make_shared<const Sample>(std::move(sample));

    // Release retired payloads outside the lock. The ordinary full-ring case
    // needs just one pointer, with no dynamic allocation for retirement.
    Frame retired;
    std::vector<Frame> additional;
    std::lock_guard<std::mutex> lock(state.mutex);
    auto& totals = state.totals;
    auto it = state.rings.find(frame->source);
    if (it == state.rings.end()) {
        if (state.rings.size() >= max_sources || bytes > state.limit - totals.payload_bytes)
            throw std::length_error("no capacity for another source");
        it = state.rings.try_emplace(frame->source, state.capacity).first;
        ++totals.sources;
    }

    auto& ring = it->second;
    bool reset = false;
    if (ring.size != 0) {
        const auto& last = *ring.at(ring.size - 1);
        if (frame->epoch < last.epoch)
            throw std::invalid_argument("obsolete source epoch");
        reset = frame->epoch > last.epoch;
        if (!reset && (frame->sequence <= last.sequence || frame->pts_ns < last.pts_ns ||
                       frame->show_ns < last.show_ns))
            throw std::invalid_argument("out-of-order decoded frame");
    }

    // Compute and reserve everything before discarding history. A busy source
    // may shorten its own history but cannot evict another camera's frames.
    const auto room = state.limit - totals.payload_bytes;
    if (bytes > room + ring.bytes)
        throw std::length_error("other sources occupy the payload budget");

    std::size_t remove = 0, reclaimed = 0;
    while (remove < ring.size &&
           (reset || ring.size - remove == state.capacity || bytes > room + reclaimed)) {
        reclaimed += payload_bytes(*ring.at(remove));
        ++remove;
    }
    if (remove > 1)
        additional.reserve(remove - 1);
    if (remove != 0) {
        retired = std::move(ring.at(0));
        for (std::size_t i = 1; i < remove; ++i)
            additional.push_back(std::move(ring.at(i)));
        ring.head = (ring.head + remove) % state.capacity;
        ring.size -= remove;
        ring.bytes -= reclaimed;
        totals.samples -= remove;
        totals.payload_bytes -= reclaimed;
        add_count(totals.evicted, remove);
    }
    if (reset) {
        ring.last_sequence.reset();
        ring.last_request_ns = -1;
        add_count(totals.epoch_changes);
    }
    ring.at(ring.size) = std::move(frame);
    ++ring.size;
    ring.bytes += bytes;
    ++totals.samples;
    totals.payload_bytes += bytes;
}

Pick Registry::select(const std::string& source, std::int64_t show_ns, std::int64_t max_age_ns)
{
    check_time(show_ns, max_age_ns);
    auto& state = *state_;
    std::lock_guard<std::mutex> lock(state.mutex);
    auto it = state.rings.find(source);
    if (it == state.rings.end()) {
        add_count(state.totals.unavailable);
        return {};
    }
    auto& ring = it->second;
    if (show_ns < ring.last_request_ns)
        throw std::invalid_argument("live cursor regression, use seek for history");
    ring.last_request_ns = show_ns;
    auto frame = ring.candidate(show_ns);
    if (!frame) {
        add_count(state.totals.unavailable);
        return {};
    }
    if (show_ns - frame->show_ns > max_age_ns) {
        add_count(state.totals.stale);
        return {};
    }

    Pick result{std::move(frame)};
    const auto current = result.sample->sequence;
    if (ring.last_sequence) {
        const auto distance = current - *ring.last_sequence;
        result.repeated = distance == 0;
        result.skipped = distance == 0 ? 0 : distance - 1;
        add_count(state.totals.repeated, result.repeated ? 1 : 0);
        add_count(state.totals.skipped, result.skipped);
    }
    ring.last_sequence = current;
    return result;
}

Frame Registry::seek(const std::string& source, std::uint64_t epoch,
                     std::int64_t show_ns, std::int64_t max_age_ns) const
{
    check_time(show_ns, max_age_ns);
    std::lock_guard<std::mutex> lock(state_->mutex);
    const auto it = state_->rings.find(source);
    if (it == state_->rings.end())
        return {};
    auto frame = it->second.candidate(show_ns);
    if (!frame || frame->epoch != epoch || show_ns - frame->show_ns > max_age_ns)
        return {};
    return frame;
}

Stats Registry::stats() const
{
    std::lock_guard<std::mutex> lock(state_->mutex);
    return state_->totals;
}

} // namespace concordia::frames
