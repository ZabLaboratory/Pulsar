#include "video.hpp"

#if defined(PULSAR_AVX2_KERNEL)
#include <immintrin.h>
#elif defined(_M_X64) || defined(__SSE2__)
#include <emmintrin.h>
#endif

namespace pulsar::mixer::detail {
namespace {
using Byte = std::uint8_t;
using std::size_t;

#if defined(PULSAR_AVX2_KERNEL) || defined(_M_X64) || defined(__SSE2__)
// Both instruction sets use identical operations within each 128-bit lane.
// The AVX2 object is compiled separately so the dispatcher stays baseline.
#if defined(PULSAR_AVX2_KERNEL)
using Vec = __m256i;
#define VEC(op) _mm256_##op
#define load_vector _mm256_loadu_si256
#define store_vector _mm256_storeu_si256
#define zero_vector _mm256_setzero_si256
#define or_vector _mm256_or_si256
#else
using Vec = __m128i;
#define VEC(op) _mm_##op
#define load_vector _mm_loadu_si128
#define store_vector _mm_storeu_si128
#define zero_vector _mm_setzero_si128
#define or_vector _mm_or_si128
#endif
inline Vec load(const Byte* src, size_t offset)
{
    return src ? load_vector(reinterpret_cast<const Vec*>(src + offset))
               : zero_vector();
}

// Four channel pairs per half. For n <= 255500, floor(n/1000) equals
// floor(floor(n/8)*33555/2^22). The reciprocal's maximum excess is
// 31937 * 0.568 / 2^22 < 1/125, the smallest step of the reduced divisor.
inline Vec dissolve_half(Vec pairs, Vec weights)
{
    const auto zero = zero_vector();
    const auto bias = VEC(set1_epi32)(500);
    const auto lo = VEC(madd_epi16)(VEC(unpacklo_epi8)(pairs, zero), weights);
    const auto hi = VEC(madd_epi16)(VEC(unpackhi_epi8)(pairs, zero), weights);
    const auto reduced = VEC(packs_epi32)(VEC(srli_epi32)(VEC(add_epi32)(lo, bias), 3),
                                         VEC(srli_epi32)(VEC(add_epi32)(hi, bias), 3));
    return VEC(srli_epi16)(VEC(mulhi_epu16)(reduced, VEC(set1_epi16)(static_cast<short>(33555u))), 6);
}

inline Vec key_half(Vec base, Vec key)
{
    const auto a = VEC(shufflehi_epi16)(VEC(shufflelo_epi16)(key, 0xff), 0xff);
    // Modular 16-bit intermediate, exact final numerator in [0,65025].
    const auto delta = VEC(mullo_epi16)(VEC(sub_epi16)(key, base), a);
    const auto scaled = VEC(sub_epi16)(VEC(slli_epi16)(base, 8), base);
    const auto t = VEC(add_epi16)(VEC(add_epi16)(scaled, delta), VEC(set1_epi16)(128));
    return VEC(srli_epi16)(VEC(add_epi16)(t, VEC(srli_epi16)(t, 8)), 8);
}

inline Vec overlay(Vec base, Vec key)
{
    const auto zero = zero_vector();
    return VEC(packus_epi16)(key_half(VEC(unpacklo_epi8)(base, zero), VEC(unpacklo_epi8)(key, zero)),
                            key_half(VEC(unpackhi_epi8)(base, zero), VEC(unpackhi_epi8)(key, zero)));
}

template<bool Fade, int Layers>
void compose(Byte* dst, size_t bytes, const Byte* a, const Byte* b, int mix,
             const Byte* lower, const Byte* upper)
{
    const auto weights = VEC(set1_epi32)((mix << 16) | (1000 - mix));
    for (size_t i = 0; i < bytes; i += sizeof(Vec)) {
        auto pixel = load(a, i);
        if constexpr (Fade) {
            const auto next = load(b, i);
            pixel = VEC(packus_epi16)(dissolve_half(VEC(unpacklo_epi8)(pixel, next), weights),
                                     dissolve_half(VEC(unpackhi_epi8)(pixel, next), weights));
        }
        if constexpr (Layers >= 1)
            pixel = overlay(pixel, load(lower, i));
        if constexpr (Layers == 2)
            pixel = overlay(pixel, load(upper, i));
        store_vector(reinterpret_cast<Vec*>(dst + i),
                     or_vector(pixel, VEC(set1_epi32)(-16777216)));
    }
}

template<bool Fade>
void video(Byte* dst, size_t bytes, const Byte* a, const Byte* b, int mix,
           const Byte* lower, const Byte* upper)
{
    if (lower && upper)
        compose<Fade, 2>(dst, bytes, a, b, mix, lower, upper);
    else if (lower || upper)
        compose<Fade, 1>(dst, bytes, a, b, mix, lower ? lower : upper, nullptr);
    else
        compose<Fade, 0>(dst, bytes, a, b, mix, nullptr, nullptr);
}
#else
template<bool Fade>
void video(Byte* dst, size_t bytes, const Byte* a, const Byte* b, int mix,
           const Byte* lower, const Byte* upper)
{
    for (size_t i = 0; i < bytes; i += 4) {
        for (size_t j = i; j < i + 3; ++j) {
            int v = a ? a[j] : 0;
            if constexpr (Fade)
                v = (v * (1000 - mix) + (b ? b[j] : 0) * mix + 500) / 1000;
            for (const Byte* key : {lower, upper}) {
                if (key) {
                    const int alpha = key[i + 3];
                    v = (v * (255 - alpha) + key[j] * alpha + 127) / 255;
                }
            }
            dst[j] = static_cast<Byte>(v);
        }
        dst[i + 3] = 255;
    }
}
#endif

} // namespace

#if defined(PULSAR_AVX2_KERNEL)
void avx2
#else
void baseline
#endif
    (Byte* dst, size_t bytes, const Byte* a, const Byte* b, int mix,
     const Byte* lower, const Byte* upper)
{
    if (mix == 0 || mix == 1000 || a == b)
        video<false>(dst, bytes, mix == 1000 ? b : a, nullptr, 0, lower, upper);
    else
        video<true>(dst, bytes, a, b, mix, lower, upper);
}
} // namespace pulsar::mixer::detail
