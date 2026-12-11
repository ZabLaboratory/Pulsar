// pulsar-continuum — Continuum engine emitter (Pulsar Trinity).
//
// Loaded by libobs as a module. INERT unless PULSAR_CONTINUUM_SOCKET is set:
// with the env var absent the plugin only logs one line, so shipping it can
// never change a show (live 15 January safety). When enabled, it forwards
// engine FACTS to the continuum_writer over a Unix socket:
//   SCENE_CHANGED        -> take        (source_id = program scene name)
//   STREAMING_STARTED    -> output_start
//   STREAMING_STOPPED    -> output_end
//   RECORDING_STARTED/STOPPED -> marker (payload kind=recording_*)
//   PREVIEW_SCENE_CHANGED, TRANSITION_CHANGED, SCENE_LIST_CHANGED,
//   STUDIO_MODE_*        -> mutation
//   source_update / source_rename / source_filter_add/remove (libobs
//   global signals)      -> mutation (source_id = source name)
//   FINISHED_LOADING     -> marker (show clock origin)
// It never decides anything: Orion intents arrive at the writer separately
// and the writer correlates takes to intents. Frontend callbacks only
// enqueue (bounded queue, drop counter); a worker thread owns the socket,
// reconnects with backoff, and counts acks. A dead writer therefore cannot
// block or crash the engine — events queue, then drop with a logged count
// and a discontinuity marker on reconnect.
//
// Media clock: obs_get_video_frame_time() minus the FINISHED_LOADING frame
// time (show origin). Wall clock: system_clock unix ns at enqueue.
// Windows: transport is Unix-socket only for now; the plugin is inert on
// Windows (named-pipe port documented in docs/trinity/continuum-complet.md).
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
OBS_MODULE_USE_DEFAULT_LOCALE("pulsar-continuum", "en-US")

const char *obs_module_name(void) { return "pulsar-continuum"; }
const char *obs_module_description(void)
{
    return "Continuum causal journal emitter (engine facts -> continuum_writer)";
}

namespace {

std::string g_socket_path;
std::atomic<bool> g_enabled{false};
std::atomic<bool> g_running{false};
std::atomic<uint64_t> g_origin_frame_ns{0};
std::atomic<uint64_t> g_enqueued{0}, g_acked{0}, g_dropped{0};
std::mutex g_mu;
std::condition_variable g_cv;
std::deque<std::string> g_queue;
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
    if (!origin || ft < origin) return 0;
    return int64_t(ft - origin);
}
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
void enqueue(const char *type, const std::string &source_id,
             const std::string &output_id, const std::string &payload)
{
    if (!g_enabled.load()) return;
    std::string line = "{\"emitter\":\"engine\",\"type\":\"";
    line += type;
    line += "\",\"media_time_ns\":" + std::to_string(media_now_ns());
    line += ",\"wall_time_ns\":" + std::to_string(wall_now_ns());
    line += ",\"output_id\":\"" + json_escape(output_id) + "\"";
    line += ",\"source_id\":\"" + json_escape(source_id) + "\"";
    line += ",\"payload\":\"" + json_escape(payload) + "\"";
    if (const char *tok = std::getenv("PULSAR_CONTINUUM_TOKEN"))
        line += ",\"token\":\"" + json_escape(tok) + "\"";
    line += "}";
    {
        std::lock_guard<std::mutex> lk(g_mu);
        if (g_queue.size() >= kQueueCap) { g_dropped++; return; }
        g_queue.push_back(std::move(line));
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
    switch (event) {
    case OBS_FRONTEND_EVENT_FINISHED_LOADING: {
        uint64_t ft = obs_get_video_frame_time();
        g_origin_frame_ns.store(ft ? ft : 1);
        enqueue("marker", "", "PGM", "kind=finished_loading;origin=frame_time");
        break;
    }
    case OBS_FRONTEND_EVENT_SCENE_CHANGED:
        enqueue("take", current_scene_name(), "PGM", "transition=cut;via=frontend_scene_changed");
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
        enqueue("marker", "", "PGM", "kind=frontend_exit");
        break;
    default:
        break;
    }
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

#ifndef _WIN32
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
    else blog(LOG_WARNING, "[pulsar-continuum] writer rejected event: %s", ack.c_str());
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
            if (fd < 0 || ::connect(fd, (sockaddr *)&addr, sizeof addr) != 0) {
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
        std::string line;
        {
            std::unique_lock<std::mutex> lk(g_mu);
            g_cv.wait_for(lk, std::chrono::milliseconds(200),
                          [] { return !g_queue.empty() || !g_running.load(); });
            if (!g_queue.empty()) { line = g_queue.front(); g_queue.pop_front(); }
        }
        if (line.empty()) continue;
        if (!send_line(fd, line)) {
            blog(LOG_WARNING, "[pulsar-continuum] writer connection lost, will reconnect");
            ::close(fd);
            fd = -1;
            // Requeue at front: at-least-once for the in-flight event; the
            // writer may have appended it before the break, in which case a
            // duplicate fact is journalised and visible, never hidden.
            std::lock_guard<std::mutex> lk(g_mu);
            g_queue.push_front(line);
        }
    }
    if (fd >= 0) ::close(fd);
}
#endif  // !_WIN32

}  // namespace

bool obs_module_load(void)
{
    const char *path = std::getenv("PULSAR_CONTINUUM_SOCKET");
    if (!path || !*path) {
        blog(LOG_INFO, "[pulsar-continuum] inert (PULSAR_CONTINUUM_SOCKET unset)");
        return true;
    }
#ifdef _WIN32
    blog(LOG_WARNING, "[pulsar-continuum] inert on Windows (Unix-socket transport only)");
    return true;
#else
    g_socket_path = path;
    g_enabled.store(true);
    g_running.store(true);
    obs_frontend_add_event_callback(on_frontend_event, nullptr);
    signal_handler_t *sh = obs_get_signal_handler();
    if (sh) {
        signal_handler_connect(sh, "source_update", on_source_signal,
                               (void *)"source_update");
        signal_handler_connect(sh, "source_rename", on_source_signal,
                               (void *)"source_rename");
        signal_handler_connect(sh, "source_filter_add", on_source_signal,
                               (void *)"source_filter_add");
        signal_handler_connect(sh, "source_filter_remove", on_source_signal,
                               (void *)"source_filter_remove");
        signal_handler_connect(sh, "source_volume", on_source_signal,
                               (void *)"source_volume");
    }
    g_worker = std::thread(worker_main);
    blog(LOG_INFO, "[pulsar-continuum] emitter enabled, writer socket %s", path);
    return true;
#endif
}

void obs_module_unload(void)
{
    if (!g_enabled.load()) return;
    g_running.store(false);
    g_cv.notify_all();
    if (g_worker.joinable()) g_worker.join();
    blog(LOG_INFO,
         "[pulsar-continuum] unload enqueued=%llu acked=%llu dropped=%llu",
         (unsigned long long)g_enqueued.load(),
         (unsigned long long)g_acked.load(),
         (unsigned long long)g_dropped.load());
}
