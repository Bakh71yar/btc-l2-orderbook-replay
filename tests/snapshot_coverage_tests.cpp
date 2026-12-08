#include <catch_amalgamated.hpp>

#include "specialbot/snapshot_coverage.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>

namespace {
using namespace specialbot;

constexpr std::array bids{Level{100, 4}, Level{99, 5}};
constexpr std::array asks{Level{102, 4}, Level{103, 5}};

DepthEvent<4> replacement(Sequence sequence, Side side, Price price, Quantity quantity) {
    DepthEvent<4> event{};
    event.first_sequence = sequence;
    event.last_sequence = sequence;
    event.count = 1;
    event.updates[0] = {side, price, quantity};
    return event;
}
} // namespace

TEST_CASE("Top-prefix coverage certifies only its original immutable price boundaries", "[coverage]") {
    const auto coverage = SnapshotCoverage::from_snapshot(
        bids, asks, CoverageKind::top_prefix, CoverageKind::top_prefix);
    REQUIRE(coverage.has_value());
    REQUIRE(coverage->bid_floor() == 99);
    REQUIRE(coverage->ask_ceiling() == 103);
    L2Book<8> book;
    REQUIRE(book.load_snapshot(10, bids, asks) == BookStatus::applied);
    CHECK(coverage->covers(book));
    CHECK(coverage->covers(book, 2));
    CHECK_FALSE(coverage->covers(book, 0));
    CHECK_FALSE(coverage->covers(book, 3));
    CHECK_FALSE(coverage->covers(book, std::numeric_limits<std::size_t>::max()));

    // An observed bid at 97 does not establish whether an unchanged bid at 98
    // exists. Unknown depth can therefore outrank it after the known prefix dies.
    REQUIRE(book.apply(replacement(11, Side::bid, 97, 8)) == BookStatus::applied);
    CHECK(coverage->covers(book, 2));
    REQUIRE(book.apply(replacement(12, Side::bid, 100, 0)) == BookStatus::applied);
    CHECK(coverage->covers(book));
    CHECK_FALSE(coverage->covers(book, 2));
    REQUIRE(book.apply(replacement(13, Side::bid, 99, 0)) == BookStatus::applied);
    REQUIRE(book.best_bid()->price == 97);
    CHECK_FALSE(coverage->covers(book));
    CHECK(coverage->bid_floor() == 99);
}

TEST_CASE("Unknown ask depth cannot become eligible after certified asks are removed", "[coverage]") {
    const auto coverage = SnapshotCoverage::from_snapshot(bids, asks, false, false);
    REQUIRE(coverage.has_value());
    L2Book<8> book;
    REQUIRE(book.load_snapshot(10, bids, asks) == BookStatus::applied);
    // An unchanged unobserved ask may remain at 104, better than newly seen 105.
    REQUIRE(book.apply(replacement(11, Side::ask, 105, 8)) == BookStatus::applied);
    REQUIRE(book.apply(replacement(12, Side::ask, 102, 0)) == BookStatus::applied);
    CHECK(coverage->covers(book));
    CHECK_FALSE(coverage->covers(book, 2));
    REQUIRE(book.apply(replacement(13, Side::ask, 103, 0)) == BookStatus::applied);
    REQUIRE(book.best_ask()->price == 105);
    CHECK_FALSE(coverage->covers(book));
    CHECK(coverage->ask_ceiling() == 103);
}

TEST_CASE("New levels inside certified prefix remain safe and exact boundaries are included", "[coverage]") {
    const auto coverage = SnapshotCoverage::from_snapshot(bids, asks, false, false);
    REQUIRE(coverage.has_value());
    L2Book<8> book;
    REQUIRE(book.load_snapshot(10, bids, asks) == BookStatus::applied);
    REQUIRE(book.apply(replacement(11, Side::bid, 101, 2)) == BookStatus::applied);
    CHECK(coverage->covers(book, 2));
    REQUIRE(book.apply(replacement(12, Side::bid, 100, 0)) == BookStatus::applied);
    CHECK(coverage->covers(book, 2));
    REQUIRE(book.apply(replacement(13, Side::bid, 101, 0)) == BookStatus::applied);
    CHECK(coverage->covers(book));
    CHECK_FALSE(coverage->covers(book, 2));
}

TEST_CASE("Complete coverage permits newly observed depth but still requires two populated sides", "[coverage]") {
    const auto complete = SnapshotCoverage::from_snapshot(bids, asks, true, true);
    REQUIRE(complete.has_value());
    CHECK_FALSE(complete->bid_floor().has_value());
    CHECK_FALSE(complete->ask_ceiling().has_value());
    L2Book<8> book;
    REQUIRE(book.load_snapshot(10, bids, asks) == BookStatus::applied);
    REQUIRE(book.apply(replacement(11, Side::bid, 97, 8)) == BookStatus::applied);
    REQUIRE(book.apply(replacement(12, Side::bid, 100, 0)) == BookStatus::applied);
    REQUIRE(book.apply(replacement(13, Side::bid, 99, 0)) == BookStatus::applied);
    CHECK(complete->covers(book));
    REQUIRE(book.apply(replacement(14, Side::bid, 97, 0)) == BookStatus::applied);
    CHECK_FALSE(complete->covers(book));
    book.invalidate();
    CHECK_FALSE(complete->covers(book));
}

TEST_CASE("Only explicitly complete snapshot sides may be empty", "[coverage]") {
    CHECK_FALSE(SnapshotCoverage::from_snapshot({}, asks, false, false).has_value());
    CHECK_FALSE(SnapshotCoverage::from_snapshot(bids, {}, false, false).has_value());
    const auto coverage = SnapshotCoverage::from_snapshot({}, {}, true, true);
    REQUIRE(coverage.has_value());
    L2Book<8> book;
    REQUIRE(book.load_snapshot(0, {}, {}) == BookStatus::applied);
    CHECK_FALSE(coverage->covers(book));
    REQUIRE(book.apply(replacement(1, Side::bid, 100, 1)) == BookStatus::applied);
    CHECK_FALSE(coverage->covers(book));
    REQUIRE(book.apply(replacement(2, Side::ask, 102, 1)) == BookStatus::applied);
    CHECK(coverage->covers(book));
}

TEST_CASE("Coverage metadata rejects invalid enum, ordering, keys, quantities and spread", "[coverage]") {
    CHECK_FALSE(SnapshotCoverage::from_snapshot(
        bids, asks, static_cast<CoverageKind>(255), CoverageKind::top_prefix).has_value());
    CHECK_FALSE(SnapshotCoverage::from_snapshot(
        bids, asks, CoverageKind::top_prefix, static_cast<CoverageKind>(255)).has_value());
    const auto invalid_bids = GENERATE(std::array{Level{99, 1}, Level{100, 1}},
                                       std::array{Level{100, 1}, Level{100, 2}},
                                       std::array{Level{100, 1}, Level{0, 2}},
                                       std::array{Level{100, 1}, Level{-1, 2}},
                                       std::array{Level{100, 0}, Level{99, 2}},
                                       std::array{Level{100, -1}, Level{99, 2}});
    CHECK_FALSE(SnapshotCoverage::from_snapshot(invalid_bids, asks, false, false).has_value());
    const std::array reverse_asks{Level{103, 1}, Level{102, 1}};
    const std::array duplicate_asks{Level{102, 1}, Level{102, 1}};
    const std::array locked_asks{Level{100, 1}};
    const std::array crossed_asks{Level{99, 1}};
    CHECK_FALSE(SnapshotCoverage::from_snapshot(bids, reverse_asks, false, false).has_value());
    CHECK_FALSE(SnapshotCoverage::from_snapshot(bids, duplicate_asks, false, false).has_value());
    CHECK_FALSE(SnapshotCoverage::from_snapshot(bids, locked_asks, false, false).has_value());
    CHECK_FALSE(SnapshotCoverage::from_snapshot(bids, crossed_asks, false, false).has_value());
}

TEST_CASE("Coverage comparisons preserve signed integer extremes without arithmetic", "[coverage]") {
    constexpr auto maximum = std::numeric_limits<Price>::max();
    const std::array extreme_bids{Level{maximum - 1, 1}};
    const std::array extreme_asks{Level{maximum, 1}};
    const auto coverage = SnapshotCoverage::from_snapshot(extreme_bids, extreme_asks, false, false);
    REQUIRE(coverage.has_value());
    L2Book<2> book;
    REQUIRE(book.load_snapshot(0, extreme_bids, extreme_asks) == BookStatus::applied);
    CHECK(coverage->covers(book));
}
