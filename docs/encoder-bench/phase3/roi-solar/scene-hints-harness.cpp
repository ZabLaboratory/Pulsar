// Harnais local de la logique pure des hints de scène (phase 2).
// Compile le VRAI header plugins/pulsar-frontend-stub/include/
// pulsar-scene-hints.h (aucun mock libobs : le header ne dépend
// d'aucun type libobs) et teste validation / clamp / tri / TTL /
// carte par défaut. Aucun GPU, aucun Windows.
//
//   g++ -std=c++17 -Wall -Wextra -Werror -I<dir include>
//       scene-hints-harness.cpp -o scene-hints-harness
//   ./scene-hints-harness
#include <cassert>
#include <cstdio>
#include <iostream>

#include "pulsar-scene-hints.h"

using namespace pulsar_scene_hints;

static int failures = 0;

#define CHECK(cond)                                                                            \
    do {                                                                                       \
        if (!(cond)) {                                                                         \
            std::printf("FAIL line %d: %s\n", __LINE__, #cond);                                \
            ++failures;                                                                        \
        }                                                                                      \
    } while (0)

static RawRegion region(int64_t top, int64_t bottom, int64_t left, int64_t right, double prio,
                        const std::string &cls)
{
    RawRegion r;
    r.top = top;
    r.bottom = bottom;
    r.left = left;
    r.right = right;
    r.priority = prio;
    r.cls = cls;
    return r;
}

int main()
{
    // Hint nominal : fond + texte, ordre d'entrée texte d'abord.
    {
        auto res = validate(1000, {region(470, 650, 60, 1220, 0.1, "text"),
                                   region(0, 720, 0, 1280, -0.1, "background")},
                            false, 0.0, false, 0);
        CHECK(res.ok);
        CHECK(res.reason == Rejection::None);
        CHECK(res.clamped == 0);
        CHECK(res.hint.regions.size() == 2);
        // Tri : fond (grande aire) d'abord, texte ensuite.
        CHECK(res.hint.regions[0].cls == "background");
        CHECK(res.hint.regions[1].cls == "text");
        CHECK(res.hint.regions[1].priority == 0.1f);
        CHECK(res.hint.regions[0].priority == -0.1f);
    }
    // Clamp (0.3, 0.5] -> +-0.3, accepté.
    {
        auto res = validate(1001, {region(0, 720, 0, 1280, 0.4, "background")}, false, 0.0, false, 1000);
        CHECK(res.ok);
        CHECK(res.clamped == 1);
        CHECK(res.hint.regions[0].priority == 0.3f);
        auto res2 = validate(1002, {region(0, 720, 0, 1280, -0.45, "background")}, false, 0.0, false, 1001);
        CHECK(res2.ok);
        CHECK(res2.hint.regions[0].priority == -0.3f);
    }
    // Au-delà de 0,5 absolu : rejet entier.
    {
        auto res = validate(1003, {region(0, 720, 0, 1280, 0.6, "background")}, false, 0.0, false, 0);
        CHECK(!res.ok);
        CHECK(res.reason == Rejection::BadPriority);
    }
    // Nombre de régions.
    {
        auto res = validate(1, {}, false, 0.0, false, 0);
        CHECK(!res.ok && res.reason == Rejection::EmptyRegions);
        std::vector<RawRegion> many(17, region(0, 720, 0, 1280, 0.0, ""));
        auto res2 = validate(1, many, false, 0.0, false, 0);
        CHECK(!res2.ok && res2.reason == Rejection::TooManyRegions);
        std::vector<RawRegion> maxn(16, region(0, 720, 0, 1280, 0.0, ""));
        auto res3 = validate(1, maxn, false, 0.0, false, 0);
        CHECK(res3.ok);
    }
    // Coordonnées.
    {
        auto thin = validate(1, {region(0, 10, 0, 1280, 0.0, "")}, false, 0.0, false, 0);
        CHECK(!thin.ok && thin.reason == Rejection::BadCoords); // hauteur 10 < 16 px
        auto inv = validate(1, {region(650, 470, 60, 1220, 0.0, "")}, false, 0.0, false, 0);
        CHECK(!inv.ok && inv.reason == Rejection::BadCoords); // top > bottom
        auto neg = validate(1, {region(-5, 650, 60, 1220, 0.0, "")}, false, 0.0, false, 0);
        CHECK(!neg.ok && neg.reason == Rejection::BadCoords); // négatif
        auto exact = validate(1, {region(0, 16, 0, 16, 0.0, "")}, false, 0.0, false, 0);
        CHECK(exact.ok); // exactement 16x16 : plancher accepté
    }
    // Classe / complexité.
    {
        auto badCls = validate(1, {region(0, 720, 0, 1280, 0.0, "face")}, false, 0.0, false, 0);
        CHECK(!badCls.ok && badCls.reason == Rejection::BadClass);
        auto badCplx = validate(1, {region(0, 720, 0, 1280, 0.0, "")}, false, 1.5, true, 0);
        CHECK(!badCplx.ok && badCplx.reason == Rejection::BadComplexity);
        auto okCplx = validate(1, {region(0, 720, 0, 1280, 0.0, "")}, true, 0.12, true, 0);
        CHECK(okCplx.ok && okCplx.hint.cut && okCplx.hint.hasComplexity);
    }
    // frame_id monotone.
    {
        auto stale = validate(50, {region(0, 720, 0, 1280, 0.0, "")}, false, 0.0, false, 100);
        CHECK(!stale.ok && stale.reason == Rejection::BadFrameId);
        auto equal = validate(100, {region(0, 720, 0, 1280, 0.0, "")}, false, 0.0, false, 100);
        CHECK(equal.ok); // égal accepté (même frame)
        auto first = validate(7, {region(0, 720, 0, 1280, 0.0, "")}, false, 0.0, false, 0);
        CHECK(first.ok); // premier hint après redémarrage : lastAccepted == 0
    }
    // TTL 500 ms.
    {
        CHECK(isFresh(1000, 1000));
        CHECK(isFresh(1000, 1000 + 500LL * 1000 * 1000));
        CHECK(!isFresh(1000, 1000 + 500LL * 1000 * 1000 + 1));
        CHECK(!isFresh(2000, 1000)); // age négatif : jamais frais
    }
    // Carte par défaut.
    {
        auto d = defaultMap(1280, 720);
        CHECK(d.size() == 2);
        CHECK(d[0].cls == "background" && d[0].top == 0 && d[0].bottom == 720 && d[0].left == 0 &&
              d[0].right == 1280 && d[0].priority == -0.1f);
        CHECK(d[1].cls == "text" && d[1].top == 470 && d[1].bottom == 650 && d[1].left == 60 &&
              d[1].right == 1220 && d[1].priority == 0.1f);
        auto d360 = defaultMap(640, 360);
        CHECK(d360.size() == 2);
        CHECK(d360[1].top == 235 && d360[1].bottom == 325 && d360[1].left == 30 && d360[1].right == 610);
        CHECK(defaultMap(320, 240).empty()); // trop petit : pas de bande par défaut
    }
    // Libellés de rejet (tous distincts, non vides).
    {
        CHECK(std::string(rejectionReason(Rejection::BadPriority)).find("0.5") != std::string::npos);
        CHECK(std::string(rejectionReason(Rejection::None)) == "ok");
    }

    if (failures == 0) {
        std::printf("scene-hints-harness: ALL CHECKS PASSED\n");
        return 0;
    }
    std::printf("scene-hints-harness: %d CHECK(S) FAILED\n", failures);
    return 1;
}
