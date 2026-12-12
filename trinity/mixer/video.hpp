#pragma once

#include <cstddef>
#include <cstdint>

namespace pulsar::mixer::detail {
using Video = void(std::uint8_t* dst, std::size_t bytes, const std::uint8_t* program,
                   const std::uint8_t* preview, int mix, const std::uint8_t* lower,
                   const std::uint8_t* upper);
Video baseline;
Video avx2;
} // namespace pulsar::mixer::detail
