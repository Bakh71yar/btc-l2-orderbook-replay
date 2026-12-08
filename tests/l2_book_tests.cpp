#include <catch_amalgamated.hpp>

#include "specialbot/l2_book.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <initializer_list>
#include <limits>
#include <map>
#include <span>

namespace {

using namespace specialbot;

DepthEvent<8> event(Sequence first, Sequence last,
                    std::initializer_list<LevelUpdate> updates = {}) {
    DepthEvent<8> result{};
    result.first_sequence = first;
    result.last_sequence = last;
    result.count = updates.size();
    std::copy(updates.begin(), updates.end(), result.updates.begin());
    return result;
}

template <std::size_t Capacity>
void seed(L2Book<Capacity>& book, Sequence sequence = 10) {
    const std::array bids{Level{100, 5}, Level{99, 7}};
    const std::array asks{Level{101, 6}, Level{102, 8}};
    REQUIRE(book.load_snapshot(sequence, bids, asks) == BookStatus::applied);
}

template <std::size_t Capacity>
void require_invalid(const L2Book<Capacity>& book, Sequence prior_sequence) {
    CHECK_FALSE(book.synchronized());
    CHECK(book.last_sequence() == prior_sequence);
    CHECK(book.bids().empty());
    CHECK(book.asks().empty());
    CHECK_FALSE(book.best_bid().has_value());
    CHECK_FALSE(book.best_ask().has_value());
}

template <class Reference>
void compare_side(std::span<const Level> actual, const Reference& expected) {
    REQUIRE(actual.size() == expected.size());
    auto iterator = expected.begin();
    for (const auto& level : actual) {
        CHECK(level.price == iterator->first);
        CHECK(level.quantity == iterator->second);
        ++iterator;
    }
}

} // namespace

TEST_CASE("L2 starts invalid and cannot accept a delta before a snapshot", "[l2]") {
    L2Book<4> book;
    require_invalid(book, 0);
    CHECK(book.apply(event(1, 1, {{Side::bid, 100, 1}})) ==
          BookStatus::needs_snapshot);
    require_invalid(book, 0);
}

TEST_CASE("Snapshots sort both sides and keep integer quantities intact", "[l2]") {
    L2Book<4> book;
    const std::array bids{Level{98, 3}, Level{100, 5}, Level{99, 7}};
    const std::array asks{Level{103, 2}, Level{101, 6}, Level{102, 8}};
    REQUIRE(book.load_snapshot(10, bids, asks) == BookStatus::applied);
    CHECK(book.synchronized());
    CHECK(book.last_sequence() == 10);
    CHECK((book.best_bid() == Level{100, 5}));
    CHECK((book.best_ask() == Level{101, 6}));
    CHECK(book.bids()[2].price == 98);
    CHECK(book.asks()[2].price == 103);
    CHECK(book.capacity_per_side() == 4);
}

TEST_CASE("Empty and one-sided snapshots have explicit missing best prices", "[l2]") {
    L2Book<4> book;
    REQUIRE(book.load_snapshot(0, {}, {}) == BookStatus::applied);
    CHECK(book.synchronized());
    CHECK_FALSE(book.best_bid().has_value());
    CHECK_FALSE(book.best_ask().has_value());
    const std::array bids{Level{100, 2}};
    REQUIRE(book.load_snapshot(1, bids, {}) == BookStatus::applied);
    CHECK(book.best_bid().has_value());
    CHECK_FALSE(book.best_ask().has_value());
    REQUIRE(book.load_snapshot(2, {}, bids) == BookStatus::applied);
    CHECK_FALSE(book.best_bid().has_value());
    CHECK(book.best_ask().has_value());
}

TEST_CASE("Duplicate snapshot levels fail closed and recovery replaces all data", "[l2]") {
    L2Book<4> book;
    seed(book);
    const std::array duplicate{Level{100, 1}, Level{100, 2}};
    CHECK(book.load_snapshot(20, duplicate, {}) == BookStatus::invalid_update);
    require_invalid(book, 10);
    const std::array recovered{Level{80, 9}};
    REQUIRE(book.load_snapshot(30, recovered, {}) == BookStatus::applied);
    CHECK(book.last_sequence() == 30);
    REQUIRE(book.bids().size() == 1);
    CHECK((book.bids().front() == Level{80, 9}));
    CHECK(book.asks().empty());
}

TEST_CASE("Sequence ranges accept overlap and ignore stale events", "[l2]") {
    L2Book<4> book;
    seed(book);
    REQUIRE(book.apply(event(9, 12, {{Side::bid, 100, 11}})) == BookStatus::applied);
    CHECK(book.last_sequence() == 12);
    CHECK(book.best_bid()->quantity == 11);
    CHECK(book.apply(event(10, 12, {{Side::bid, 100, 99}})) == BookStatus::stale);
    CHECK(book.apply(event(1, 4, {{Side::ask, 101, 99}})) == BookStatus::stale);
    CHECK(book.best_bid()->quantity == 11);
    CHECK(book.best_ask()->quantity == 6);
    REQUIRE(book.apply(event(13, 15)) == BookStatus::applied);
    CHECK(book.last_sequence() == 15);
}

TEST_CASE("A sequence gap hides the whole book until a fresh snapshot", "[l2]") {
    L2Book<4> book;
    seed(book);
    CHECK(book.apply(event(12, 14, {{Side::bid, 100, 55}})) == BookStatus::sequence_gap);
    require_invalid(book, 10);
    CHECK(book.apply(event(11, 11)) == BookStatus::needs_snapshot);
    seed(book, 20);
    REQUIRE(book.apply(event(21, 21, {{Side::bid, 100, 9}})) == BookStatus::applied);
    CHECK(book.best_bid()->quantity == 9);
}

TEST_CASE("Quantities are absolute and deleting absent levels is idempotent", "[l2]") {
    L2Book<4> book;
    seed(book);
    REQUIRE(book.apply(event(11, 11, {{Side::bid, 100, 2}, {Side::ask, 101, 0},
                                     {Side::bid, 75, 0}})) == BookStatus::applied);
    CHECK(book.best_bid()->quantity == 2);
    CHECK((book.best_ask() == Level{102, 8}));
    REQUIRE(book.apply(event(12, 12, {{Side::bid, 100, 0}, {Side::bid, 99, 0},
                                     {Side::ask, 101, 0}})) == BookStatus::applied);
    CHECK(book.bids().empty());
    CHECK_FALSE(book.best_bid().has_value());
    CHECK(book.asks().size() == 1);
}

TEST_CASE("Insertion and deletion preserve price priority at every position", "[l2]") {
    L2Book<8> book;
    seed(book);
    REQUIRE(book.apply(event(11, 11, {{Side::bid, 98, 1}, {Side::bid, 97, 2},
                                     {Side::ask, 105, 3}, {Side::ask, 104, 4},
                                     {Side::ask, 103, 5}})) == BookStatus::applied);
    REQUIRE(book.apply(event(12, 12, {{Side::bid, 99, 0}, {Side::ask, 103, 0},
                                     {Side::ask, 105, 0}})) == BookStatus::applied);
    const std::array expected_bids{Level{100, 5}, Level{98, 1}, Level{97, 2}};
    const std::array expected_asks{Level{101, 6}, Level{102, 8}, Level{104, 4}};
    CHECK(std::equal(book.bids().begin(), book.bids().end(), expected_bids.begin(), expected_bids.end()));
    CHECK(std::equal(book.asks().begin(), book.asks().end(), expected_asks.begin(), expected_asks.end()));
}

TEST_CASE("A full book can replace a level within one batch regardless of wire order", "[l2]") {
    L2Book<2> book;
    seed(book);
    REQUIRE(book.apply(event(11, 11, {{Side::bid, 98, 4}, {Side::ask, 103, 5},
                                     {Side::bid, 99, 0}, {Side::ask, 102, 0}})) == BookStatus::applied);
    REQUIRE(book.bids().size() == 2);
    REQUIRE(book.asks().size() == 2);
    CHECK(book.bids()[1].price == 98);
    CHECK(book.asks()[1].price == 103);
}

TEST_CASE("Capacity failure does not commit a partially processed batch", "[l2]") {
    L2Book<2> book;
    seed(book);
    CHECK(book.apply(event(11, 11, {{Side::bid, 100, 42}, {Side::ask, 103, 1}})) ==
          BookStatus::capacity_exceeded);
    require_invalid(book, 10);
    seed(book, 50);
    CHECK(book.best_bid()->quantity == 5);
    CHECK(book.asks().size() == 2);
}

TEST_CASE("Crossing is validated after the whole batch", "[l2]") {
    L2Book<4> book;
    seed(book);
    // Applying the bid first transiently crosses the previous best ask.
    REQUIRE(book.apply(event(11, 11, {{Side::bid, 101, 4}, {Side::ask, 101, 0},
                                     {Side::ask, 103, 7}})) == BookStatus::applied);
    CHECK(book.best_bid()->price == 101);
    CHECK(book.best_ask()->price == 102);
    CHECK(book.apply(event(12, 12, {{Side::bid, 102, 1}})) == BookStatus::crossed_book);
    require_invalid(book, 11);
}

TEST_CASE("Crossed and locked snapshots cannot become tradable", "[l2]") {
    L2Book<4> book;
    const std::array bids{Level{100, 1}};
    const std::array locked{Level{100, 2}};
    const std::array crossed{Level{99, 2}};
    CHECK(book.load_snapshot(1, bids, locked) == BookStatus::crossed_book);
    require_invalid(book, 0);
    CHECK(book.load_snapshot(2, bids, crossed) == BookStatus::crossed_book);
    require_invalid(book, 0);
}

TEST_CASE("Invalid delta fields fail closed before any commit", "[l2]") {
    L2Book<4> book;
    const auto invalid = GENERATE(LevelUpdate{Side::bid, 0, 1},
                                  LevelUpdate{Side::bid, -1, 1},
                                  LevelUpdate{Side::ask, 103, -1},
                                  LevelUpdate{static_cast<Side>(255), 103, 1});
    seed(book);
    CHECK(book.apply(event(11, 11, {{Side::bid, 100, 42}, invalid})) == BookStatus::invalid_update);
    require_invalid(book, 10);
    seed(book, 20);
    CHECK(book.best_bid()->quantity == 5);
}

TEST_CASE("Duplicate replacements within an event are rejected", "[l2]") {
    L2Book<4> book;
    seed(book);
    CHECK(book.apply(event(11, 11, {{Side::bid, 100, 1}, {Side::bid, 100, 0}})) ==
          BookStatus::invalid_update);
    require_invalid(book, 10);
}

TEST_CASE("Oversized event counts and reversed sequences are rejected", "[l2]") {
    L2Book<4> book;
    seed(book);
    auto oversized = event(11, 11);
    oversized.count = oversized.updates.size() + 1;
    CHECK(book.apply(oversized) == BookStatus::invalid_update);
    require_invalid(book, 10);
    seed(book);
    CHECK(book.apply(event(12, 11)) == BookStatus::invalid_sequence);
    require_invalid(book, 10);
}

TEST_CASE("Invalid and oversized snapshots never replace the committed sequence", "[l2]") {
    L2Book<2> book;
    seed(book);
    const auto invalid = GENERATE(Level{0, 1}, Level{-1, 1}, Level{100, 0}, Level{100, -1});
    const std::array bad{invalid};
    CHECK(book.load_snapshot(30, bad, {}) == BookStatus::invalid_update);
    require_invalid(book, 10);
    seed(book);
    const std::array too_many{Level{100, 1}, Level{99, 1}, Level{98, 1}};
    CHECK(book.load_snapshot(40, too_many, {}) == BookStatus::capacity_exceeded);
    require_invalid(book, 10);
}

TEST_CASE("Integer extremes do not require price or quantity arithmetic", "[l2]") {
    L2Book<4> book;
    constexpr auto maximum = std::numeric_limits<std::int64_t>::max();
    const std::array bids{Level{maximum - 1, maximum}};
    const std::array asks{Level{maximum, maximum}};
    REQUIRE(book.load_snapshot(10, bids, asks) == BookStatus::applied);
    REQUIRE(book.apply(event(11, 11, {{Side::bid, 1, maximum},
                                     {Side::ask, maximum, maximum - 1}})) == BookStatus::applied);
    CHECK(book.best_bid()->quantity == maximum);
    CHECK(book.best_ask()->quantity == maximum - 1);
    CHECK(book.bids()[1].price == 1);
}

TEST_CASE("Sequence uint64 maximum is reached without overflow or wrap acceptance", "[l2]") {
    L2Book<4> book;
    constexpr auto maximum = std::numeric_limits<Sequence>::max();
    seed(book, maximum - 2);
    REQUIRE(book.apply(event(maximum - 1, maximum, {{Side::bid, 100, 9}})) == BookStatus::applied);
    CHECK(book.last_sequence() == maximum);
    CHECK(book.apply(event(maximum, maximum)) == BookStatus::stale);
    CHECK(book.apply(event(0, 0, {{Side::bid, 100, 99}})) == BookStatus::stale);
    CHECK(book.synchronized());
    CHECK(book.best_bid()->quantity == 9);
}

TEST_CASE("Explicit invalidation prevents reading or updating a stale book", "[l2]") {
    L2Book<4> book;
    seed(book);
    book.invalidate();
    require_invalid(book, 10);
    CHECK(book.apply(event(11, 11)) == BookStatus::needs_snapshot);
    seed(book, 50);
    CHECK(book.synchronized());
}

TEST_CASE("Randomized complete L2 batches match an independent map reference", "[l2][differential]") {
    L2Book<32> book;
    std::map<Price, Quantity, std::greater<Price>> bids;
    std::map<Price, Quantity> asks;
    REQUIRE(book.load_snapshot(0, {}, {}) == BookStatus::applied);
    std::uint64_t state = 0xc41f10b5d77e9a23ULL;
    auto next = [&]() {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        return state;
    };
    Sequence sequence = 0;
    for (std::size_t iteration = 0; iteration < 20000; ++iteration) {
        DepthEvent<8> delta{};
        delta.first_sequence = sequence + 1;
        delta.last_sequence = sequence + 1 + next() % 3;
        delta.count = 1 + next() % 6;
        std::array<bool, 32> touched{};
        for (std::size_t index = 0; index < delta.count; ++index) {
            auto key = static_cast<std::size_t>(next() % touched.size());
            while (touched[key]) { key = (key + 1) % touched.size(); }
            touched[key] = true;
            const auto side = key < 16 ? Side::bid : Side::ask;
            const auto price = static_cast<Price>(key < 16 ? 100 + key : 200 + key - 16);
            const auto quantity = static_cast<Quantity>(next() % 11);
            delta.updates[index] = {side, price, quantity};
            if (side == Side::bid) {
                if (quantity == 0) { bids.erase(price); } else { bids[price] = quantity; }
            } else {
                if (quantity == 0) { asks.erase(price); } else { asks[price] = quantity; }
            }
        }
        INFO("iteration=" << iteration);
        REQUIRE(book.apply(delta) == BookStatus::applied);
        sequence = delta.last_sequence;
        REQUIRE(book.last_sequence() == sequence);
        compare_side(book.bids(), bids);
        compare_side(book.asks(), asks);
    }
}
