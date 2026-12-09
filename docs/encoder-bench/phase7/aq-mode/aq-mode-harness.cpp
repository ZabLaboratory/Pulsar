// Harnais local du knob PULSAR_VIDEO_AQ_MODE (Phase 7, chantier 4).
//
// Les trois blocs ci-dessous sont la copie litterale du code patche dans
// plugins/pulsar-frontend-stub/src/pulsar-frontend-stub.cpp (parse,
// application x264, warnings non-x264 et fallback) ; seules les fonctions
// libobs sont remplacees par des simulacres (obs_data_* sur map,
// blog() qui capture). Le but : prouver la logique de decision (parse
// strict, defaut, x264-only, fallback byte-identique) sans MSVC ni OBS.
//
// Compilation : g++ -std=c++17 -Wall -Wextra -o aq-mode-harness aq-mode-harness.cpp
// Execution   : ./aq-mode-harness   (code 0 si tous les cas passent)
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#define LOG_INFO 0
#define LOG_WARNING 1

static std::vector<std::string> g_log;

static void blog(int level, const char *fmt, ...)
{
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    std::vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    g_log.push_back(std::string(level == LOG_WARNING ? "WARN " : "INFO ") + buf);
}

struct FakeData {
    std::map<std::string, std::string> kv;
};
using obs_data_t = FakeData;

static void obs_data_set_string(obs_data_t *s, const char *k, const char *v) { s->kv[k] = v; }
static void obs_data_set_int(obs_data_t *s, const char *k, long long v) { s->kv[k] = std::to_string(v); }
static void obs_data_clear(obs_data_t *s) { s->kv.clear(); }
static const char *obs_data_get_string(obs_data_t *s, const char *k)
{
    auto it = s->kv.find(k);
    return it == s->kv.end() ? "" : it->second.c_str();
}

// ---- Copie litterale du bloc parse (stub, apres PULSAR_VIDEO_PRESET) ----
static void parse_aq_mode(int &aqMode)
{
    if (const char *e = std::getenv("PULSAR_VIDEO_AQ_MODE"); e && *e) {
        char *end = nullptr;
        const long v = std::strtol(e, &end, 10);
        if (end && *end == '\0' && v >= 0 && v <= 3) aqMode = static_cast<int>(v);
        else blog(LOG_WARNING, "[pulsar-frontend-stub] PULSAR_VIDEO_AQ_MODE=%s "
                  "rejected (0..3); using x264 default", e);
    }
}

// ---- Copie litterale des blocs application + warnings (stub) -------------
// encoderId : id resolu ; reportFamily : famille affichee ; fallback :
// true si le chemin de repli x264 byte-identique est pris.
static void apply_aq_mode(obs_data_t *vEncSettings, int aqMode,
                          const char *encoderId, const char *reportFamily,
                          bool fallback)
{
    if (!fallback) {
        if (std::strcmp(encoderId, "obs_x264") == 0) {
            obs_data_set_string(vEncSettings, "tune", "zerolatency"); // x264-only knob
            if (aqMode != -1) {
                obs_data_set_string(vEncSettings, "x264opts",
                                    ("aq-mode=" + std::to_string(aqMode)).c_str());
                blog(LOG_INFO, "[pulsar-frontend-stub] x264 aq-mode=%d (%s)", aqMode,
                     aqMode == 0   ? "none"
                     : aqMode == 1 ? "variance"
                     : aqMode == 2 ? "autovariance"
                                   : "autovariance-biased");
            }
        }
        if (aqMode != -1 && std::strcmp(encoderId, "obs_x264") != 0) {
            blog(LOG_WARNING, "[pulsar-frontend-stub] PULSAR_VIDEO_AQ_MODE=%d ignored "
                 "for encoder '%s' (x264-only)", aqMode, reportFamily);
        }
    } else {
        // applyX264Defaults() dans le vrai stub : ne touche pas x264opts.
        obs_data_clear(vEncSettings);
        obs_data_set_int(vEncSettings, "bitrate", 6000);
        obs_data_set_string(vEncSettings, "rate_control", "CBR");
        obs_data_set_int(vEncSettings, "keyint_sec", 2);
        obs_data_set_string(vEncSettings, "preset", "veryfast");
        obs_data_set_string(vEncSettings, "profile", "high");
        obs_data_set_string(vEncSettings, "tune", "zerolatency");
        if (aqMode != -1)
            blog(LOG_WARNING, "[pulsar-frontend-stub] PULSAR_VIDEO_AQ_MODE=%d not applied: "
                 "x264 fallback is byte-for-byte today's behaviour (ADR §3.2(3))", aqMode);
    }
}

static bool has_log(const char *needle)
{
    for (auto &l : g_log)
        if (l.find(needle) != std::string::npos) return true;
    return false;
}

struct Case {
    const char *env; // nullptr = non definie
    const char *encoderId;
    const char *family;
    bool fallback;
    const char *expect_x264opts; // "" = absent
    const char *expect_log;      // sous-chaine attendue, "" = aucun log AQ
    const char *label;
};

int main()
{
    const Case cases[] = {
        {nullptr, "obs_x264", "x264", false, "", "", "unset x264 : defaut, rien pose"},
        {"3", "obs_x264", "x264", false, "aq-mode=3", "x264 aq-mode=3 (autovariance-biased)", "3 x264 : applique"},
        {"0", "obs_x264", "x264", false, "aq-mode=0", "x264 aq-mode=0 (none)", "0 x264 : applique"},
        {"1", "obs_x264", "x264", false, "aq-mode=1", "x264 aq-mode=1 (variance)", "1 x264 : applique"},
        {"2", "obs_x264", "x264", false, "aq-mode=2", "x264 aq-mode=2 (autovariance)", "2 x264 : applique"},
        {"4", "obs_x264", "x264", false, "", "PULSAR_VIDEO_AQ_MODE=4 rejected", "4 : rejete"},
        {"-1", "obs_x264", "x264", false, "", "PULSAR_VIDEO_AQ_MODE=-1 rejected", "-1 : rejete"},
        {"abc", "obs_x264", "x264", false, "", "PULSAR_VIDEO_AQ_MODE=abc rejected", "abc : rejete (piege atoi)"},
        {"3x", "obs_x264", "x264", false, "", "PULSAR_VIDEO_AQ_MODE=3x rejected", "3x : rejete"},
        {"", "obs_x264", "x264", false, "", "", "vide : traite comme absent"},
        {"3", "obs_nvenc", "nvenc", false, "", "PULSAR_VIDEO_AQ_MODE=3 ignored", "3 nvenc : ignore"},
        {"3", "obs_qsv", "qsv", false, "", "PULSAR_VIDEO_AQ_MODE=3 ignored", "3 qsv : ignore"},
        {"3", "obs_x264", "x264", true, "", "PULSAR_VIDEO_AQ_MODE=3 not applied", "3 fallback : non applique"},
        {nullptr, "obs_x264", "x264", true, "", "", "unset fallback : silencieux"},
    };
    int pass = 0, fail = 0;
    for (auto &c : cases) {
        g_log.clear();
        if (c.env) setenv("PULSAR_VIDEO_AQ_MODE", c.env, 1);
        else unsetenv("PULSAR_VIDEO_AQ_MODE");
        int aqMode = -1;
        parse_aq_mode(aqMode);
        FakeData s;
        apply_aq_mode(&s, aqMode, c.encoderId, c.family, c.fallback);
        const std::string got = obs_data_get_string(&s, "x264opts");
        bool ok = got == c.expect_x264opts
            && (c.expect_log[0] == '\0' ? !has_log("AQ_MODE") && !has_log("aq-mode=")
                                        : has_log(c.expect_log));
        // Le cas "unset" ne doit produire AUCUN log lie a AQ.
        if (c.expect_log[0] == '\0' && !g_log.empty()) ok = false;
        std::printf("%s %s (x264opts='%s' logs=%zu)\n", ok ? "PASS" : "FAIL",
                    c.label, got.c_str(), g_log.size());
        if (!ok) {
            for (auto &l : g_log) std::printf("      log: %s\n", l.c_str());
            ++fail;
        } else {
            ++pass;
        }
    }
    std::printf("%d/%d PASS\n", pass, pass + fail);
    return fail ? 1 : 0;
}
