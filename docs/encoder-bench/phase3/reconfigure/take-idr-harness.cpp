// Harnais g++ — voie 3 reconfigure NVENC.
// Compile le CORPS EXACT de PulsarFrontendAPI::requestTakeIdrOnTake extrait
// du stub patché (pas une recopie), avec des déclarations obs factices, et
// vérifie la table de vérité du gating : NVENC + CBR/VBR + armé => update
// appelé ; tout autre cas => no-op. Ne prouve pas la compilation MSVC du
// fichier complet (en-têtes OBS/Qt absents ici) — voir le rapport.
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

// ---- Faux obs (signatures réelles, corps factices) ----
using obs_encoder_t = void;
using obs_data_t = void;
enum { LOG_INFO = 1 };
static int g_update_calls = 0;
static int g_log_calls = 0;
static obs_data_t *obs_data_create() { return nullptr; }
static void obs_encoder_update(obs_encoder_t *, obs_data_t *) { ++g_update_calls; }
static void blog(int, const char *, ...) { ++g_log_calls; }
struct OBSDataAutoRelease {
    OBSDataAutoRelease(obs_data_t *) {}
    operator obs_data_t *() { return nullptr; }
};

class Harness {
public:
    obs_encoder_t *videoEncoder = nullptr;
    std::atomic<bool> videoEncoderIsNvenc{false};
    std::atomic<bool> videoEncoderIsCqp{false};
    std::atomic<bool> takeIdrReconfigureEnabled{false};
    void requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId);
};

void Harness::requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId)
{
    if (!takeIdrReconfigureEnabled.load(std::memory_order_acquire) || !videoEncoder)
        return;
    if (!videoEncoderIsNvenc.load(std::memory_order_acquire)) {
        blog(LOG_INFO,
             "[pulsar-take-idr] Take %s frame %llu: reconfigure detour skipped "
             "(encoder is not NVENC) — GOP long + scenecut applies",
             takeId.c_str(), static_cast<unsigned long long>(frameId));
        return;
    }
    if (videoEncoderIsCqp.load(std::memory_order_acquire)) {
        blog(LOG_INFO,
             "[pulsar-take-idr] Take %s frame %llu: reconfigure detour skipped "
             "(CQP: can_change_bitrate=false) — GOP long + scenecut applies",
             takeId.c_str(), static_cast<unsigned long long>(frameId));
        return;
    }
    OBSDataAutoRelease settings = obs_data_create();
    obs_encoder_update(videoEncoder, settings);
    blog(LOG_INFO,
         "[pulsar-take-idr] Take %s frame %llu: NVENC reconfigure requested "
         "(forceIDR on next encode)",
         takeId.c_str(), static_cast<unsigned long long>(frameId));
}

static int failures = 0;
#define EXPECT(cond, label) do { \
    if (cond) { printf("PASS %s\n", label); } \
    else { printf("FAIL %s\n", label); ++failures; } } while (0)

int main()
{
    Harness h;
    static char enc;
    h.videoEncoder = &enc;

    // 1. Détour désarmé (défaut) => no-op, même en NVENC CBR.
    h.takeIdrReconfigureEnabled = false; h.videoEncoderIsNvenc = true; h.videoEncoderIsCqp = false;
    g_update_calls = 0; h.requestTakeIdrOnTake("take-1", 100);
    EXPECT(g_update_calls == 0, "desarme => no-op");

    // 2. Armé + NVENC + CBR => update appelé exactement 1 fois.
    h.takeIdrReconfigureEnabled = true; h.videoEncoderIsNvenc = true; h.videoEncoderIsCqp = false;
    g_update_calls = 0; h.requestTakeIdrOnTake("take-2", 200);
    EXPECT(g_update_calls == 1, "arme + NVENC + CBR => update x1");

    // 3. Armé + NVENC + CQP => no-op (can_change_bitrate=false).
    h.takeIdrReconfigureEnabled = true; h.videoEncoderIsNvenc = true; h.videoEncoderIsCqp = true;
    g_update_calls = 0; h.requestTakeIdrOnTake("take-3", 300);
    EXPECT(g_update_calls == 0, "arme + NVENC + CQP => no-op");

    // 4. Armé + x264 (non-NVENC) => no-op.
    h.takeIdrReconfigureEnabled = true; h.videoEncoderIsNvenc = false; h.videoEncoderIsCqp = false;
    g_update_calls = 0; h.requestTakeIdrOnTake("take-4", 400);
    EXPECT(g_update_calls == 0, "arme + x264 => no-op");

    // 5. Armé + NVENC + CBR mais encodeur null => no-op (jamais de crash).
    h.takeIdrReconfigureEnabled = true; h.videoEncoderIsNvenc = true; h.videoEncoderIsCqp = false;
    h.videoEncoder = nullptr;
    g_update_calls = 0; h.requestTakeIdrOnTake("take-5", 500);
    EXPECT(g_update_calls == 0, "arme + NVENC + CBR + encodeur null => no-op");

    // 6. Armé + NVENC + VBR (isCqp=false) => update appelé (VBR couvert).
    h.videoEncoder = &enc;
    h.takeIdrReconfigureEnabled = true; h.videoEncoderIsNvenc = true; h.videoEncoderIsCqp = false;
    g_update_calls = 0; h.requestTakeIdrOnTake("take-6", 600);
    EXPECT(g_update_calls == 1, "arme + NVENC + VBR => update x1");

    printf(failures == 0 ? "ALL CHECKS PASSED\n" : "FAILURES: %d\n", failures);
    return failures == 0 ? 0 : 1;
}
