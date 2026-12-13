// Private implementation of the offline Continuum tool. No ABI in the host.
#pragma once
#include "continuum/continuum.h"

#include <map>
#include <optional>
#include <string>
#include <vector>

namespace continuum::timeline {

enum class Action { Replace, Inject, Mute };

struct Edit {
    Action action;
    std::string payload;
};

struct Track {
    std::string profile;  // generic/1 or lsml-lsdp/1
    std::string basis;    // initial state, engine version, resources and seed
    std::string head;     // includes the seal
    std::vector<Event> inputs;
};

// The source is always opened read-only. Only input journals can be edited.
// Branches store sparse edits keyed by the original, zero-based order.
struct Branch {
    size_t fork;
    std::map<size_t, Edit> edits;
    std::string loaded_head;  // Pin checked by the host at session startup.
};

void require(bool ok, const char* message);
int64_t number(const std::string& value);
bool digest(const std::string& value);
void check_payload(const std::string& value);
std::string edit_name(Action action);
Action parse_action(const std::string& value);

Track load_track(const std::string& path);
std::string save_track(const std::string& path, const std::string& profile,
                       const std::string& basis, const std::vector<EventInput>& inputs);
Branch load_branch(const std::string& path, const Track& track);
std::string save_branch(const std::string& path, const Track& track, const Branch& branch);
void run(int argc, char** argv);

}  // namespace continuum::timeline
