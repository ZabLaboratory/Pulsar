#!/usr/bin/env python3
"""Applique le chantier ROI phase 2 aux sources Pulsar (tête de branche).

Usage :
  python3 apply-scene-hints.py --stub <pulsar-frontend-stub.cpp> \
      --ms <plugin-main.cpp>

Ne fait que des remplacements de chaînes exactes, chacun vérifié
(occurrence unique, sinon arrêt). Ne pousse rien, ne touche pas à main.
Génère le diff avec : diff -u --label a/<chemin> --label b/<chemin>.

Ancres vérifiées par grep via gh.py le 2026-12-09 (voir
PHASE2-ROI-DESIGN-2026-12-09.md §2) :
  stub : sha a80a4c5b (7938 lignes), multi-stream : sha e46c94d0 (3316 lignes).
"""
import argparse
import sys

STUB_EDITS = []
MS_EDITS = []


def edit(lst, name, old, new):
    lst.append((name, old, new))


# ---------------------------------------------------------------- stub
edit(STUB_EDITS, "S1-include", '''#include "pulsar-runtime-telemetry.h"
#include "pulsar-runtime-telemetry-signals.h"''',
'''#include "pulsar-runtime-telemetry.h"
#include "pulsar-runtime-telemetry-signals.h"
#include "pulsar-scene-hints.h" // Pulsar objectif 2, phase 2 (ROI) : logique pure des hints''')

edit(STUB_EDITS, "S2-install-procs", '''        proc_handler_add(global,
                         "void pulsar_runtime_telemetry_snapshot_frame(out bool valid, out int server_seq, "
                         "out int frame_id, out int pts_ns, out int program_revision, out int preview_revision, "
                         "out int role_map_revision, out string runtime_instance_id, out string command_id, "
                         "out string intent_id, out string take_command_id)",
                         &SnapshotFrame, this);
    }''',
'''        proc_handler_add(global,
                         "void pulsar_runtime_telemetry_snapshot_frame(out bool valid, out int server_seq, "
                         "out int frame_id, out int pts_ns, out int program_revision, out int preview_revision, "
                         "out int role_map_revision, out string runtime_instance_id, out string command_id, "
                         "out string intent_id, out string take_command_id)",
                         &SnapshotFrame, this);

        // Pulsar objectif 2, phase 2 (ROI) : le pont proc par lequel
        // pulsar-multi-stream transmet un hint validé (JSON). La réponse
        // synchrone (accepted / applied_regions / reason) remonte dans la
        // réponse vendor pulsar:SetSceneHints. Le snapshot expose les
        // compteurs de décisions ROI (appliquée / rejetée / périmée).
        proc_handler_add(global,
                         "void pulsar_scene_hints_set(in string hints_json, out bool accepted, "
                         "out int applied_regions, out string reason)",
                         &SceneHintsSet, this);
        proc_handler_add(global,
                         "void pulsar_scene_hints_snapshot_frame(out bool valid, out int applied_regions, "
                         "out int rejected, out int expired, out int last_frame_id, out string last_decision)",
                         &SceneHintsSnapshotFrame, this);
    }''')

edit(STUB_EDITS, "S3-public-methods", '''    std::string runtimeInstanceId()
    {
        std::lock_guard<std::mutex> lock(stateMutex_);
        return runtimeInstanceId_.empty() ? std::string("pulsar-runtime") : runtimeInstanceId_;
    }''',
'''    std::string runtimeInstanceId()
    {
        std::lock_guard<std::mutex> lock(stateMutex_);
        return runtimeInstanceId_.empty() ? std::string("pulsar-runtime") : runtimeInstanceId_;
    }

    // Pulsar objectif 2, phase 2 (ROI) : ré-applique la carte ROI au Take.
    // Appelé depuis PulsarFrontendAPI::OnDualLaneCutCommitted après commit(),
    // jamais sous un autre verrou : ne bloque jamais le Take (fail-open).
    //   - hint frais (reçu il y a <= 500 ms, frame_id monotone) : clear_roi
    //     puis re-pose des régions validées (fond d'abord, texte ensuite).
    //   - hint absent/périmé : clear_roi seul, sauf carte par défaut opt-in
    //     (PULSAR_SCENE_HINTS_DEFAULT_MAP=1).
    //   - encodeur absent (pas encore créé) : no-op, le hint reste stocké.
    void refreshEncoderRoiOnTake(uint64_t frameId)
    {
        std::lock_guard<std::mutex> lock(stateMutex_);
        refreshEncoderRoiOnTakeLocked(frameId);
    }

    // Compteurs de décisions ROI, lus par le proc snapshot (télémétrie).
    void sceneHintsSnapshot(int &appliedRegions, int &rejected, int &expired, long long &lastFrameId,
                            std::string &lastDecision)
    {
        std::lock_guard<std::mutex> lock(stateMutex_);
        appliedRegions = sceneHints_.lastAppliedRegions;
        rejected = sceneHints_.rejectedTotal;
        expired = sceneHints_.expiredTotal;
        lastFrameId = static_cast<long long>(sceneHints_.lastAcceptedFrameId);
        lastDecision = sceneHints_.lastDecision;
    }''')

edit(STUB_EDITS, "S4a-state", '''    // Non-owning: setup owns the encoder; teardown stops and joins the
    // resource sampler before releasing it.
    obs_encoder_t *videoEncoder_ = nullptr;''',
'''    // Non-owning: setup owns the encoder; teardown stops and joins the
    // resource sampler before releasing it.
    obs_encoder_t *videoEncoder_ = nullptr;

    // Pulsar objectif 2, phase 2 (ROI) : dernier hint validé + compteurs
    // de décisions. Protégé par stateMutex_ (comme videoEncoder_).
    // Le hint est une optimisation : toute erreur laisse l'encodeur
    // inchangé (fail-open).
    struct SceneHintsState {
        bool hasHint = false;
        pulsar_scene_hints::ValidatedHint hint;
        int64_t receivedMonoNs = 0; // nowNs() à la réception (TTL 500 ms)
        uint64_t lastAcceptedFrameId = 0;
        int lastAppliedRegions = 0;
        int rejectedTotal = 0;
        int expiredTotal = 0;
        std::string lastDecision = "none";
    };
    SceneHintsState sceneHints_;''')

edit(STUB_EDITS, "S4b-private-methods", '''    static void CancelTake(void *param, calldata_t *)
    {
        auto *self = static_cast<PulsarRuntimeTelemetry *>(param);
        if (self)
            self->cancelPending();
    }''',
'''    static void CancelTake(void *param, calldata_t *)
    {
        auto *self = static_cast<PulsarRuntimeTelemetry *>(param);
        if (self)
            self->cancelPending();
    }

    // Pulsar objectif 2, phase 2 (ROI) : la carte par défaut n'est
    // appliquée qu'avec l'opt-in explicite PULSAR_SCENE_HINTS_DEFAULT_MAP=1
    // (la bande texte 1160x180 est celle du banc phase 1, pas une vérité
    // universelle : sur une vraie scène live elle doit être re-mesurée).
    // Lue une seule fois (static local), jamais par une requête.
    static bool defaultSceneHintsMapEnabled()
    {
        static const bool enabled = [] {
            const char *e = std::getenv("PULSAR_SCENE_HINTS_DEFAULT_MAP");
            if (!e || !*e)
                return false;
            return std::strcmp(e, "1") == 0 || std::strcmp(e, "true") == 0 ||
                   std::strcmp(e, "on") == 0 || std::strcmp(e, "yes") == 0;
        }();
        return enabled;
    }

    // Ajoute les régions (déjà clearées) à l'encodeur, en ignorant
    // silencieusement celles qui dépassent du cadre réel (les autres
    // s'appliquent). Met à jour compteurs et dernière décision.
    // Appelant : stateMutex_ déjà tenu, clear_roi déjà fait.
    void applyRegionsLocked(const std::vector<pulsar_scene_hints::Region> &regions, uint32_t width,
                            uint32_t height)
    {
        int applied = 0;
        for (const pulsar_scene_hints::Region &r : regions) {
            if (r.right > width || r.bottom > height)
                continue; // hors cadre encodeur : ignorée, les autres s'appliquent
            struct obs_encoder_roi roi;
            roi.top = r.top;
            roi.bottom = r.bottom;
            roi.left = r.left;
            roi.right = r.right;
            roi.priority = r.priority;
            if (obs_encoder_add_roi(videoEncoder_, &roi))
                ++applied;
        }
        sceneHints_.lastAppliedRegions = applied;
        if (!regions.empty()) {
            sceneHints_.lastDecision = applied == static_cast<int>(regions.size())
                                           ? "roi applied"
                                           : "roi partially applied (encoder refused some regions)";
            blog(LOG_INFO, "[pulsar-scene-hints] applied=%d/%zu frame_id=%llu encoder=%s",
                 applied, regions.size(),
                 static_cast<unsigned long long>(sceneHints_.lastAcceptedFrameId),
                 encoderFamily_.empty() ? "unknown" : encoderFamily_.c_str());
        }
    }

    // Applique le hint stocké s'il est frais, sinon efface la carte.
    // Appelant : stateMutex_ déjà tenu. Ne fait rien sans encodeur.
    void applyStoredHintLocked()
    {
        sceneHints_.lastAppliedRegions = 0;
        if (!videoEncoder_)
            return; // encodeur pas encore créé : le hint reste stocké
        obs_encoder_clear_roi(videoEncoder_);
        const uint32_t width = obs_encoder_get_width(videoEncoder_);
        const uint32_t height = obs_encoder_get_height(videoEncoder_);
        if (width == 0 || height == 0) {
            sceneHints_.lastDecision = "encoder size unknown";
            return;
        }
        if (!sceneHints_.hasHint) {
            sceneHints_.lastDecision = "no hint stored";
            return;
        }
        if (!pulsar_scene_hints::isFresh(sceneHints_.receivedMonoNs, nowNs())) {
            ++sceneHints_.expiredTotal;
            sceneHints_.lastDecision = "hint expired (TTL 500 ms)";
            blog(LOG_WARNING, "[pulsar-scene-hints] hint frame_id=%llu expired (TTL 500 ms), ROI cleared",
                 static_cast<unsigned long long>(sceneHints_.hint.frameId));
            return;
        }
        applyRegionsLocked(sceneHints_.hint.regions, width, height);
    }

    // Chemin Take : la carte de l'ancienne scène ne doit jamais survivre
    // au Take. clear_roi inconditionnel, puis re-pose du hint frais si
    // son frame_id ne dépasse pas la frame commise (un hint futur est
    // ignoré pour ce Take ; l'émetteur le renverra après le Take).
    // Appelant : stateMutex_ déjà tenu. Ne fait rien sans encodeur.
    void refreshEncoderRoiOnTakeLocked(uint64_t frameId)
    {
        sceneHints_.lastAppliedRegions = 0;
        if (!videoEncoder_)
            return;
        obs_encoder_clear_roi(videoEncoder_);
        const uint32_t width = obs_encoder_get_width(videoEncoder_);
        const uint32_t height = obs_encoder_get_height(videoEncoder_);
        if (width == 0 || height == 0) {
            sceneHints_.lastDecision = "encoder size unknown";
            return;
        }
        if (sceneHints_.hasHint && pulsar_scene_hints::isFresh(sceneHints_.receivedMonoNs, nowNs()) &&
            sceneHints_.hint.frameId <= frameId) {
            applyRegionsLocked(sceneHints_.hint.regions, width, height);
            return;
        }
        if (sceneHints_.hasHint &&
            !pulsar_scene_hints::isFresh(sceneHints_.receivedMonoNs, nowNs())) {
            ++sceneHints_.expiredTotal;
            sceneHints_.lastDecision = "hint expired (TTL 500 ms)";
        } else if (sceneHints_.hasHint) {
            sceneHints_.lastDecision = "hint frame_id after Take frame (ignored for this Take)";
        } else {
            sceneHints_.lastDecision = "no hint stored";
        }
        if (defaultSceneHintsMapEnabled()) {
            std::vector<pulsar_scene_hints::Region> fallback =
                pulsar_scene_hints::defaultMap(width, height);
            if (!fallback.empty())
                applyRegionsLocked(fallback, width, height);
        }
    }

    // Reçoit le JSON canonique du proc pulsar_scene_hints_set (transmis
    // par pulsar-multi-stream après validation vendor). Re-valide ici
    // (défense en profondeur : le proc ne fait pas confiance à l'appelant),
    // stocke, applique immédiatement. Toute erreur : rejet, encodeur
    // inchangé, compteurs mis à jour. Appelant : stateMutex_ déjà tenu.
    bool setSceneHintsFromJsonLocked(const std::string &hintsJson, int &appliedRegions,
                                    std::string &reason)
    {
        appliedRegions = 0;
        json v;
        try {
            v = json::parse(hintsJson);
        } catch (const std::exception &) {
            ++sceneHints_.rejectedTotal;
            sceneHints_.lastDecision = "roi rejected: hints_json not valid JSON";
            reason = "hints_json not valid JSON";
            return false;
        }
        auto fail = [&](const char *why) {
            ++sceneHints_.rejectedTotal;
            sceneHints_.lastDecision = std::string("roi rejected: ") + why;
            reason = why;
            return false;
        };
        if (!v.is_object())
            return fail("hints_json is not an object");
        if (!v.contains("frame_id") || !v["frame_id"].is_number_unsigned())
            return fail("frame_id (uint) required");
        const uint64_t frameId = v["frame_id"].get<uint64_t>();
        if (!v.contains("regions") || !v["regions"].is_array())
            return fail("regions (array, 1..16) required");
        bool cut = false;
        if (v.contains("cut")) {
            if (!v["cut"].is_boolean())
                return fail("cut must be a bool");
            cut = v["cut"].get<bool>();
        }
        double complexity = 0.0;
        bool hasComplexity = false;
        if (v.contains("complexity")) {
            if (!v["complexity"].is_number())
                return fail("complexity must be a number");
            complexity = v["complexity"].get<double>();
            hasComplexity = true;
        }
        std::vector<pulsar_scene_hints::RawRegion> raw;
        for (const json &item : v["regions"]) {
            if (!item.is_object())
                return fail("region is not an object");
            for (const char *key : {"top", "bottom", "left", "right", "priority"}) {
                if (!item.contains(key) || !item[key].is_number())
                    return fail("region field missing or not a number");
            }
            pulsar_scene_hints::RawRegion r;
            if (!item["top"].is_number_integer() || !item["bottom"].is_number_integer() ||
                !item["left"].is_number_integer() || !item["right"].is_number_integer())
                return fail("region coords must be integers");
            r.top = item["top"].get<int64_t>();
            r.bottom = item["bottom"].get<int64_t>();
            r.left = item["left"].get<int64_t>();
            r.right = item["right"].get<int64_t>();
            r.priority = item["priority"].get<double>();
            if (item.contains("class")) {
                if (!item["class"].is_string())
                    return fail("region class must be a string");
                r.cls = item["class"].get<std::string>();
            }
            raw.push_back(r);
        }
        pulsar_scene_hints::ValidationResult checked = pulsar_scene_hints::validate(
            frameId, raw, cut, complexity, hasComplexity, sceneHints_.lastAcceptedFrameId);
        if (!checked.ok)
            return fail(pulsar_scene_hints::rejectionReason(checked.reason));
        sceneHints_.hasHint = true;
        sceneHints_.hint = checked.hint;
        sceneHints_.receivedMonoNs = nowNs();
        sceneHints_.lastAcceptedFrameId = frameId;
        applyStoredHintLocked();
        appliedRegions = sceneHints_.lastAppliedRegions;
        reason = checked.clamped > 0 ? "ok, priorities clamped to +-0.3" : "ok";
        return true;
    }

    static void SceneHintsSet(void *param, calldata_t *cd)
    {
        auto *self = static_cast<PulsarRuntimeTelemetry *>(param);
        const char *hintsJson = calldata_string(cd, "hints_json");
        int appliedRegions = 0;
        std::string reason;
        bool accepted = false;
        if (self && hintsJson) {
            std::lock_guard<std::mutex> lock(self->stateMutex_);
            accepted = self->setSceneHintsFromJsonLocked(hintsJson, appliedRegions, reason);
        } else {
            reason = "hints_json missing";
        }
        calldata_set_bool(cd, "accepted", accepted);
        calldata_set_int(cd, "applied_regions", appliedRegions);
        calldata_set_string(cd, "reason", reason.c_str());
    }

    static void SceneHintsSnapshotFrame(void *param, calldata_t *cd)
    {
        auto *self = static_cast<PulsarRuntimeTelemetry *>(param);
        if (!self) {
            calldata_set_bool(cd, "valid", false);
            return;
        }
        int appliedRegions = 0;
        int rejected = 0;
        int expired = 0;
        long long lastFrameId = 0;
        std::string lastDecision;
        self->sceneHintsSnapshot(appliedRegions, rejected, expired, lastFrameId, lastDecision);
        calldata_set_bool(cd, "valid", true);
        calldata_set_int(cd, "applied_regions", appliedRegions);
        calldata_set_int(cd, "rejected", rejected);
        calldata_set_int(cd, "expired", expired);
        calldata_set_int(cd, "last_frame_id", lastFrameId);
        calldata_set_string(cd, "last_decision", lastDecision.c_str());
    }''')

edit(STUB_EDITS, "S5-init-early-return", '''        if (!tracePath || !*tracePath || !validIdentifier(runtimeId) || !validBuildRevision(buildRevision) ||
            !validHardwareLabel(traceHost) || !validHardwareLabel(traceGpu) || !producerTopologyValid ||
            !producerCountValid ||
            ((std::strcmp(producerTopology, "single_lane_reference") == 0 && parsedProducerCount != 1) ||
             (std::strcmp(producerTopology, "dual_lane_ab") == 0 && parsedProducerCount != 2))) {
            blog(LOG_WARNING,
                 "[pulsar-runtime-telemetry] trace disabled: exact build, host/GPU, and producer topology metadata are required");
            return;
        }''',
'''        if (!tracePath || !*tracePath || !validIdentifier(runtimeId) || !validBuildRevision(buildRevision) ||
            !validHardwareLabel(traceHost) || !validHardwareLabel(traceGpu) || !producerTopologyValid ||
            !producerCountValid ||
            ((std::strcmp(producerTopology, "single_lane_reference") == 0 && parsedProducerCount != 1) ||
             (std::strcmp(producerTopology, "dual_lane_ab") == 0 && parsedProducerCount != 2))) {
            blog(LOG_WARNING,
                 "[pulsar-runtime-telemetry] trace disabled: exact build, host/GPU, and producer topology metadata are required");
            // ROI (objectif 2, phase 2) : l'encodeur est retenu même quand
            // le traçage est désactivé — la ROI ne doit pas dépendre de
            // PULSAR_TRACE_*. Le sampler reste gardé par enabled_ /
            // resourceMode_ (voir la boucle resourceLoop).
            videoEncoder_ = videoEncoder;
            return;
        }''')

edit(STUB_EDITS, "S6-take-hook", '''    g_runtimeTelemetry.updateMixRoots(self->currentScene, self->previewScene);
    g_runtimeTelemetry.commit(frameId, ptsNs, committedOnAirLane, committedPreviewLane);''',
'''    g_runtimeTelemetry.updateMixRoots(self->currentScene, self->previewScene);
    g_runtimeTelemetry.commit(frameId, ptsNs, committedOnAirLane, committedPreviewLane);
    // Pulsar objectif 2, phase 2 (ROI) : le Take invalide la carte ROI de
    // l'ancienne scène (clear_roi) puis ré-applique le hint frais, sinon
    // la carte par défaut si PULSAR_SCENE_HINTS_DEFAULT_MAP=1. No-op sans
    // encodeur ; ne bloque jamais le Take (fail-open, voir
    // refreshEncoderRoiOnTake).
    g_runtimeTelemetry.refreshEncoderRoiOnTake(frameId);''')

# ---------------------------------------------------------------- multi-stream
edit(MS_EDITS, "M1-header-comment", '''//   StartAllDestinations
//   StopAllDestinations''',
'''//   StartAllDestinations
//   StopAllDestinations
//   SetSceneHints(frame_id, regions[], cut?, complexity?)
//       -> { accepted, applied_regions, reason, clamped } ; fail-open :
//          hint rejeté => encodeur inchangé (voir on_set_scene_hints).''')

edit(MS_EDITS, "M2a-registration", '''    obs_websocket_vendor_register_request(g_vendor, "SetVideoSettings",     on_set_video_settings,  nullptr);''',
'''    obs_websocket_vendor_register_request(g_vendor, "SetVideoSettings",     on_set_video_settings,  nullptr);
    obs_websocket_vendor_register_request(g_vendor, "SetSceneHints",        on_set_scene_hints,     nullptr);''')

edit(MS_EDITS, "M2b-count", '''    blog(LOG_INFO, "[pulsar-multi-stream] vendor 'pulsar' registered with 19 requests "''',
'''    blog(LOG_INFO, "[pulsar-multi-stream] vendor 'pulsar' registered with 20 requests "''')

MS_HANDLER = r'''// Pulsar objectif 2, phase 2 (ROI) — pulsar:SetSceneHints.
// Le vendor "pulsar" vit ici (pas dans le stub) ; l'encodeur vit dans le
// stub (PulsarRuntimeTelemetry::videoEncoder_). Le pont est le proc global
// libobs `pulsar_scene_hints_set` (même mécanisme que
// pulsar_multi_stream_emit_output_failed, sens inverse) : ce handler
// VALIDE (fail-open) puis transmet le hint canonique en JSON ; le stub
// re-valide, stocke, applique (obs_encoder_add_roi) et répond de façon
// synchrone (accepted / applied_regions / reason).
//
// Contrat (rapport recherche §3.2, fail-open) :
//   frame_id : int, monotone (un frame_id inférieur au dernier accepté
//              est rejeté côté stub comme périmé) ; regions : 1..16 objets
//              {top,bottom,left,right (int, >= 16 px de côté), class
//              ("text"|"background"), priority (double, |p| <= 0,3)} ;
//              cut : bool optionnel ; complexity : double optionnel [0,1].
//   Tout dépassement rejette le hint EN ENTIER (pas de demi-application) ;
//   un hint rejeté ou absent laisse l'encodeur strictement inchangé.
//   Priorités : signe libobs (priorité > 0 = meilleure qualité, qp_offset
//   = -51 * priorité) — l'inverse du qoffset ffmpeg. La carte par défaut
//   (texte -0,1 / fond +0,1 en qoffset) vaut texte +0,1 / fond -0,1 ici.
//
// Limites : la géométrie cadre (right <= width, bottom <= height) est
// contrôlée côté stub contre la taille réelle de l'encodeur, pas ici
// (la sortie streaming peut ne pas exister au moment de l'appel).
// complexity est stockée, pas encore utilisée par l'encodeur (M4/M5).
// cut est validé, stocké et journalisé, mais ne déclenche aucune action
// encodeur à lui seul : le Take réel (takeCommitted) reste la seule
// source de vérité des coupes.
static void on_set_scene_hints(obs_data_t *req, obs_data_t *res, void *)
{
    auto reject = [&](const char *reason) {
        obs_data_set_bool(res, "accepted", false);
        obs_data_set_string(res, "reason", reason);
        obs_data_set_int(res, "applied_regions", 0);
    };

    if (!req) {
        reject("empty request");
        return;
    }
    if (!obs_data_has_user_value(req, "frame_id")) {
        reject("frame_id (int) required");
        return;
    }
    const long long frameId = obs_data_get_int(req, "frame_id");
    if (frameId < 0) {
        reject("frame_id must be >= 0");
        return;
    }
    // obs_data_get_array rend un pointeur EMPRUNTÉ (propriété de req) :
    // ne pas le libérer. Les items, eux, sont addrefés et libérés par
    // OBSDataAutoRelease (voir obs-data.c : obs_data_array_item).
    obs_data_array_t *regionsArr = obs_data_get_array(req, "regions");
    if (!regionsArr) {
        reject("regions (array, 1..16) required");
        return;
    }
    const size_t n = obs_data_array_count(regionsArr);
    if (n == 0 || n > 16) {
        reject("regions must contain 1..16 entries");
        return;
    }

    bool cut = false;
    if (obs_data_has_user_value(req, "cut"))
        cut = obs_data_get_bool(req, "cut");
    double complexity = 0.0;
    bool hasComplexity = false;
    if (obs_data_has_user_value(req, "complexity")) {
        complexity = obs_data_get_double(req, "complexity");
        if (complexity < 0.0 || complexity > 1.0) {
            reject("complexity must be in [0,1]");
            return;
        }
        hasComplexity = true;
    }

    // Validation + sérialisation JSON canonique (nombres validés, classes
    // d'un ensemble fermé : aucun échappement nécessaire). Tout échec
    // rejette le hint EN ENTIER, sans appel proc.
    std::ostringstream js;
    js << "{\"frame_id\":" << frameId << ",\"cut\":" << (cut ? "true" : "false");
    if (hasComplexity)
        js << ",\"complexity\":" << complexity;
    js << ",\"regions\":[";
    for (size_t i = 0; i < n; ++i) {
        OBSDataAutoRelease item = obs_data_array_item(regionsArr, i);
        if (!item) {
            reject("regions entry unreadable");
            return;
        }
        for (const char *key : {"top", "bottom", "left", "right", "priority"}) {
            if (!obs_data_has_user_value(item, key)) {
                reject("region field missing (top/bottom/left/right/priority required)");
                return;
            }
        }
        const long long top = obs_data_get_int(item, "top");
        const long long bottom = obs_data_get_int(item, "bottom");
        const long long left = obs_data_get_int(item, "left");
        const long long right = obs_data_get_int(item, "right");
        const double priority = obs_data_get_double(item, "priority");
        const char *clsRaw = obs_data_get_string(item, "class");
        const std::string cls = clsRaw ? clsRaw : "";
        if (top < 0 || left < 0 || bottom <= top || right <= left || bottom - top < 16 ||
            right - left < 16 || bottom > 16384 || right > 16384) {
            reject("region coords invalid (<16px, inverted, negative, or >16K)");
            return;
        }
        if (priority != priority || priority > 0.3 || priority < -0.3) {
            reject("region priority |p| > 0.3 (contract)");
            return;
        }
        if (!cls.empty() && cls != "text" && cls != "background") {
            reject("region class not in {text, background}");
            return;
        }
        if (i > 0)
            js << ",";
        js << "{\"top\":" << top << ",\"bottom\":" << bottom << ",\"left\":" << left
           << ",\"right\":" << right << ",\"priority\":" << priority << ",\"class\":\"" << cls << "\"}";
    }
    js << "]}";

    proc_handler_t *ph = obs_get_proc_handler();
    if (!ph) {
        reject("scene-hints proc unavailable (no global proc handler)");
        return;
    }
    calldata_t cd = {};
    calldata_set_string(&cd, "hints_json", js.str().c_str());
    if (!proc_handler_call(ph, "pulsar_scene_hints_set", &cd)) {
        calldata_free(&cd);
        reject("scene-hints proc unavailable (frontend-stub not installed?)");
        return;
    }
    const bool accepted = calldata_bool(&cd, "accepted");
    const long long applied = calldata_int(&cd, "applied_regions");
    const char *reason = calldata_string(&cd, "reason");
    calldata_free(&cd);
    obs_data_set_bool(res, "accepted", accepted);
    obs_data_set_int(res, "applied_regions", applied);
    obs_data_set_string(res, "reason", reason ? reason : "");
    obs_encoder_t *vEnc = nullptr, *aEnc = nullptr;
    get_current_encoders(vEnc, aEnc);
    if (vEnc)
        obs_data_set_string(res, "encoder_family", active_encoder_family(vEnc));
}

void on_set_video_settings(obs_data_t *req, obs_data_t *res, void *)
{'''

edit(MS_EDITS, "M3-handler", '''void on_set_video_settings(obs_data_t *req, obs_data_t *res, void *)
{''', MS_HANDLER)


def apply(path, edits):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for name, old, new in edits:
        count = text.count(old)
        if count != 1:
            print(f"FAIL {name}: ancre trouvée {count} fois (attendu 1) dans {path}")
            sys.exit(1)
        text = text.replace(old, new)
        print(f"ok {name}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", required=True)
    ap.add_argument("--ms", required=True)
    args = ap.parse_args()
    apply(args.stub, STUB_EDITS)
    apply(args.ms, MS_EDITS)
    print("toutes les ancres appliquées")


if __name__ == "__main__":
    main()
