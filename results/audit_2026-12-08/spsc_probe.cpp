#include <array>
#include <atomic>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <type_traits>
#include <cstdio>
#include "specialbot/types.hpp"
#define private public
#include "specialbot/spsc_ring.hpp"
#undef private
int main() {
    using Q = specialbot::SpscRing<specialbot::DepthEvent<8>, 8>;
    Q q;
    const auto base = reinterpret_cast<std::uintptr_t>(&q);
    const auto p = reinterpret_cast<std::uintptr_t>(&q.producer_);
    const auto c = reinterpret_cast<std::uintptr_t>(&q.consumer_);
    const auto s = reinterpret_cast<std::uintptr_t>(&q.slots_);
    std::printf("align=%zu size=%zu cursor_offsets=%zu,%zu slots_offset=%zu stride=%zu\n", alignof(Q), sizeof(Q), p-base, c-base, s-base, sizeof(q.slots_[0]));
    for (std::size_t i=0; i<4; ++i) {
        const auto start = reinterpret_cast<std::uintptr_t>(&q.slots_[i]);
        std::printf("slot%zu first_line=%zu last_line=%zu\n",i,(start-base)/128,(start-base+sizeof(q.slots_[i])-1)/128);
    }
    using R = specialbot::SpscRing<std::uint64_t,4>;
    R r;
    r.producer_.sequence.store(UINT64_MAX - 1);
    r.consumer_.sequence.store(UINT64_MAX - 1);
    for (std::uint64_t i=1;i<=4;++i) { if(!r.try_push(i)) return 1; }
    if(r.try_push(5)) return 2;
    for (std::uint64_t i=1;i<=4;++i) { std::uint64_t out=0; if(!r.try_pop(out) || out != i) return 3; }
    std::uint64_t out=0;
    if(r.try_pop(out)) return 4;
    std::printf("near_uint64_max_rollover_pass producer=%llu consumer=%llu\n", static_cast<unsigned long long>(r.producer_.sequence.load()),static_cast<unsigned long long>(r.consumer_.sequence.load()));
}
