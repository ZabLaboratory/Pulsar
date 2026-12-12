#pragma once

// Pulsar objectif 2, chantier ROI (phase 2) — logique de décision pure des
// hints de scène. Aucune dépendance libobs : les régions sont des plain
// structs, la conversion vers `struct obs_encoder_roi` a lieu à l'appel
// (PulsarRuntimeTelemetry). Ce fichier est compilable tel quel par le
// harnais local (g++) — toute la validation / clamp / tri / TTL y est
// testée sans Windows ni GPU.
//
// Rappel de signe (piège documenté) : la priorité libobs est l'OPPOSÉE du
// qoffset ffmpeg. Priorité > 0 = meilleure qualité (qp_offset = -51 *
// priority côté x264). La carte par défaut « texte -0,1 / fond +0,1 »
// s'énonce en qoffset ; en priorité libobs c'est texte +0,1 / fond -0,1.
//
// Règles (contrat vendor, rapport recherche §3.2 ; fail-open) :
//   - max 16 régions ; |priorité| contrat 0,3, absolu 0,5 (clamp puis
//     rejet au-delà) ; côtés >= 16 px (plancher libobs add_roi) ;
//     frame_id monotone ; hint périmé (TTL 500 ms) ignoré.
//   - tout dépassement malformé rejette le hint EN ENTIER (pas de
//     demi-application) ; un hint rejeté laisse l'encodeur inchangé.

#include <algorithm>
#include <cstdint>
#include <string>
#include <vector>

namespace pulsar_scene_hints {

inline constexpr std::size_t kMaxRegions = 16;
inline constexpr float kMaxContractPriority = 0.3f;
inline constexpr float kMaxAbsolutePriority = 0.5f;
inline constexpr int64_t kMinRegionSidePx = 16;
inline constexpr int64_t kHintTtlNs = 500LL * 1000LL * 1000LL; // 500 ms
inline constexpr int64_t kMaxCoordPx = 16384; // borne de santé 16K, avant le contrôle géométrie encodeur

struct Region {
    uint32_t top = 0;
    uint32_t bottom = 0;
    uint32_t left = 0;
    uint32_t right = 0;
    float priority = 0.0f;
    std::string cls; // "text" | "background" | "" (inconnu) ; informatif seulement
};

// Entrée brute (avant validation) : entiers signés 64 bits pour détecter
// les négatifs et les débordements avant toute conversion uint32.
struct RawRegion {
    int64_t top = 0;
    int64_t bottom = 0;
    int64_t left = 0;
    int64_t right = 0;
    double priority = 0.0;
    std::string cls;
};

enum class Rejection {
    None,
    EmptyRegions,
    TooManyRegions,
    BadFrameId,    // frame_id < dernier accepté (non monotone)
    BadCoords,     // hors bornes, inversé, < 16 px, ou > 16K
    BadPriority,   // |priorité| > 0,5 absolu
    BadClass,      // classe hors {text, background, ""}
    BadComplexity, // complexity hors [0,1]
};

inline const char *rejectionReason(Rejection r)
{
    switch (r) {
    case Rejection::None: return "ok";
    case Rejection::EmptyRegions: return "regions empty (1..16 required)";
    case Rejection::TooManyRegions: return "regions exceeds 16";
    case Rejection::BadFrameId: return "frame_id regressed (not monotone)";
    case Rejection::BadCoords: return "region coords invalid (<16px, inverted, negative, or >16K)";
    case Rejection::BadPriority: return "priority |p| > 0.5 absolute";
    case Rejection::BadClass: return "region class not in {text, background}";
    case Rejection::BadComplexity: return "complexity outside [0,1]";
    }
    return "unknown";
}

struct ValidatedHint {
    uint64_t frameId = 0;
    std::vector<Region> regions; // triées pour application (fond d'abord)
    bool cut = false;
    double complexity = 0.0;
    bool hasComplexity = false;
};

struct ValidationResult {
    bool ok = false;
    Rejection reason = Rejection::None;
    ValidatedHint hint;
    std::size_t clamped = 0; // priorités ramenées de (0.3, 0.5] à ±0.3
};

inline bool validClass(const std::string &cls)
{
    return cls.empty() || cls == "text" || cls == "background";
}

// Trie les régions par aire décroissante : le fond (grande aire) est
// appliqué d'abord, le texte (petite aire) ensuite — en cas de
// chevauchement, la dernière ROI ajoutée gagne dans la carte QP x264
// (roi_cb écrase quant_offsets), donc le texte recouvre le fond.
inline void sortRegionsForApply(std::vector<Region> &regions)
{
    std::stable_sort(regions.begin(), regions.end(), [](const Region &a, const Region &b) {
        const uint64_t areaA = static_cast<uint64_t>(a.bottom - a.top) * (a.right - a.left);
        const uint64_t areaB = static_cast<uint64_t>(b.bottom - b.top) * (b.right - b.left);
        return areaA > areaB;
    });
}

inline ValidationResult validate(uint64_t frameId, const std::vector<RawRegion> &raw,
                                 bool cut, double complexity, bool hasComplexity,
                                 uint64_t lastAcceptedFrameId)
{
    ValidationResult out;
    if (raw.empty()) {
        out.reason = Rejection::EmptyRegions;
        return out;
    }
    if (raw.size() > kMaxRegions) {
        out.reason = Rejection::TooManyRegions;
        return out;
    }
    if (lastAcceptedFrameId != 0 && frameId < lastAcceptedFrameId) {
        out.reason = Rejection::BadFrameId;
        return out;
    }
    if (hasComplexity && (complexity < 0.0 || complexity > 1.0 || complexity != complexity)) {
        out.reason = Rejection::BadComplexity;
        return out;
    }
    ValidatedHint hint;
    hint.frameId = frameId;
    hint.cut = cut;
    hint.complexity = complexity;
    hint.hasComplexity = hasComplexity;
    for (const RawRegion &r : raw) {
        if (!validClass(r.cls)) {
            out.reason = Rejection::BadClass;
            return out;
        }
        if (r.top < 0 || r.left < 0 || r.bottom <= r.top || r.right <= r.left ||
            r.bottom - r.top < kMinRegionSidePx || r.right - r.left < kMinRegionSidePx ||
            r.bottom > kMaxCoordPx || r.right > kMaxCoordPx) {
            out.reason = Rejection::BadCoords;
            return out;
        }
        double p = r.priority;
        if (p != p) { // NaN
            out.reason = Rejection::BadPriority;
            return out;
        }
        if (p > kMaxAbsolutePriority || p < -kMaxAbsolutePriority) {
            out.reason = Rejection::BadPriority;
            return out;
        }
        if (p > kMaxContractPriority) {
            p = kMaxContractPriority;
            ++out.clamped;
        } else if (p < -kMaxContractPriority) {
            p = -kMaxContractPriority;
            ++out.clamped;
        }
        Region region;
        region.top = static_cast<uint32_t>(r.top);
        region.bottom = static_cast<uint32_t>(r.bottom);
        region.left = static_cast<uint32_t>(r.left);
        region.right = static_cast<uint32_t>(r.right);
        region.priority = static_cast<float>(p);
        region.cls = r.cls;
        hint.regions.push_back(region);
    }
    sortRegionsForApply(hint.regions);
    out.ok = true;
    out.reason = Rejection::None;
    out.hint = hint;
    return out;
}

// Fraîcheur TTL : age = now - received, frais si 0 <= age <= 500 ms.
// Un age négatif (horloge) n'est jamais frais : fail-open.
inline bool isFresh(int64_t receivedMonoNs, int64_t nowMonoNs)
{
    const int64_t age = nowMonoNs - receivedMonoNs;
    return age >= 0 && age <= kHintTtlNs;
}

// Carte par défaut (qoffset texte -0,1 / fond +0,1, soit priorités libobs
// texte +0,1 / fond -0,1). Bande texte du banc phase 1 : x 60..1220,
// y 470..650 en 1280x720 (crop 1160:180:60:470), mise à l'échelle de la
// résolution réelle par fractions entières. Vide sous 640x360 : la bande
// n'a plus de sens, l'appelant ne fait alors que clear_roi.
inline std::vector<Region> defaultMap(uint32_t width, uint32_t height)
{
    if (width < 640 || height < 360)
        return {};
    Region bg;
    bg.top = 0;
    bg.bottom = height;
    bg.left = 0;
    bg.right = width;
    bg.priority = -0.1f;
    bg.cls = "background";
    Region text;
    text.top = height * 470 / 720;
    text.bottom = height * 650 / 720;
    text.left = width * 60 / 1280;
    text.right = width * 1220 / 1280;
    text.priority = 0.1f;
    text.cls = "text";
    return {bg, text}; // fond d'abord, texte ensuite (ordre d'application)
}

} // namespace pulsar_scene_hints
