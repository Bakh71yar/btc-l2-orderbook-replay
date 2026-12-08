#include <catch_amalgamated.hpp>
#include "specialbot/l2_book.hpp"
#include "specialbot/spsc_ring.hpp"

#include <array>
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
