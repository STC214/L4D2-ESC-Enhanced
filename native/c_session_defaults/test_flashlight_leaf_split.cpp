#include "flashlight_leaf_split.h"
#include <cassert>
#include <cstdio>
#include <limits>

int main() {
    using namespace FlashlightLeaves;
    auto fixture = [](const Point& min, const Point& max, Leaf* output) {
        int count = 0;
        for (unsigned x = 0; x <= 1124 && count < kLeafLimit; ++x) {
            if (static_cast<float>(x) >= min[0] && static_cast<float>(x) <= max[0])
                output[count++] = static_cast<Leaf>(x);
        }
        return count;
    };
    std::vector<Leaf> leaves;
    auto emit = [&](Leaf leaf) { leaves.push_back(leaf); return true; };
    auto small = Enumerate({10, 0, 0}, {13, 0, 0}, fixture, emit);
    assert(small.path == Path::Native && small.queries == 1);
    assert((leaves == std::vector<Leaf>{10, 11, 12, 13}));
    leaves.clear();
    auto duplicate = [](const Point&, const Point&, Leaf* out) {
        out[0] = 42; out[1] = 42; out[2] = 17; return 3;
    };
    auto early = Enumerate({0, 0, 0}, {0, 0, 0}, duplicate, [&](Leaf leaf) {
        return emit(leaf) && leaves.size() < 2;
    });
    assert(early.path == Path::Native && (leaves == std::vector<Leaf>{42, 42}));
    leaves.clear();
    auto big = Enumerate({0, 0, 0}, {1124, 0, 0}, fixture, emit);
    assert(big.path == Path::Split && big.queries == 3 && leaves.size() == 1125);
    for (std::size_t i = 0; i < leaves.size(); ++i) assert(leaves[i] == i);
    assert(leaves[562] == 562 && leaves[1059] == 1059);
    leaves.clear();
    auto splitEarly = Enumerate({0, 0, 0}, {1124, 0, 0}, fixture, [&](Leaf leaf) {
        return emit(leaf) && leaves.size() < 2;
    });
    assert(splitEarly.path == Path::Split && (leaves == std::vector<Leaf>{0, 1}));
    leaves.clear();
    auto cap = Enumerate({0, 0, 0}, {1023, 0, 0}, fixture, emit);
    assert(cap.path == Path::Split && leaves.size() == 1024);
    leaves.clear();
    auto saturated = [](const Point&, const Point&, Leaf*) { return kLeafLimit; };
    assert(Enumerate({0, 0, 0}, {0, 0, 0}, saturated, emit).path == Path::Fallback);
    auto partiallyInvalid = [&](const Point& low, const Point& high, Leaf* out) {
        return low[0] > 0 ? -1 : (high[0] < 1 ? duplicate(low, high, out) : kLeafLimit);
    };
    auto partial = Enumerate({0, 0, 0}, {1, 0, 0}, partiallyInvalid, emit);
    assert(partial.path == Path::Fallback && partial.queries == 3 && leaves.empty());
    auto failure = Enumerate({0, 0, 0}, {1, 1, 1}, saturated, emit);
    assert(failure.path == Path::Fallback && leaves.empty() && failure.queries <= kMaxQueries);
    auto wideBusy = [](const Point& low, const Point& high, Leaf* out) {
        if (high[0] - low[0] > 10) return kLeafLimit;
        out[0] = 17;
        return 1;
    };
    auto limited = Enumerate({0, 0, 0}, {1024, 0, 0}, wideBusy, emit);
    assert(limited.path == Path::Fallback && limited.queries == kMaxQueries && leaves.empty());
    auto oom = [](const Point&, const Point& high, Leaf*) -> int {
        if (high[0] < 1) throw std::bad_alloc{};
        return kLeafLimit;
    };
    assert(Enumerate({0, 0, 0}, {1, 0, 0}, oom, emit).path == Path::Fallback && leaves.empty());
    assert(Enumerate({0, 0, 0}, {std::numeric_limits<float>::infinity(), 1, 1}, fixture, emit).queries == 0);
    std::puts("PASS leaf splitter: native order, early stop, 1125 unique leaves incl. #1060, exact cap, bounded/atomic fallback");
}
