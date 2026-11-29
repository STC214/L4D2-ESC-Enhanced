#pragma once

#include <array>
#include <bitset>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <new>
#include <vector>

namespace FlashlightLeaves {
inline constexpr int kLeafLimit = 1024;
inline constexpr unsigned kMaxQueries = 63;
inline constexpr std::size_t kMaxUnion = 16384;
using Point = std::array<float, 3>;
using Leaf = std::uint16_t;

enum class Path { Fallback, Native, Split };
struct Result {
    Path path = Path::Fallback;
    unsigned queries = 0;
    std::size_t leaves = 0;
};

inline bool ValidBox(const Point& min, const Point& max) {
    for (unsigned i = 0; i < 3; ++i)
        if (!std::isfinite(min[i]) || !std::isfinite(max[i]) || min[i] > max[i]) return false;
    return true;
}

template <typename Query, typename Emit>
Result Enumerate(const Point& low, const Point& high, Query query, Emit emit) {
    if (!ValidBox(low, high)) return {};
    std::array<Leaf, kLeafLimit> scratch{};
    Result result;
    ++result.queries;
    const int first = query(low, high, scratch.data());
    if (first < 0 || first > kLeafLimit) return result;
    if (first < kLeafLimit) {
        // Match the engine on the ordinary path: no heap allocation, no
        // deduplication or reordering, and the caller may stop enumeration.
        result.path = Path::Native;
        result.leaves = static_cast<std::size_t>(first);
        for (int i = 0; i < first; ++i)
            if (!emit(scratch[static_cast<std::size_t>(i)])) break;
        return result;
    }

    std::bitset<65536> present;
    std::vector<Leaf> leaves;
    auto visit = [&](auto&& self, const Point& min, const Point& max, unsigned depth) -> bool {
        if (depth > 8 || result.queries >= kMaxQueries || !ValidBox(min, max)) return false;
        // The caller already collected the capped top-level result.
        const int count = depth == 0 ? first : (++result.queries, query(min, max, scratch.data()));
        if (count < 0 || count > kLeafLimit) return false;
        if (count < kLeafLimit) {
            for (int i = 0; i < count; ++i) {
                const auto leaf = scratch[static_cast<std::size_t>(i)];
                if (present.test(leaf)) continue;
                if (leaves.size() == kMaxUnion) return false;
                present.set(leaf);
                leaves.push_back(leaf);
            }
            return true;
        }
        unsigned axis = 0;
        for (unsigned i = 1; i < 3; ++i)
            if (max[i] - min[i] > max[axis] - min[axis]) axis = i;
        const float mid = min[axis] * 0.5f + max[axis] * 0.5f;
        if (!(min[axis] < mid && mid < max[axis])) return false;
        Point lower = max, upper = min;
        lower[axis] = std::nextafter(mid, max[axis]);
        upper[axis] = std::nextafter(mid, min[axis]);
        if (!(lower[axis] < max[axis] && upper[axis] > min[axis])) return false;
        return self(self, min, lower, depth + 1) && self(self, upper, max, depth + 1);
    };
    // Do not publish partial results: on fallback the caller runs the exact
    // original query and must not see a second callback for any leaf.
    try {
        leaves.reserve(static_cast<std::size_t>(kLeafLimit) * 2);
        if (!visit(visit, low, high, 0)) return result;
    } catch (const std::bad_alloc&) {
        return result;
    }
    result.path = Path::Split;
    result.leaves = leaves.size();
    for (Leaf leaf : leaves)
        if (!emit(leaf)) break;
    return result;
}
}
