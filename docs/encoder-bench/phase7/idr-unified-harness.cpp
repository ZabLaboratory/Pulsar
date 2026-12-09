// Harnais C++ - dispatcher IDR unifie (objectif 2, phase 5, chantier 1).
//
// Les fonctions parse_take_idr_mode() et PulsarFrontendAPI::requestTakeIdr()
// sont COPIEES OCTET POUR OCTET depuis le stub patche (voir
// check_idr_unified.py U29/U30) ; les deux autres methodes (requestTakeIdrOnTake,
// requestTakeIdrViaPatch62) sont recopiees du stub avec les seuls appels libobs
// remplaces par des doublures comptables (obs_encoder_update,
// obs_encoder_request_keyframe, obs_data_create, blog).
//
// Compilation :
//   g++ -std=c++17 -Wall -Wextra -Werror -DOBS_ENCODER_REQUEST_KEYFRAME=1
//       idr-unified-harness.cpp -o harness-fork   # build contre le fork 0065
//   g++ -std=c++17 -Wall -Wextra -Werror
//       idr-unified-harness.cpp -o harness-stock  # build contre libobs stock
// Les deux binaires doivent afficher ALL CHECKS PASSED.
#include <atomic>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <string>

// --- Doublures libobs -------------------------------------------------------
enum { LOG_INFO = 0, LOG_WARNING = 1 };
static int g_blog_warnings = 0;
inline void blog(int level, const char *, ...)
{
    if (level == LOG_WARNING)
        ++g_blog_warnings;
}

struct OBSDataAutoRelease {
};
inline OBSDataAutoRelease obs_data_create()
{
    return OBSDataAutoRelease{};
}

struct obs_encoder_t {
};
static int g_update_calls = 0;
static int g_keyframe_calls = 0;
static bool g_keyframe_accept = true;
inline void obs_encoder_update(obs_encoder_t *, OBSDataAutoRelease)
{
    ++g_update_calls;
}
inline bool obs_encoder_request_keyframe(obs_encoder_t *)
{
    ++g_keyframe_calls;
    return g_keyframe_accept;
}

// --- Code sous test (copie exacte du stub) ----------------------------------
// L'enum est copiee du stub (ligne exacte) ; les fonctions ci-dessous sont
// copiees octet pour octet (voir check_idr_unified.py U29/U30).
enum class TakeIdrMode : uint8_t { Off = 0, Reconfigure = 1, Patch62 = 2 };
TakeIdrMode parse_take_idr_mode(const char *value, bool legacyReconfigure)
{
    if (!value) {
        if (legacyReconfigure) {
            blog(LOG_INFO, "[pulsar-take-idr] PULSAR_TAKE_IDR_MODE absente, alias "
                 "historique PULSAR_TAKE_IDR_RECONFIGURE=1 -> mode=reconfigure");
            return TakeIdrMode::Reconfigure;
        }
        return TakeIdrMode::Off;
    }
    std::string lower;
    for (const char *p = value; *p; ++p)
        lower.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(*p))));
    if (lower == "off" || lower == "0" || lower == "false" || lower == "no")
        return TakeIdrMode::Off;
    if (lower == "reconfigure")
        return TakeIdrMode::Reconfigure;
    if (lower == "patch62")
        return TakeIdrMode::Patch62;
    blog(LOG_WARNING, "[pulsar-take-idr] PULSAR_TAKE_IDR_MODE='%s' inconnue "
         "(attendu patch62|reconfigure|off) -> off (GOP long + scenecut)", value);
    return TakeIdrMode::Off;
}
const char *take_idr_mode_name(TakeIdrMode mode)
{
    switch (mode) {
    case TakeIdrMode::Reconfigure: return "reconfigure";
    case TakeIdrMode::Patch62: return "patch62";
    case TakeIdrMode::Off:
    default: return "off";
    }
}

class PulsarFrontendAPI {
public:
    obs_encoder_t *videoEncoder = nullptr;
    std::atomic<bool> videoEncoderIsNvenc{false};
    std::atomic<bool> videoEncoderIsCqp{false};
    std::atomic<bool> takeIdrReconfigureEnabled{false};
    std::atomic<TakeIdrMode> takeIdrMode{TakeIdrMode::Off};
    std::atomic<uint64_t> takeIdrServedFrameId{(std::numeric_limits<uint64_t>::max)()};

    void requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId);
    void requestTakeIdr(const std::string &takeId, uint64_t frameId);
    bool requestTakeIdrViaPatch62(const std::string &takeId, uint64_t frameId);

    // Modele du snapshot setup() (stub : apres encoderFamily = ...).
    void setup_snapshot(bool isNvenc, bool isCqp, const char *modeEnv, bool legacyReconfigure)
    {
        videoEncoderIsNvenc.store(videoEncoder && isNvenc, std::memory_order_release);
        videoEncoderIsCqp.store(videoEncoder && isCqp, std::memory_order_release);
        takeIdrMode.store(parse_take_idr_mode(modeEnv, legacyReconfigure),
                          std::memory_order_release);
        takeIdrReconfigureEnabled.store(
            takeIdrMode.load(std::memory_order_acquire) == TakeIdrMode::Reconfigure,
            std::memory_order_release);
    }

    // Modele du teardown() (stub : avant obs_encoder_release).
    void teardown_clear()
    {
        videoEncoderIsNvenc.store(false, std::memory_order_release);
        videoEncoderIsCqp.store(false, std::memory_order_release);
        takeIdrReconfigureEnabled.store(false, std::memory_order_release);
        takeIdrMode.store(TakeIdrMode::Off, std::memory_order_release);
        takeIdrServedFrameId.store((std::numeric_limits<uint64_t>::max)(),
                                   std::memory_order_release);
        videoEncoder = nullptr;
    }
};

void PulsarFrontendAPI::requestTakeIdrOnTake(const std::string &takeId, uint64_t frameId)
{
    if (!takeIdrReconfigureEnabled.load(std::memory_order_acquire) || !videoEncoder)
        return;
    if (!videoEncoderIsNvenc.load(std::memory_order_acquire)) {
        blog(LOG_INFO,
             "[pulsar-take-idr] Take %s frame %llu: reconfigure detour skipped "
             "(encoder is not NVENC) - GOP long + scenecut applies",
             takeId.c_str(), static_cast<unsigned long long>(frameId));
        return;
    }
    if (videoEncoderIsCqp.load(std::memory_order_acquire)) {
        blog(LOG_INFO,
             "[pulsar-take-idr] Take %s frame %llu: reconfigure detour skipped "
             "(CQP: can_change_bitrate=false) - GOP long + scenecut applies",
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
bool PulsarFrontendAPI::requestTakeIdrViaPatch62(const std::string &takeId, uint64_t frameId)
{
#ifdef OBS_ENCODER_REQUEST_KEYFRAME
    if (!videoEncoder)
        return false;
    if (!obs_encoder_request_keyframe(videoEncoder)) {
        blog(LOG_INFO, "[pulsar-take-idr] Take %s frame %llu: IDR request refused "
               "(encoder without keyframe support) - GOP long + scenecut applies",
               takeId.c_str(), static_cast<unsigned long long>(frameId));
        return false;
    }
    blog(LOG_INFO, "[pulsar-take-idr] Take %s frame %llu: IDR requested via patch62 "
           "(obs_encoder_request_keyframe)",
           takeId.c_str(), static_cast<unsigned long long>(frameId));
    return true;
#else
    // Stock libobs : le fork n'a pas ete reconstruit avec le patch 0065.
    // L'avertissement est emis une fois au boot (setup) ; ici, silence -
    // un log par Take spammerait. Aucune IDR forcee, GOP long + scenecut.
    (void)takeId;
    (void)frameId;
    return false;
#endif
}
void PulsarFrontendAPI::requestTakeIdr(const std::string &takeId, uint64_t frameId)
{
    const TakeIdrMode mode = takeIdrMode.load(std::memory_order_acquire);
    if (mode == TakeIdrMode::Off)
        return;
    if (takeIdrServedFrameId.exchange(frameId, std::memory_order_acq_rel) == frameId)
        return; // deja servi pour ce Take : pas de seconde IDR
    if (!videoEncoder)
        return;
    if (mode == TakeIdrMode::Patch62) {
        requestTakeIdrViaPatch62(takeId, frameId);
        return;
    }
    requestTakeIdrOnTake(takeId, frameId);
}

// --- Tests ------------------------------------------------------------------
static int g_failures = 0;
#define CHECK(cond, label)                                                     \
    do {                                                                       \
        if (cond) {                                                            \
            printf("PASS %s\n", label);                                       \
        } else {                                                               \
            printf("FAIL %s\n", label);                                       \
            ++g_failures;                                                      \
        }                                                                      \
    } while (0)

static void reset_counters()
{
    g_update_calls = 0;
    g_keyframe_calls = 0;
    g_keyframe_accept = true;
}

int main()
{
    obs_encoder_t enc;
    PulsarFrontendAPI api;
    api.videoEncoder = &enc;

    // --- 1. Parseur de mode --------------------------------------------------
    CHECK(parse_take_idr_mode(nullptr, false) == TakeIdrMode::Off, "parse: absent -> off (defaut)");
    CHECK(parse_take_idr_mode(nullptr, true) == TakeIdrMode::Reconfigure,
          "parse: absent + alias legacy -> reconfigure");
    CHECK(parse_take_idr_mode("patch62", false) == TakeIdrMode::Patch62, "parse: patch62");
    CHECK(parse_take_idr_mode("Patch62", false) == TakeIdrMode::Patch62,
          "parse: Patch62 (insensible a la casse)");
    CHECK(parse_take_idr_mode("RECONFIGURE", false) == TakeIdrMode::Reconfigure,
          "parse: RECONFIGURE (insensible a la casse)");
    CHECK(parse_take_idr_mode("off", false) == TakeIdrMode::Off, "parse: off");
    CHECK(parse_take_idr_mode("0", false) == TakeIdrMode::Off, "parse: 0 -> off");
    CHECK(parse_take_idr_mode("", false) == TakeIdrMode::Off, "parse: vide -> off");
    CHECK(parse_take_idr_mode("bogus", false) == TakeIdrMode::Off, "parse: inconnue -> off");
    CHECK(parse_take_idr_mode("patch62", true) == TakeIdrMode::Patch62,
          "parse: MODE gagne sur l'alias legacy");
    CHECK(std::string(take_idr_mode_name(TakeIdrMode::Patch62)) == "patch62",
          "mode_name: patch62");
    CHECK(std::string(take_idr_mode_name(TakeIdrMode::Reconfigure)) == "reconfigure",
          "mode_name: reconfigure");
    CHECK(std::string(take_idr_mode_name(TakeIdrMode::Off)) == "off", "mode_name: off");

    // --- 2. Mode off : rien ne se passe ---------------------------------------
    reset_counters();
    api.setup_snapshot(true, false, "off", false);
    api.requestTakeIdr("take-1", 100);
    CHECK(g_update_calls == 0 && g_keyframe_calls == 0, "off: aucune IDR demandee");

    // --- 3. Reconfigure, NVENC CBR : une seule IDR par Take -------------------
    reset_counters();
    api.setup_snapshot(true, false, "reconfigure", false);
    api.requestTakeIdr("take-2", 200);
    CHECK(g_update_calls == 1 && g_keyframe_calls == 0, "reconfigure NVENC CBR: update x1");
    api.requestTakeIdr("take-2", 200); // double dispatch du meme Take
    CHECK(g_update_calls == 1, "reconfigure: double dispatch meme frameId = toujours x1");
    api.requestTakeIdr("take-3", 201); // Take suivant
    CHECK(g_update_calls == 2, "reconfigure: Take suivant = x2");

    // --- 4. Reconfigure, hors couverture : no-op -------------------------------
    reset_counters();
    api.setup_snapshot(false, false, "reconfigure", false); // x264
    api.requestTakeIdr("take-4", 300);
    CHECK(g_update_calls == 0, "reconfigure x264: no-op");
    reset_counters();
    api.setup_snapshot(true, true, "reconfigure", false); // NVENC CQP
    api.requestTakeIdr("take-5", 301);
    CHECK(g_update_calls == 0, "reconfigure NVENC CQP: no-op");
    reset_counters();
    api.videoEncoder = nullptr;
    api.setup_snapshot(true, false, "reconfigure", false);
    api.requestTakeIdr("take-6", 302);
    CHECK(g_update_calls == 0, "reconfigure encodeur null: no-op");
    api.videoEncoder = &enc;

    // --- 5. Alias legacy --------------------------------------------------------
    reset_counters();
    api.setup_snapshot(true, false, nullptr, true); // PULSAR_TAKE_IDR_RECONFIGURE=1
    api.requestTakeIdr("take-7", 400);
    CHECK(g_update_calls == 1, "alias legacy: reconfigure arme sans MODE");

    // --- 6. Patch62 --------------------------------------------------------------
#ifdef OBS_ENCODER_REQUEST_KEYFRAME
    reset_counters();
    api.setup_snapshot(true, false, "patch62", false);
    api.requestTakeIdr("take-8", 500);
    CHECK(g_keyframe_calls == 1 && g_update_calls == 0,
          "patch62 (fork): request_keyframe x1, pas de reconfigure");
    api.requestTakeIdr("take-8", 500); // double dispatch du meme Take
    CHECK(g_keyframe_calls == 1, "patch62: double dispatch meme frameId = toujours x1");
    api.requestTakeIdr("take-9", 501);
    CHECK(g_keyframe_calls == 2, "patch62: Take suivant = x2");
    // Refus (QSV/AMF) : pas de repli vers l'autre mecanisme.
    reset_counters();
    g_keyframe_accept = false;
    api.setup_snapshot(false, false, "patch62", false);
    api.requestTakeIdr("take-10", 600);
    CHECK(g_keyframe_calls == 1 && g_update_calls == 0,
          "patch62 refuse: 1 tentative, pas de repli reconfigure");
    g_keyframe_accept = true;
#else
    reset_counters();
    api.setup_snapshot(true, false, "patch62", false);
    api.requestTakeIdr("take-11", 700);
    CHECK(g_keyframe_calls == 0 && g_update_calls == 0,
          "patch62 (stock libobs): no-op, pas de repli reconfigure");
#endif

    // --- 7. Teardown : le garde-fou est reinitialise ------------------------------
    reset_counters();
    api.setup_snapshot(true, false, "reconfigure", false);
    api.requestTakeIdr("take-12", 800);
    CHECK(g_update_calls == 1, "teardown: Take servi avant reset");
    api.videoEncoder = &enc;
    api.teardown_clear();
    CHECK(api.takeIdrMode.load() == TakeIdrMode::Off, "teardown: mode remis a off");
    api.videoEncoder = &enc;
    api.setup_snapshot(true, false, "reconfigure", false);
    api.requestTakeIdr("take-12", 800); // meme frameId, apres reset
    CHECK(g_update_calls == 2, "teardown: meme frameId reservi apres reset");

    if (g_failures == 0) {
        printf("\nALL CHECKS PASSED\n");
        return 0;
    }
    printf("\n%d CHECK(S) FAILED\n", g_failures);
    return 1;
}
