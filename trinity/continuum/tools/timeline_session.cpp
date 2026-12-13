// Private stdin/stdout protocol. Only the launching host selects files.
// No network listeners, dynamic code, host ABI or calls to the live engine.
#include "timeline.h"

#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <utility>

namespace continuum::timeline {
namespace {
using Fields = std::vector<std::string>;

bool read_fields(Fields& row) {
    row.clear();
    row.emplace_back();
    size_t bytes = 0;
    char c;
    while (std::cin.get(c)) {
        if (c == '\n') {
            if (!row.back().empty() && row.back().back() == '\r') row.back().pop_back();
            return true;
        }
        if (++bytes > kMaxLineBytes || (c == '\t' && row.size() == 8))
            throw std::runtime_error("request too large");
        if (c == '\t') row.emplace_back();
        else row.back() += c;
    }
    if (bytes || !std::cin.eof()) throw std::runtime_error("truncated request");
    return false;
}

void arity(const Fields& f, size_t count) {
    require(f.size() == count, "bad-arity");
}

void capture(const std::string& path, const std::string& profile, const std::string& basis) {
    std::vector<EventInput> inputs;
    Fields row;
    while (read_fields(row)) {
        if (row[0] == "end") {
            arity(row, 2);
            require(static_cast<uint64_t>(number(row[1])) == inputs.size(), "wrong-order-count");
            auto head = save_track(path, profile, basis, inputs);
            std::cout << "recorded\t" << inputs.size() << '\t' << head << std::endl;
            return;
        }
        arity(row, 3);
        inputs.push_back({number(row[0]), 0, EventType::Intent, row[1], "", "", row[2]});
    }
    throw std::runtime_error("missing end");
}

struct Result {
    std::string state;
    std::string frame;
};

class Session {
    Track track;
    std::optional<Branch> branch;
    std::string destination;
    uint64_t revision = 0;
    uint64_t request = 0;
    bool connected = false;
    bool draws = false;
    // Both caches are dense prefixes. A connector owns the states by digest.
    std::vector<Result> original, variant;

    size_t index(const std::string& s) const {
        auto n = static_cast<uint64_t>(number(s));
        require(n < track.inputs.size(), "out-of-range");
        return static_cast<size_t>(n);
    }

    void check_revision(const std::string& s) const {
        require(static_cast<uint64_t>(number(s)) == revision, "stale-revision");
    }

    const Edit* edit_at(size_t i) const {
        if (!branch) return nullptr;
        auto found = branch->edits.find(i);
        return found == branch->edits.end() ? nullptr : &found->second;
    }

    // One slot retains its original identity and clock. Empty fields denote
    // absence. An injected command precedes the recorded command in that slot.
    std::string slot(size_t i, bool edited) const {
        const auto& e = track.inputs[i];
        const Edit* change = edited ? edit_at(i) : nullptr;
        std::string before, effective = e.payload;
        if (change) {
            switch (change->action) {
            case Action::Inject: before = change->payload; break;
            case Action::Mute: effective.clear(); break;
            case Action::Replace: effective = change->payload; break;
            }
        }
        return std::to_string(i) + '\t' + std::to_string(e.media_time_ns) + '\t' +
               e.intent_id + '\t' + before + '\t' + effective;
    }

    void mutate(const Fields& f) {
        const bool empty = f[0] == "mute" || f[0] == "reset";
        arity(f, empty ? 3 : 4);
        require(branch.has_value(), "fork-required");
        check_revision(f[1]);
        size_t i = index(f[2]);
        require(i >= branch->fork, "before-fork");
        if (f[0] == "reset") {
            require(branch->edits.erase(i) != 0, "no-edit");
        } else {
            if (!empty) check_payload(f[3]);
            branch->edits[i] = {parse_action(f[0]), empty ? "" : f[3]};
        }
        if (variant.size() > i) variant.resize(i);
        std::cout << "edited\t" << ++revision << '\t' << i << std::endl;
    }

    void compare(const Fields& f) const {
        arity(f, 3);
        const size_t start = index(f[1]);
        const int64_t count = number(f[2]);
        require(count > 0 && count <= 512, "bad-window");
        const auto end = start + std::min(track.inputs.size() - start, size_t(count));
        for (size_t i = start; i < end; ++i) {
            const auto* change = edit_at(i);
            std::cout << "row\t" << slot(i, true) << '\t' << track.inputs[i].payload
                      << '\t' << (change ? edit_name(change->action) : "same");
            for (const auto* cache : {&original, &variant}) {
                if (i < cache->size())
                    std::cout << '\t' << (*cache)[i].state << '\t' << (*cache)[i].frame;
                else std::cout << "\t\t";
            }
            std::cout << '\n';
        }
        std::cout << "end\t" << revision << '\t' << end - start << std::endl;
    }

    // The host returns a content address, never an executable or a path.
    // Malformed replies terminate the session to avoid consuming queued
    // requests as acknowledgements. A declined step has no cached result.
    std::string response(const std::string& type) {
        Fields f;
        if (!read_fields(f) || f.size() != 3 || f[1] != std::to_string(request))
            throw std::runtime_error("connector response mismatch");
        if (f[0] == "decline") throw std::invalid_argument("connector-declined");
        if (f[0] != type || !digest(f[2]))
            throw std::runtime_error("invalid connector receipt");
        return f[2];
    }

    void run_to(const Fields& f) {
        arity(f, 4);
        check_revision(f[1]);
        const auto& view = f[2];
        const bool edited = view == "variant";
        require(edited || view == "original", "bad-view");
        require(!edited || branch.has_value(), "fork-required");
        size_t target = index(f[3]);
        const bool render = f[0] == "render";
        if (!connected || (render && !draws)) {
            std::cout << "need\t" << track.profile << '\t' << track.basis << '\t'
                      << f[0] << std::endl;
            return;
        }
        auto& cache = edited ? variant : original;
        // A fork can start from the last known identical parent state.
        if (edited && cache.empty()) {
            const size_t prefix = std::min({original.size(), branch->fork, target + 1});
            cache.assign(original.begin(), original.begin() + prefix);
        }
        while (cache.size() <= target) {
            const size_t i = cache.size();
            std::cout << "step\t" << ++request << '\t' << view << '\t'
                      << (i ? cache.back().state : track.basis) << '\t'
                      << slot(i, edited) << std::endl;
            cache.push_back({response("state"), ""});
        }
        auto& item = cache[target];
        if (render) {
            std::cout << "draw\t" << ++request << '\t' << view << '\t' << target
                      << '\t' << track.inputs[target].media_time_ns << '\t'
                      << item.state << std::endl;
            auto hash = response("frame");
            require(item.frame.empty() || item.frame == hash, "render-diverged");
            item.frame = std::move(hash);
        }
        std::cout << "result\t" << revision << '\t' << view << '\t' << target
                  << '\t' << item.state << '\t' << item.frame << std::endl;
    }

    void handle(const Fields& f) {
        const auto& cmd = f[0];
        if (cmd == "compare") {
            compare(f);
        } else if (cmd == "seek") {
            arity(f, 2);
            auto t = number(f[1]);
            auto it = std::upper_bound(track.inputs.begin(), track.inputs.end(), t,
                [](int64_t time, const Event& e) { return time < e.media_time_ns; });
            require(it != track.inputs.begin(), "before-start");
            std::cout << "at\t" << (it - 1)->seq << std::endl;
        } else if (cmd == "fork") {
            arity(f, 2);
            require(!branch, "already-forked");
            branch = Branch{index(f[1]), {}, {}};
            std::cout << "forked\t" << ++revision << '\t' << branch->fork << std::endl;
        } else if (cmd == "override" || cmd == "inject" || cmd == "reset" || cmd == "mute") {
            mutate(f);
        } else if (cmd == "connect") {
            arity(f, 4);
            require(!connected || (!draws && f[3] == "render"), "already-connected");
            require(f[1] == track.profile && f[2] == track.basis, "incompatible-connector");
            require(f[3] == "resimulate" || f[3] == "render", "bad-capability");
            connected = true;
            draws = f[3] == "render";
            std::cout << "connected\t" << f[3] << std::endl;
        } else if (cmd == "resimulate" || cmd == "render") {
            run_to(f);
        } else if (cmd == "save") {
            arity(f, 2);
            check_revision(f[1]);
            require(branch.has_value(), "fork-required");
            require(!destination.empty(), "save-unavailable");
            const auto head = save_branch(destination, track, *branch);
            destination.clear();
            std::cout << "saved\t" << revision << '\t' << head << std::endl;
        } else {
            throw std::invalid_argument("unknown-command");
        }
    }

public:
    explicit Session(const std::string& source) : track(load_track(source)) {}

    void serve(int argc, char** argv) {
        for (int i = 3; i < argc; i += 2) {
            require(i + 1 < argc && *argv[i + 1], "missing-file");
            const std::string flag = argv[i];
            if (flag == "--load" && !branch) branch = load_branch(argv[i + 1], track);
            else if (flag == "--save" && destination.empty()) destination = argv[i + 1];
            else throw std::invalid_argument("bad-option");
        }
        std::cout << "ready\t" << track.profile << '\t' << track.basis << '\t'
                  << track.head << '\t' << track.inputs.size() << '\t'
                  << (branch ? std::to_string(branch->fork) : "-") << '\t'
                  << (branch ? branch->loaded_head : "-") << std::endl;
        Fields fields;
        while (read_fields(fields)) {
            try {
                handle(fields);
            } catch (const std::invalid_argument& e) {
                std::cout << "error\t" << e.what() << std::endl;
            }
            if (!std::cout) throw std::runtime_error("response pipe closed");
        }
    }
};

}  // namespace

void run(int argc, char** argv) {
    if (std::string(argv[1]) == "inputs-v1") {
        require(argc == 5, "usage: inputs-v1 NEW PROFILE BASIS_SHA256");
        capture(argv[2], argv[3], argv[4]);
    } else {
        Session(argv[2]).serve(argc, argv);
    }
}

}  // namespace continuum::timeline
