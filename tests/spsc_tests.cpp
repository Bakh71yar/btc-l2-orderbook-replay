#include <catch_amalgamated.hpp>
#include "specialbot/spsc_ring.hpp"

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <thread>
#include <type_traits>

namespace {
struct Payload final {
    std::uint64_t sequence{};
    std::uint64_t inverse{};
    std::array<std::uint64_t, 14> lanes{};
};
static_assert(std::is_trivially_copyable_v<Payload>);
static_assert(specialbot::SpscRing<Payload, 8>::capacity() == 8);
static_assert(alignof(specialbot::SpscRing<Payload, 8>) >= 64);
static_assert(!std::is_copy_constructible_v<specialbot::SpscRing<Payload, 8>>);
static_assert(!std::is_move_constructible_v<specialbot::SpscRing<Payload, 8>>);
} // namespace

TEST_CASE("SPSC uses every slot and leaves failed operations unchanged", "[spsc]") {
    specialbot::SpscRing<std::uint64_t, 4> queue;
    std::uint64_t output = 99;
    REQUIRE_FALSE(queue.try_pop(output));
    REQUIRE(output == 99);
    for (std::uint64_t i = 0; i < 4; ++i) {
        REQUIRE(queue.try_push(i));
    }
    REQUIRE_FALSE(queue.try_push(77));
    for (std::uint64_t i = 0; i < 4; ++i) {
        REQUIRE(queue.try_pop(output));
        REQUIRE(output == i);
    }
    REQUIRE_FALSE(queue.try_pop(output));
    REQUIRE(output == 3);
}

TEST_CASE("SPSC supports capacity one and repeated slot wraparound", "[spsc]") {
    specialbot::SpscRing<std::uint64_t, 1> single;
    std::uint64_t output{};
    for (std::uint64_t i = 0; i < 1000; ++i) {
        REQUIRE(single.try_push(i));
        REQUIRE_FALSE(single.try_push(i + 1));
        REQUIRE(single.try_pop(output));
        REQUIRE(output == i);
        REQUIRE_FALSE(single.try_pop(output));
    }

    specialbot::SpscRing<std::uint64_t, 8> queue;
    for (std::uint64_t base = 0; base < 10000; base += 5) {
        for (std::uint64_t i = 0; i < 5; ++i) {
            REQUIRE(queue.try_push(base + i));
        }
        for (std::uint64_t i = 0; i < 5; ++i) {
            REQUIRE(queue.try_pop(output));
            REQUIRE(output == base + i);
        }
    }
}

TEST_CASE("SPSC publishes coherent payloads in FIFO order across two threads", "[spsc][concurrency]") {
    specialbot::SpscRing<Payload, 1024> queue;
    constexpr std::uint64_t count = 1000000;
    std::atomic<bool> start{false};
    std::atomic<bool> stop{false};
    std::thread producer([&] {
        while (!start.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        for (std::uint64_t i = 0; i < count; ++i) {
            Payload payload{};
            payload.sequence = i;
            payload.inverse = ~i;
            for (std::size_t lane = 0; lane < payload.lanes.size(); ++lane) {
                payload.lanes[lane] = i * (lane + 1);
            }
            while (!queue.try_push(payload)) {
                if (stop.load(std::memory_order_relaxed)) {
                    return;
                }
                std::this_thread::yield();
            }
        }
    });
    start.store(true, std::memory_order_release);
    bool ordered = true;
    Payload output{};
    for (std::uint64_t i = 0; i < count; ++i) {
        while (!queue.try_pop(output)) {
            std::this_thread::yield();
        }
        bool intact = output.sequence == i && output.inverse == ~i;
        for (std::size_t lane = 0; lane < output.lanes.size(); ++lane) {
            intact = intact && output.lanes[lane] == i * (lane + 1);
        }
        if (!intact) {
            ordered = false;
            stop.store(true, std::memory_order_relaxed);
            break;
        }
    }
    producer.join();
    REQUIRE(ordered);
    REQUIRE_FALSE(queue.try_pop(output));
}
