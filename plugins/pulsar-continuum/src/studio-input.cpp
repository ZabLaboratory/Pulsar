// Opt-in local Program input. The private pipe name belongs to the host,
// never to the remotely configurable scene or the external publisher.
#define NOMINMAX
#include <windows.h>
#include <avrt.h>
#include <obs-module.h>
#include <array>
#include <chrono>
#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace {
std::string pipe_name;
size_t packed_prime = 8;
using Clock = std::chrono::steady_clock;

constexpr size_t parse_prime(const char* setting)
{
    if (!setting) return 8;
    return setting[0] >= '2' && setting[0] <= '8' && !setting[1]
        ? static_cast<size_t>(setting[0] - '0') : 0;
}
static_assert(parse_prime(nullptr) == 8 && parse_prime("2") == 2 && parse_prime("8") == 8);
static_assert(!parse_prime("1") && !parse_prime("") && !parse_prime("9") && !parse_prime("20"));

// The reader timestamps only complete packets. Measure through the next OBS
// selection tick, not through encode or display. No allocation on this path.
struct QueueTiming {
    Clock::time_point submitted_at{};
    std::array<uint64_t, 1002> bins{};
    uint64_t count = 0, peak_us = 0;
    void observe() {
        const auto us = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - submitted_at).count();
        if (us < 0) return;
        ++count;
        peak_us = (std::max)(peak_us, static_cast<uint64_t>(us));
        ++bins[(std::min)(static_cast<size_t>((us + 999)/1000), bins.size()-1)];
    }
    uint64_t p95_ms() const {
        uint64_t total = 0;
        for (size_t i = 0; i < bins.size(); ++i) {
            total += bins[i];
            if (total >= (count * 95 + 99) / 100)
                return i == bins.size()-1 ? (peak_us+999)/1000 : i;
        }
        return 0;
    }
};

// The encoder can trail rendering by several frames. Bind the input
// selected by async_tick to the content clock of this render, not to the
// later packet callback time. No lookup by "latest frame" is permitted.
struct RenderTick {
    uint64_t pts, tick;
};
std::mutex tick_mutex;
std::array<RenderTick, 512> history{};
size_t cursor = 0;
bool track_ticks = false;

void lookup_tick(void *, calldata_t *cd)
{
    const auto pts = static_cast<uint64_t>(calldata_int(cd, "pts"));
    if (!pts) return;
    std::lock_guard<std::mutex> guard(tick_mutex);
    for (size_t i = 0; i < history.size(); ++i) {
        const auto& item = history[(cursor - 1 - i) % history.size()];
        if (item.pts == pts) {
            calldata_set_int(cd, "tick", static_cast<long long>(item.tick));
            calldata_set_bool(cd, "found", true);
            return;
        }
    }
}

struct Packet {
    std::vector<uint8_t> av;
    Clock::time_point ready_at{};
    size_t lead = 4;
    uint32_t width = 0, height = 0, samples = 0; // zero samples marks end of show
};

// libobs selects the async frame before video_tick and renders it afterwards.
// Leave the final selection intact for that render, including on short shows.
enum class Action { wait, submit, clear };
constexpr Action select_action(size_t depth, bool ended, bool playing, bool submitted_last_tick, size_t lead = 4)
{
    if (depth == 0) return Action::wait;
    if (ended && depth == 1) return submitted_last_tick ? Action::wait : Action::clear;
    return playing || ended || depth >= lead ? Action::submit : Action::wait;
}
static_assert(select_action(1, false, false, false, 2) == Action::wait);
static_assert(select_action(2, false, false, false, 2) == Action::submit);
static_assert(select_action(7, false, false, false, 8) == Action::wait);
static_assert(select_action(8, false, false, false, 8) == Action::submit);
static_assert(select_action(3, false, false, false) == Action::wait);
static_assert(select_action(4, false, false, false) == Action::submit);
static_assert(select_action(1, false, true, true) == Action::submit);
static_assert(select_action(0, false, true, true) == Action::wait);
static_assert(select_action(2, true, false, false) == Action::submit);
static_assert(select_action(1, true, true, true) == Action::wait);
static_assert(select_action(1, true, true, false) == Action::clear);

// The final wait still renders the last async image. The subsequent
// clear has no Studio picture and must not inherit its timestamp.
constexpr bool has_picture(Action action, uint64_t submitted)
{
    return submitted != 0 && action != Action::clear;
}
static_assert(!has_picture(select_action(2, true, false, false), 0));
static_assert(has_picture(select_action(1, true, true, true), 1));
static_assert(!has_picture(select_action(1, true, true, false), 1));

struct Input {
    obs_source_t *owner = nullptr;
    HANDLE stop = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    HANDLE ready = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    HANDLE pipe = INVALID_HANDLE_VALUE;
    std::thread reader;
    std::array<Packet, 16> queue;
    std::vector<uint8_t> packed;
    std::atomic<uint64_t> written{0}, consumed{0};
    uint64_t submitted = 0, underruns = 0, first_underrun = 0;
    QueueTiming timing;
    bool submitted_last_tick = false;
    bool raised = false;

    ~Input()
    {
        if (reader.joinable()) {
            SetEvent(stop);
            reader.join();
        }
        if (pipe != INVALID_HANDLE_VALUE) CloseHandle(pipe);
        if (ready) CloseHandle(ready);
        if (stop) CloseHandle(stop);
        if (raised && GetPriorityClass(GetCurrentProcess()) == ABOVE_NORMAL_PRIORITY_CLASS)
            SetPriorityClass(GetCurrentProcess(), NORMAL_PRIORITY_CLASS);
    }

    bool transfer(uint8_t *dest, DWORD length)
    {
        do {
            if (WaitForSingleObject(stop, 0) != WAIT_TIMEOUT) return false;
            OVERLAPPED op{};
            op.hEvent = ready;
            ResetEvent(ready);
            DWORD done = 0;
            BOOL ok = dest ? ReadFile(pipe, dest, length, &done, &op)
                           : ConnectNamedPipe(pipe, &op);
            if (!ok) {
                DWORD reason = GetLastError();
                if (!dest && reason == ERROR_PIPE_CONNECTED) return true;
                if (reason != ERROR_IO_PENDING) return false;
                HANDLE events[] = {stop, ready};
                if (WaitForMultipleObjects(2, events, FALSE, dest ? 5000 : INFINITE) != WAIT_OBJECT_0 + 1) {
                    CancelIoEx(pipe, &op);
                    GetOverlappedResult(pipe, &op, &done, TRUE);
                    return false;
                }
                if (!GetOverlappedResult(pipe, &op, &done, FALSE)) return false;
            }
            if (!dest) return true;
            if (done == 0 || done > length) return false;
            dest += done;
            length -= done;
        } while (length);
        return true;
    }

    // Only the reader can wait for space. The graphics thread releases a slot
    // after libobs has copied both planes, never while a pipe read is pending.
    Packet *reserve_slot()
    {
        const auto pos = written.load(std::memory_order_relaxed);
        while (pos - consumed.load(std::memory_order_acquire) >= queue.size()) {
            if (WaitForSingleObject(stop, 1) != WAIT_TIMEOUT) return nullptr;
        }
        return &queue[pos % queue.size()];
    }

    void finish_show()
    {
        if (auto *slot = reserve_slot()) {
            slot->samples = 0;
            written.fetch_add(1, std::memory_order_release);
        }
    }

    // A compact plane is self-contained. Validate lengths and row count
    // before releasing the slot to libobs. No I/O on the graphics thread.
    bool read_rows(Packet& slot, DWORD w, DWORD height, DWORD samples)
    {
        const DWORD stride = 4 * w, prefix = 4 + (height + 7) / 8;
        DWORD total = 0;
        if (!transfer(reinterpret_cast<uint8_t*>(&total), 4) ||
            total < prefix + stride || total > prefix + stride * height) return false;
        packed.resize(total);
        if (!transfer(packed.data() + 4, total - 4) || !(packed[4] & 1) ||
            (packed[prefix - 1] >> ((height - 1) % 8 + 1))) return false;
        DWORD offset = prefix;
        for (DWORD y = 0; y < height; ++y) {
            if (packed[4 + y / 8] & (1u << (y % 8))) {
                if (total - offset < stride) return false;
                offset += stride;
            }
            std::memcpy(slot.av.data() + y * stride, packed.data() + offset - stride, stride);
        }
        return offset == total && transfer(slot.av.data() + stride * height, samples * 4);
    }

    void consume()
    {
        uint64_t index = 0;
        std::array<uint32_t, 4> spec{};
        for (;;) {
            std::array<uint32_t, 6> h{};
            if (!transfer(reinterpret_cast<uint8_t *>(h.data()), sizeof(h))) break;
            const auto w = h[1], height = h[2], rate = h[3];
            const bool rows = std::memcmp(h.data(), "PSR5", 4) == 0;
            if ((!rows && std::memcmp(h.data(), "PSV5", 4)) || w < 8 || w > 4096 || w % 8 ||
                height < 4 || height > 2160 || height % 4 || !rate || rate > 120 || 48000 % rate ||
                index != (uint64_t(h[5]) << 32 | h[4])) break;
            if (!index) {
                obs_video_info output{};
                if (!obs_get_video_info(&output) || output.base_width != w || output.base_height != height ||
                    output.fps_den != 1 || output.fps_num != rate) {
                    blog(LOG_ERROR, "[pulsar-studio] rejected %ux%u @ %u fps, check the engine video settings",
                         w, height, rate);
                    break;
                }
                std::memcpy(spec.data(), h.data(), sizeof(spec));
            }
            if (std::memcmp(spec.data(), h.data(), sizeof(spec))) break;
            const DWORD pixels = w * height * 4;
            const DWORD samples = 48000 / rate;
            auto *slot = reserve_slot();
            if (!slot) return;
            slot->av.resize(pixels + samples * 4);
            if (rows) {
                if (!read_rows(*slot, w, height, samples)) break;
            } else if (!transfer(slot->av.data(), DWORD(slot->av.size()))) break;
            slot->ready_at = Clock::now();
            slot->lead = rows && rate == 60 ? packed_prime : 4;
            slot->width = w;
            slot->height = height;
            slot->samples = samples;
            written.fetch_add(1, std::memory_order_release);
            ++index;
        }
        finish_show();
        blog(LOG_INFO, "[pulsar-studio] received=%llu", static_cast<unsigned long long>(index));
    }

    void tick()
    {
        const auto pos = consumed.load(std::memory_order_relaxed);
        const auto depth = written.load(std::memory_order_acquire) - pos;
        size_t span = 0;
        bool ended = false;
        while (span < depth && !ended) {
            ended = queue[(pos + span) % queue.size()].samples == 0;
            ++span;
        }
        const auto action = select_action(span, ended, submitted != 0, submitted_last_tick,
                                          depth ? queue[pos % queue.size()].lead : 4);
        if (submitted_last_tick) timing.observe();
        if (track_ticks && has_picture(action, submitted) && obs_source_active(owner)) {
            std::lock_guard<std::mutex> guard(tick_mutex);
            history[cursor++ % history.size()] = {obs_get_video_frame_time(), submitted - 1};
        }
        submitted_last_tick = action == Action::submit;
        if (action == Action::wait) {
            if (!depth && submitted && ++underruns == 1) first_underrun = submitted;
            return;
        }
        if (action == Action::clear) {
            obs_source_output_video(owner, nullptr);
            blog(LOG_INFO, "[pulsar-studio] submitted=%llu underruns=%llu first_underrun_after=%llu",
                 static_cast<unsigned long long>(submitted), static_cast<unsigned long long>(underruns),
                 static_cast<unsigned long long>(first_underrun));
            blog(LOG_INFO, "[pulsar-studio] packed_prime=%llu selections=%llu queue_p95_ms=%llu queue_peak_us=%llu",
                 static_cast<unsigned long long>(packed_prime), static_cast<unsigned long long>(timing.count),
                 static_cast<unsigned long long>(timing.p95_ms()), static_cast<unsigned long long>(timing.peak_us));
            timing = {};
            submitted = underruns = first_underrun = 0;
        } else {
            auto &slot = queue[pos % queue.size()];
            timing.submitted_at = slot.ready_at;
            auto &av = slot.av;
            const auto w = slot.width, height = slot.height, samples = slot.samples;
            const auto pixels = w * height * 4;
            const auto pts = obs_get_video_frame_time() + obs_get_frame_interval_ns();
            obs_source_frame video{};
            video.data[0] = av.data();
            video.linesize[0] = w * 4;
            video.width = w;
            video.height = height;
            video.format = VIDEO_FORMAT_BGRA;
            video.full_range = true;
            video.timestamp = pts;
            obs_source_output_video(owner, &video);
            obs_source_audio audio{};
            audio.data[0] = av.data() + pixels;
            audio.format = AUDIO_FORMAT_16BIT;
            audio.frames = samples;
            audio.samples_per_sec = 48000;
            audio.speakers = SPEAKERS_STEREO;
            audio.timestamp = pts;
            obs_source_output_audio(owner, &audio);
            ++submitted;
        }
        consumed.store(pos + 1, std::memory_order_release);
    }

    void run() noexcept
    {
        DWORD index = 0;
        HANDLE task = AvSetMmThreadCharacteristicsW(L"Playback", &index);
        try {
            while (transfer(nullptr, 0)) {
                consume();
                DisconnectNamedPipe(pipe);
            }
        } catch (...) {
            finish_show();
            blog(LOG_ERROR, "[pulsar-studio] reader stopped");
        }
        if (task) AvRevertMmThreadCharacteristics(task);
    }
};

void *create_input(obs_data_t *, obs_source_t *owner)
{
    try {
        auto in = std::make_unique<Input>();
        in->owner = owner;
        if (!in->ready || !in->stop) return nullptr;
        in->pipe = CreateNamedPipeA(pipe_name.c_str(), PIPE_ACCESS_INBOUND | FILE_FLAG_OVERLAPPED |
                                    FILE_FLAG_FIRST_PIPE_INSTANCE, PIPE_TYPE_BYTE | PIPE_READMODE_BYTE |
                                    PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1, 0, 262144, 0, nullptr);
        if (in->pipe == INVALID_HANDLE_VALUE) return nullptr;
        obs_source_set_async_unbuffered(owner, true);
        if (track_ticks && GetPriorityClass(GetCurrentProcess()) == NORMAL_PRIORITY_CLASS)
            in->raised = SetPriorityClass(GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS) != 0;
        in->reader = std::thread(&Input::run, in.get());
        return in.release();
    } catch (...) {
        return nullptr;
    }
}
} // namespace

void register_studio_input()
{
    const char *id = std::getenv("PULSAR_STUDIO_PIPE");
    if (!id || std::strlen(id) < 16 || std::strlen(id) > 48 ||
        std::strspn(id, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-") != std::strlen(id))
        return;
    packed_prime = parse_prime(std::getenv("PULSAR_STUDIO_PRIME_FRAMES"));
    if (!packed_prime) {
        blog(LOG_ERROR, "[pulsar-studio] PULSAR_STUDIO_PRIME_FRAMES must be a digit from 2 through 8");
        return;
    }
    pipe_name = R"(\\.\pipe\pulsar-studio-)";
    pipe_name += id;
    if (std::getenv("PULSAR_STUDIO_CLOCK")) {
        if (auto* global = obs_get_proc_handler()) {
            proc_handler_add(global, "void pulsar_studio_tick(in int pts, out bool found, out int tick)",
                             lookup_tick, nullptr);
            track_ticks = true;
        }
    }
    static obs_source_info info{};
    info.id = "pulsar_studio";
    info.type = OBS_SOURCE_TYPE_INPUT;
    info.output_flags = OBS_SOURCE_ASYNC_VIDEO | OBS_SOURCE_AUDIO;
    info.get_name = [](void *) { return "Pulsar Studio"; };
    info.create = create_input;
    info.video_tick = [](void *p, float) { static_cast<Input *>(p)->tick(); };
    info.destroy = [](void *p) { delete static_cast<Input *>(p); };
    obs_register_source(&info);
}
