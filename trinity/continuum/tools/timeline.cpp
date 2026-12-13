#include "timeline.h"

#include <algorithm>
#include <charconv>
#include <filesystem>
#include <stdexcept>
#include <unordered_set>

namespace continuum::timeline {

void require(bool ok, const char* message) {
    if (!ok) throw std::invalid_argument(message);
}

int64_t number(const std::string& value) {
    int64_t n = 0;
    const auto end = value.data() + value.size();
    auto result = std::from_chars(value.data(), end, n);
    require(result.ec == std::errc{} && result.ptr == end && n >= 0 &&
            std::to_string(n) == value, "bad-number");
    return n;
}

bool digest(const std::string& value) {
    return value.size() == 64 &&
           value.find_first_not_of("0123456789abcdef") == std::string::npos;
}

static bool field(const std::string& text) {
    return !text.empty() && std::none_of(text.begin(), text.end(),
        [](unsigned char ch) { return ch < 32 || ch == 127; });
}

void check_payload(const std::string& value) {
    // Leave room for escaped percent signs, headers, IDs and both digests.
    require(field(value) && value.size() <= kMaxPayload &&
            value.size() + 2 * std::count(value.begin(), value.end(), '%') <= kMaxLineBytes - 512,
            "bad-payload");
}

std::string edit_name(Action action) {
    switch (action) {
    case Action::Replace: return "override";
    case Action::Inject: return "inject";
    case Action::Mute: return "mute";
    }
    throw std::invalid_argument("bad-action");
}

Action parse_action(const std::string& value) {
    if (value == "override") return Action::Replace;
    if (value == "inject") return Action::Inject;
    if (value == "mute") return Action::Mute;
    throw std::invalid_argument("bad-action");
}

namespace {
constexpr char inputs_id[] = "continuum.inputs/1";
constexpr char variant_id[] = "continuum.variant/1";

void check_basis(const std::string& profile, const std::string& basis) {
    require(profile == "generic/1" || profile == "lsml-lsdp/1", "unknown-profile");
    require(digest(basis), "bad-basis");
}

void check_order(const std::string& id, const std::string& payload) {
    require(field(id) && id.size() <= kMaxIntentId &&
            id.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                 "0123456789_.:-") == std::string::npos, "bad-order-id");
    check_payload(payload);
}

std::vector<Event> read(const std::string& path) {
    require(std::filesystem::is_regular_file(path), "missing-journal");
    auto loaded = load_journal(path, false);
    require(!loaded.torn_tail && loaded.events.size() >= 2, "incomplete-journal");
    for (const auto& e : loaded.events)
        require(e.format_version == 2 && e.wall_time_ns == 0, "wrong-journal-format");
    return std::move(loaded.events);
}

Journal fresh(const std::string& path) {
    JournalOptions opts;
    opts.create_new = true;
    opts.fsync_each_append = false;
    return Journal::open(path, opts);
}

}  // namespace

std::string save_track(const std::string& path, const std::string& profile,
                       const std::string& basis, const std::vector<EventInput>& inputs) {
    check_basis(profile, basis);
    require(!inputs.empty(), "empty-inputs");
    std::unordered_set<std::string> ids;
    int64_t last = 0;
    for (const auto& in : inputs) {
        check_order(in.intent_id, in.payload);
        require(ids.insert(in.intent_id).second, "duplicate-order-id");
        require(in.media_time_ns >= last, "time-regression");
        last = in.media_time_ns;
    }
    auto j = fresh(path);
    for (const auto& in : inputs)
        j.append({in.media_time_ns, 0, EventType::Intent, in.intent_id, "", inputs_id, in.payload});
    j.append({last, 0, EventType::Marker, "seal", profile, inputs_id, basis});
    j.flush();
    return j.head_hash();
}

Track load_track(const std::string& path) {
    auto events = read(path);
    const auto& seal = events.back();
    require(seal.type == EventType::Marker && seal.intent_id == "seal" &&
            seal.source_id == inputs_id && seal.media_time_ns == events[events.size() - 2].media_time_ns,
            "missing-input-seal");
    check_basis(seal.output_id, seal.payload);
    Track track{seal.output_id, seal.payload, seal.hash, {}};
    events.pop_back();
    std::unordered_set<std::string> ids;
    for (const auto& e : events) {
        require(e.type == EventType::Intent && e.source_id == inputs_id &&
                e.output_id.empty(), "not-an-input");
        check_order(e.intent_id, e.payload);
        require(ids.insert(e.intent_id).second, "duplicate-order-id");
    }
    track.inputs = std::move(events);
    return track;
}

std::string save_branch(const std::string& path, const Track& track, const Branch& branch) {
    auto j = fresh(path);
    j.append({track.inputs.at(branch.fork).media_time_ns, 0, EventType::Marker,
              std::to_string(branch.fork), "fork", variant_id, track.head});
    for (const auto& [i, edit] : branch.edits) {
        j.append({track.inputs.at(i).media_time_ns, 0, EventType::Intent,
                  std::to_string(i), edit_name(edit.action), variant_id, edit.payload});
    }
    // A cut on an exact record boundary must not look like a shorter, valid branch.
    j.append({track.inputs.back().media_time_ns, 0, EventType::Marker,
              "seal", "end", variant_id, track.head});
    j.flush();
    return j.head_hash();
}

Branch load_branch(const std::string& path, const Track& track) {
    auto events = read(path);
    const auto& fork = events.front();
    const auto& end = events.back();
    require(fork.type == EventType::Marker && fork.source_id == variant_id &&
            fork.output_id == "fork" && fork.payload == track.head, "wrong-parent");
    require(end.type == EventType::Marker && end.intent_id == "seal" &&
            end.source_id == variant_id && end.output_id == "end" && end.payload == track.head &&
            end.media_time_ns == track.inputs.back().media_time_ns, "missing-branch-seal");
    const auto start = number(fork.intent_id);
    require(static_cast<uint64_t>(start) < track.inputs.size() &&
            track.inputs[start].media_time_ns == fork.media_time_ns, "bad-fork");
    Branch b{static_cast<size_t>(start), {}, end.hash};
    for (size_t n = 1; n + 1 < events.size(); ++n) {
        const auto& e = events[n];
        auto i = static_cast<uint64_t>(number(e.intent_id));
        require(e.type == EventType::Intent && e.source_id == variant_id &&
                i >= b.fork && i < track.inputs.size() && track.inputs[i].media_time_ns == e.media_time_ns &&
                (b.edits.empty() || b.edits.rbegin()->first < i), "bad-edit");
        auto action = parse_action(e.output_id);
        if (action == Action::Mute) require(e.payload.empty(), "bad-mute");
        else check_payload(e.payload);
        b.edits.emplace(static_cast<size_t>(i), Edit{action, e.payload});
    }
    return b;
}

}  // namespace continuum::timeline
