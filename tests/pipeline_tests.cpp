#include <catch_amalgamated.hpp>
#include "specialbot/l2_book.hpp"
#include "specialbot/spsc_ring.hpp"
#include "specialbot/recovering_book.hpp"

#include <array>
#include <atomic>
#include <chrono>
#include <thread>

TEST_CASE("Normalized depth events cross SPSC and update one owner book", "[pipeline][concurrency]") {
    using Event = specialbot::DepthEvent<4>;
    specialbot::SpscRing<Event, 64> queue;
    specialbot::L2Book<16> book;
    const std::array<specialbot::Level, 1> bids{{{100, 1}}};
    const std::array<specialbot::Level, 1> asks{{{102, 1}}};
    REQUIRE(book.load_snapshot(0, bids, asks) == specialbot::BookStatus::applied);
    constexpr std::uint64_t count = 100000;
    std::thread producer([&] {
        for (std::uint64_t i = 1; i <= count; ++i) {
            Event event{};
            event.first_sequence = i;
            event.last_sequence = i;
            event.count = 1;
            event.updates[0] = {specialbot::Side::bid, 100, static_cast<std::int64_t>(i)};
            while (!queue.try_push(event)) { std::this_thread::yield(); }
        }
    });
    bool valid = true;
    for (std::uint64_t i = 1; i <= count; ++i) {
        Event event{};
        while (!queue.try_pop(event)) { std::this_thread::yield(); }
        valid = book.apply(event) == specialbot::BookStatus::applied && valid;
        valid = book.last_sequence() == i && valid;
        const auto best = book.best_bid();
        valid = best.has_value() && best->quantity == static_cast<std::int64_t>(i) && valid;
    }
    producer.join();
    REQUIRE(valid);
    REQUIRE(book.last_sequence() == count);
}

TEST_CASE("Guarded feed pipeline keeps owner state coherent under concurrent delivery", "[pipeline][concurrency][recovery]") {
    using Owner = specialbot::RecoveringBook<16, 4, 64, 64>;
    Owner::Channel channel;
    Owner owner(channel);
    (void)channel.begin_session();
    owner.poll(1000);
    const auto request = owner.snapshot_request();
    REQUIRE(request);
    const std::array bids{specialbot::Level{100, 1}};
    const std::array asks{specialbot::Level{102, 1}};
    REQUIRE(owner.accept_snapshot(*request, 0, bids, asks,
                                 specialbot::CoverageKind::top_prefix,
                                 specialbot::CoverageKind::top_prefix, 1000, 1000));
    constexpr std::uint64_t count = 100000;
    std::atomic<std::uint64_t> acknowledged{0};
    std::atomic<bool> failed{false};
    std::atomic<bool> done{false};
    std::atomic<bool> stop{false};
    std::thread producer([&] {
        for (std::uint64_t i = 1; i <= count; ++i) {
            // Bounded source credits keep normal traffic below ring capacity.
            // Live-source overflow is covered separately and must never retry
            // without publishing an out-of-band loss generation.
            while (i > acknowledged.load(std::memory_order_acquire) + 16) {
                if (stop.load(std::memory_order_relaxed)) { return; }
                std::this_thread::yield();
            }
            specialbot::DepthEvent<4> event{};
            event.first_sequence = event.last_sequence = i;
            event.receive_time_ns = 1000; // Deterministic local monotonic clock.
            event.count = 1;
            event.updates[0] = {specialbot::Side::bid, 100, static_cast<std::int64_t>(i)};
            if (!channel.try_publish(event)) { failed.store(true); break; }
        }
        done.store(true, std::memory_order_release);
    });
    bool coherent = true;
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(30);
    while (owner.committed_sequence() < count && !failed.load()) {
        const auto quote = owner.quotes(1000);
        if (quote) {
            coherent = coherent && quote->bid.quantity == static_cast<std::int64_t>(quote->sequence);
        }
        acknowledged.store(owner.committed_sequence(), std::memory_order_release);
        if (owner.state() == specialbot::RecoveryState::failed ||
            std::chrono::steady_clock::now() >= deadline ||
            (done.load(std::memory_order_acquire) && !quote)) {
            break;
        }
    }
    stop.store(true, std::memory_order_relaxed);
    producer.join();
    REQUIRE_FALSE(failed.load());
    REQUIRE(coherent);
    REQUIRE(owner.committed_sequence() == count);
    const auto final = owner.quotes(1000);
    REQUIRE(final);
    CHECK(final->sequence == count);
}
