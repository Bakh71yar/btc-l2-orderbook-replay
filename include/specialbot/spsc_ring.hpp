#pragma once

#include <array>
#include <atomic>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <type_traits>

namespace specialbot {

// A bounded, allocation-free SPSC queue. Exactly one thread calls try_push and
// exactly one other thread calls try_pop. Construction and destruction require
// external synchronization; neither operation may overlap queue access.
//
// All Capacity slots are usable. The unsigned sequence counters intentionally
// wrap modulo 2^64. Their distance never exceeds Capacity, and Capacity is a
// power of two, so masking remains valid across counter rollover.
template <typename T, std::size_t Capacity>
class SpscRing final {
    static_assert(std::has_single_bit(Capacity),
                  "SPSC capacity must be a nonzero power of two");
    static_assert(Capacity <= std::numeric_limits<std::uint64_t>::max() / 2,
                  "SPSC capacity must fit within half the counter range");
    static_assert(std::is_trivially_copyable_v<T>,
                  "SPSC payload must be trivially copyable");
    static_assert(std::is_trivially_copy_assignable_v<T>,
                  "SPSC payload must have trivial copy assignment");
    static_assert(std::is_nothrow_default_constructible_v<T>,
                  "SPSC payload must be nothrow default constructible");
    static_assert(std::atomic<std::uint64_t>::is_always_lock_free,
                  "This target does not provide lock-free 64-bit atomics");

    // 128-byte separation also covers the larger cache lines on Apple silicon.
    // This is a conservative layout choice, not a portable cache-line query.
    struct alignas(128) Cursor final {
        std::atomic<std::uint64_t> sequence{0};
    };

public:
    SpscRing() noexcept = default;
    SpscRing(const SpscRing&) = delete;
    SpscRing& operator=(const SpscRing&) = delete;
    SpscRing(SpscRing&&) = delete;
    SpscRing& operator=(SpscRing&&) = delete;

    [[nodiscard]] static constexpr std::size_t capacity() noexcept {
        return Capacity;
    }

    // Producer only. A false result leaves both the queue and value unchanged.
    [[nodiscard]] bool try_push(const T& value) noexcept {
        const auto write = producer_.sequence.load(std::memory_order_relaxed);
        const auto read = consumer_.sequence.load(std::memory_order_acquire);
        if (write - read == Capacity) {
            return false;
        }
        slots_[static_cast<std::size_t>(write) & mask] = value;
        // Publish the completed payload before the consumer can observe it.
        producer_.sequence.store(write + 1, std::memory_order_release);
        return true;
    }

    // Consumer only. A false result leaves output unchanged.
    [[nodiscard]] bool try_pop(T& output) noexcept {
        const auto read = consumer_.sequence.load(std::memory_order_relaxed);
        const auto write = producer_.sequence.load(std::memory_order_acquire);
        if (read == write) {
            return false;
        }
        output = slots_[static_cast<std::size_t>(read) & mask];
        // Reclaim the slot only after its payload has been copied out.
        consumer_.sequence.store(read + 1, std::memory_order_release);
        return true;
    }

private:
    static constexpr std::size_t mask = Capacity - 1;
    Cursor producer_{};
    Cursor consumer_{};
    alignas(128) std::array<T, Capacity> slots_{};
};

} // namespace specialbot
