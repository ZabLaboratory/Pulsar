// Opt-in engine facts. All filesystem and transport I/O runs off the render path.
#include "continuum/continuum.h"
#include <algorithm>
#include <limits>
#include <obs-module.h>
#include <obs.h>
#include <obs-frontend-api.h>
#include <callback/signal.h>
#include <callback/calldata.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <thread>

#ifndef _WIN32
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#endif

OBS_DECLARE_MODULE()
OBS_MODULE_AUTHOR("Pulsar")


const char *obs_module_name(void) { return "pulsar-continuum"; }
const char *obs_module_description(void)
{
    return "Continuum causal journal emitter (engine facts -> continuum_writer)";
}

namespace {

std::string g_socket_path;
std::atomic<bool> g_enabled{false};
std::atomic<bool> g_frontend_attached{false};
std::atomic<bool> g_running{false};
std::atomic<uint64_t> g_origin_frame_ns{0};
std::atomic<uint64_t> g_enqueued{0}, g_acked{0}, g_dropped{0};
std::mutex g_mu;
std::condition_variable g_cv;
using continuum::EventInput;
std::deque<EventInput> g_queue;
const char *const signals[] = {"source_update", "source_rename", "source_filter_add", "source_filter_remove"};
std::thread g_worker;
constexpr size_t kQueueCap = 4096;

int64_t wall_now_ns()
{
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               std::chrono::system_clock::now().time_since_epoch()).count();
}
int64_t media_now_ns()
{
    uint64_t ft = obs_get_video_frame_time();
    uint64_t origin = g_origin_frame_ns.load();
    if (!origin && ft) {
        if (g_origin_frame_ns.compare_exchange_strong(origin, ft)) return 0;
    }
    if (!origin || ft < origin) return 0;
    return int64_t(ft - origin);
}
void enqueue(const char *type, const std::string &source_id,
             const std::string &output_id, const std::string &payload,
             const std::string &intent_id = "")
{
    if (!g_enabled.load()) return;
    EventInput input;
    input.type = continuum::event_type_from_string(type);
    input.source_id = source_id;
    input.output_id = output_id;
    input.intent_id = intent_id;
    input.payload = payload;
    try {
        continuum::validate_input(input);
    } catch (const std::exception &) {
        ++g_dropped;
        return;
    }
    {
        std::lock_guard<std::mutex> lk(g_mu);
        if (!g_running.load()) return;
        if (g_queue.size() >= kQueueCap) { g_dropped++; return; }
        input.media_time_ns = media_now_ns();
        input.wall_time_ns = wall_now_ns();
        g_queue.push_back(std::move(input));
        g_enqueued++;
    }
    g_cv.notify_one();
}
std::string current_scene_name()
{
    obs_source_t *scene = obs_frontend_get_current_scene();
    if (!scene) return "";
    const char *name = obs_source_get_name(scene);
    std::string out = name ? name : "";
    obs_source_release(scene);
    return out;
}
std::string preview_scene_name()
{
    obs_source_t *scene = obs_frontend_get_current_preview_scene();
    if (!scene) return "";
    const char *name = obs_source_get_name(scene);
    std::string out = name ? name : "";
    obs_source_release(scene);
    return out;
}

void on_frontend_event(enum obs_frontend_event event, void *)
{
    if (!g_frontend_attached.load()) return;
    switch (event) {
    case OBS_FRONTEND_EVENT_FINISHED_LOADING: {
        uint64_t ft = obs_get_video_frame_time();
        g_origin_frame_ns.store(ft);
        enqueue("marker", "", "PGM", "kind=finished_loading;origin=frame_time");
        break;
    }
    case OBS_FRONTEND_EVENT_SCENE_CHANGED:
        enqueue("take", current_scene_name(), "PGM", "via=frontend_scene_changed");
        break;
    case OBS_FRONTEND_EVENT_PREVIEW_SCENE_CHANGED:
        enqueue("mutation", preview_scene_name(), "PVW", "kind=preview_scene_changed");
        break;
    case OBS_FRONTEND_EVENT_STREAMING_STARTED:
        enqueue("output_start", current_scene_name(), "PGM", "kind=streaming_started");
        break;
    case OBS_FRONTEND_EVENT_STREAMING_STOPPED:
        enqueue("output_end", current_scene_name(), "PGM", "kind=streaming_stopped");
        break;
    case OBS_FRONTEND_EVENT_RECORDING_STARTED:
        enqueue("marker", current_scene_name(), "PGM", "kind=recording_started");
        break;
    case OBS_FRONTEND_EVENT_RECORDING_STOPPED:
        enqueue("marker", current_scene_name(), "PGM", "kind=recording_stopped");
        break;
    case OBS_FRONTEND_EVENT_TRANSITION_CHANGED:
        enqueue("mutation", "", "PGM", "kind=transition_changed");
        break;
    case OBS_FRONTEND_EVENT_SCENE_LIST_CHANGED:
        enqueue("mutation", "", "PGM", "kind=scene_list_changed");
        break;
    case OBS_FRONTEND_EVENT_STUDIO_MODE_ENABLED:
        enqueue("mutation", "", "PGM", "kind=studio_mode_enabled");
        break;
    case OBS_FRONTEND_EVENT_STUDIO_MODE_DISABLED:
        enqueue("mutation", "", "PGM", "kind=studio_mode_disabled");
        break;
    case OBS_FRONTEND_EVENT_EXIT:
        // Pulsar dispatches a callback snapshot. Detach while the frontend
        // still exists, before output teardown can dispatch late events.
        if (g_frontend_attached.exchange(false)) {
            obs_frontend_remove_event_callback(on_frontend_event, nullptr);
            enqueue("marker", "", "PGM", "kind=frontend_exit");
        }
        break;
    default:
        break;
    }
}

// A marker enriches the ordinary scene change without creating a second EDL cut.
void on_commit(void *, calldata_t *cd)
{
    const char *intent = calldata_string(cd, "intent_id");
    const char *command = calldata_string(cd, "command_id");
    const char *scene = calldata_string(cd, "scene");
    if (!intent || !command || !scene) return;
    enqueue("marker", scene, "PGM",
            std::string("kind=take_committed;frame_id=") + std::to_string(calldata_int(cd, "frame_id")) +
            ";pts_ns=" + std::to_string(calldata_int(cd, "pts_ns")) + ";command_id=" + command, intent);
}

void on_source_signal(void *data, calldata_t *cd)
{
    const char *kind = static_cast<const char *>(data);
    obs_source_t *source = nullptr;
    calldata_get_ptr(cd, "source", &source);
    if (!source) return;
    const char *name = obs_source_get_name(source);
    const char *id = obs_source_get_id(source);
    // Volume-level style chatter is not connected at all; source_update is
    // settings-level and bounded by operator/automation actions.
    enqueue("mutation", name ? name : "", "PGM",
            std::string("kind=") + kind + ";source_kind=" + (id ? id : ""));
}

void journal_worker(continuum::Journal journal)
{
    try {
        const auto &events = journal.events();
        const int64_t base = events.empty() ? 0 : events.back().media_time_ns;
        int64_t last = base;
        uint64_t reported = 0;
        if (!events.empty()) {
            EventInput restart;
            restart.media_time_ns = base;
            restart.wall_time_ns = wall_now_ns();
            restart.type = continuum::EventType::Discontinuity;
            restart.payload = "reason=engine_restart";
            journal.append(restart);
        }
        for (;;) {
            EventInput input;
            bool done;
            {
                std::unique_lock<std::mutex> lk(g_mu);
                g_cv.wait(lk, [] { return !g_queue.empty() || !g_running.load(); });
                done = g_queue.empty();
                if (!done) {
                    input = std::move(g_queue.front());
                    g_queue.pop_front();
                }
            }
            const auto drops = g_dropped.load();
            if (drops > reported) {
                EventInput gap;
                gap.media_time_ns = last;
                gap.wall_time_ns = wall_now_ns();
                gap.type = continuum::EventType::Discontinuity;
                gap.payload = "reason=emitter_drop;count=" + std::to_string(drops - reported);
                journal.append(gap);
                reported = drops;
            }
            if (done) break;
            if (input.media_time_ns > (std::numeric_limits<int64_t>::max)() - base)
                throw std::overflow_error("journal clock exhausted");
            last = input.media_time_ns = (std::max)(last, base + input.media_time_ns);
            journal.append(input);
            ++g_acked;
        }
    } catch (const std::exception &) {
        g_running.store(false);
        blog(LOG_ERROR, "[pulsar-continuum] journal stopped after write failure");
    }
}

#ifndef _WIN32
std::string json_escape(const std::string &s)
{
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
std::string serialize(const EventInput &input)
{
    const auto type = continuum::to_string(input.type);
    const auto &source_id = input.source_id, &output_id = input.output_id, &payload = input.payload;
    std::string line = "{\"emitter\":\"engine\",\"type\":\"";
    line += type;
    line += "\",\"intent_id\":\"" + json_escape(input.intent_id);
    line += "\",\"media_time_ns\":" + std::to_string(input.media_time_ns);
    line += ",\"wall_time_ns\":" + std::to_string(input.wall_time_ns);
    line += ",\"output_id\":\"" + json_escape(output_id) + "\"";
    line += ",\"source_id\":\"" + json_escape(source_id) + "\"";
    line += ",\"payload\":\"" + json_escape(payload) + "\"";
    if (const char *tok = std::getenv("PULSAR_CONTINUUM_TOKEN"))
        line += ",\"token\":\"" + json_escape(tok) + "\"";
    line += "}";
    return line;
}
bool send_line(int fd, const std::string &line)
{
    std::string data = line + "\n";
    size_t off = 0;
    while (off < data.size()) {
        ssize_t n = ::send(fd, data.data() + off, data.size() - off, MSG_NOSIGNAL);
        if (n <= 0) return false;
        off += size_t(n);
    }
    // Read one ack line (writer acks every event).
    std::string ack;
    char buf[512];
    while (ack.find('\n') == std::string::npos) {
        ssize_t n = ::recv(fd, buf, sizeof buf, 0);
        if (n <= 0) return false;
        ack.append(buf, size_t(n));
        if (ack.size() > 4096) return false;
    }
    if (ack.find("\"ok\":true") != std::string::npos) g_acked++;
    else { ++g_dropped; blog(LOG_WARNING, "[pulsar-continuum] writer rejected event"); }
    return true;
}
void worker_main()
{
    int fd = -1;
    uint64_t dropped_at_disconnect = 0;
    while (g_running.load()) {
        if (fd < 0) {
            fd = ::socket(AF_UNIX, SOCK_STREAM, 0);
            sockaddr_un addr{};
            addr.sun_family = AF_UNIX;
            std::strncpy(addr.sun_path, g_socket_path.c_str(), sizeof addr.sun_path - 1);
            timeval timeout{1, 0};
            if (fd < 0 || setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout) ||
                setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout) || ::connect(fd, (sockaddr *)&addr, sizeof addr) != 0) {
                if (fd >= 0) ::close(fd);
                fd = -1;
                std::this_thread::sleep_for(std::chrono::milliseconds(250));
                continue;
            }
            blog(LOG_INFO, "[pulsar-continuum] connected to writer %s",
                 g_socket_path.c_str());
            if (g_dropped.load() > dropped_at_disconnect) {
                dropped_at_disconnect = g_dropped.load();
                enqueue("discontinuity", "", "PGM",
                        "reason=writer_reconnect;dropped=" +
                            std::to_string(dropped_at_disconnect));
            }
        }
        EventInput input;
        {
            std::unique_lock<std::mutex> lk(g_mu);
            g_cv.wait_for(lk, std::chrono::milliseconds(200),
                          [] { return !g_queue.empty() || !g_running.load(); });
            if (g_queue.empty()) continue;
            input = std::move(g_queue.front());
            g_queue.pop_front();
        }
        if (!send_line(fd, serialize(input))) {
            blog(LOG_WARNING, "[pulsar-continuum] writer connection lost, will reconnect");
            ::close(fd);
            fd = -1;
            // Requeue at front: at-least-once for the in-flight event; the
            // writer may have appended it before the break, in which case a
            // duplicate fact is journalised and visible, never hidden.
            std::lock_guard<std::mutex> lk(g_mu);
            g_queue.push_front(std::move(input));
        }
    }
    if (fd >= 0) ::close(fd);
}
#endif  // !_WIN32

}  // namespace

#ifdef _WIN32
void register_studio_input();
#endif

bool obs_module_load(void)
{
    const char *path = std::getenv("PULSAR_CONTINUUM_JOURNAL");
    const char *socket = std::getenv("PULSAR_CONTINUUM_SOCKET");
    const bool direct = path && *path;
    const bool remote = socket && *socket;
#ifdef _WIN32
    if (!remote) register_studio_input();
#endif
    if (!direct && !remote) return true;
    if (direct && remote) {
        blog(LOG_ERROR, "[pulsar-continuum] select one journal transport");
        return false;
    }
#ifdef _WIN32
    if (remote) {
        blog(LOG_ERROR, "[pulsar-continuum] use PULSAR_CONTINUUM_JOURNAL on Windows");
        return false;
    }
#else
    if (remote && std::strlen(socket) >= sizeof(sockaddr_un::sun_path)) return false;
#endif
    g_running.store(true);
    try {
        if (direct)
            g_worker = std::thread(journal_worker, continuum::Journal::open(path));
#ifndef _WIN32
        else {
            g_socket_path = socket;
            g_worker = std::thread(worker_main);
        }
#endif
    } catch (const std::exception &) {
        g_running.store(false);
        blog(LOG_ERROR, "[pulsar-continuum] cannot open exclusive journal or start worker");
        return false;
    }
    g_enabled.store(true);
    g_frontend_attached.store(true);
    obs_frontend_add_event_callback(on_frontend_event, nullptr);
    signal_handler_connect(obs_get_signal_handler(), "pulsar_take_committed", on_commit, nullptr);
    if (auto *sh = obs_get_signal_handler())
        for (auto *kind : signals)
            signal_handler_connect(sh, kind, on_source_signal, const_cast<char *>(kind));
    blog(LOG_INFO, "[pulsar-continuum] enabled (%s)", direct ? "journal" : "socket");
    return true;
}

void obs_module_unload(void)
{
    if (!g_enabled.exchange(false)) return;
    if (g_frontend_attached.exchange(false))
        obs_frontend_remove_event_callback(on_frontend_event, nullptr);
    signal_handler_disconnect(obs_get_signal_handler(), "pulsar_take_committed", on_commit, nullptr);
    if (auto *sh = obs_get_signal_handler())
        for (auto *kind : signals)
            signal_handler_disconnect(sh, kind, on_source_signal, const_cast<char *>(kind));
    {
        std::lock_guard<std::mutex> lk(g_mu);
        g_running.store(false);
    }
    g_cv.notify_all();
    if (g_worker.joinable()) g_worker.join();
    blog(LOG_INFO,
         "[pulsar-continuum] unload enqueued=%llu acked=%llu dropped=%llu",
         (unsigned long long)g_enqueued.load(),
         (unsigned long long)g_acked.load(),
         (unsigned long long)g_dropped.load());
}
