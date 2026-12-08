#include <catch_amalgamated.hpp>

#include "specialbot/recovering_book.hpp"

#include <array>
#include <cstdint>

namespace {
using namespace specialbot;
using Book = RecoveringBook<4, 2, 4, 4>;
const std::array bids{Level{100, 10}, Level{99, 9}};
const std::array asks{Level{102, 10}, Level{103, 9}};

template <typename Channel>
typename Channel::Event delta(Sequence sequence, std::uint64_t received_at) {
    typename Channel::Event result{};
    result.first_sequence = sequence;
    result.last_sequence = sequence;
    result.receive_time_ns = received_at;
    result.count = 1;
    result.updates[0] = {Side::bid, 100, static_cast<std::int64_t>(sequence)};
    return result;
}

template <typename Engine>
SnapshotRequest initial_live(typename Engine::Channel& channel, Engine& engine) {
    (void)channel.begin_session();
    engine.poll(10);
    REQUIRE(engine.snapshot_request());
    const auto request = *engine.snapshot_request();
    REQUIRE(engine.accept_snapshot(request, 100, bids, asks,
                                    CoverageKind::top_prefix, CoverageKind::top_prefix,
                                    11, 11));
    REQUIRE_FALSE(engine.quotes(11));
    REQUIRE(channel.try_publish(delta<typename Engine::Channel>(101, 12)));
    engine.poll(12); // A capacity-one pump needs the next poll to observe empty.
    REQUIRE(engine.quotes(12));
    REQUIRE(engine.state() == RecoveryState::live);
    return request;
}
} // namespace

TEST_CASE("Crossed snapshot responses cannot replace a newer recovery request", "[recovery][adversarial]") {
    Book::Channel channel;
    Book engine(channel);
    (void)channel.begin_session();
    engine.poll(10);
    REQUIRE(engine.snapshot_request());
    const auto first = *engine.snapshot_request();
    engine.snapshot_failed(first, 11);
    REQUIRE(engine.snapshot_request());
    const auto second = *engine.snapshot_request();
    REQUIRE(second.request_id > first.request_id);
    CHECK_FALSE(engine.accept_snapshot(first, 90, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      12, 12));
    REQUIRE(engine.snapshot_request());
    CHECK(*engine.snapshot_request() == second);
    REQUIRE(engine.accept_snapshot(second, 100, bids, asks,
                                   CoverageKind::top_prefix, CoverageKind::top_prefix,
                                   13, 13));
    CHECK_FALSE(engine.accept_snapshot(first, 90, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      14, 14));
    CHECK(engine.state() == RecoveryState::awaiting_bridge);
    REQUIRE(channel.try_publish(delta<Book::Channel>(101, 15)));
    REQUIRE(engine.quotes(15));
    CHECK(engine.quotes(15)->sequence == 101);
}

TEST_CASE("Loss and ordinary reconnect retain floor while explicit domain reset permits lower IDs", "[recovery][adversarial]") {
    Book::Channel channel;
    Book engine(channel);
    (void)initial_live(channel, engine);
    channel.report_loss();
    engine.poll(13);
    REQUIRE(engine.snapshot_request());
    const auto loss_request = *engine.snapshot_request();
    CHECK(loss_request.minimum_sequence == 101);
    CHECK_FALSE(engine.accept_snapshot(loss_request, 90, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      14, 14));
    CHECK(engine.committed_sequence() == 101);
    channel.disconnect();
    engine.poll(15);
    (void)channel.begin_session();
    engine.poll(16);
    REQUIRE(engine.snapshot_request());
    const auto same_domain = *engine.snapshot_request();
    CHECK(same_domain.minimum_sequence == 101);
    CHECK_FALSE(engine.accept_snapshot(same_domain, 90, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      17, 17));
    (void)channel.begin_session(true);
    engine.poll(20);
    REQUIRE(engine.snapshot_request());
    const auto reset = *engine.snapshot_request();
    CHECK(reset.stamp.session() != same_domain.stamp.session());
    CHECK(reset.minimum_sequence == 0);
    CHECK_FALSE(engine.accept_snapshot(same_domain, 1000, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      21, 21));
    REQUIRE(engine.accept_snapshot(reset, 5, bids, asks,
                                   CoverageKind::top_prefix, CoverageKind::top_prefix,
                                   22, 22));
    REQUIRE_FALSE(engine.quotes(22));
    REQUIRE(channel.try_publish(delta<Book::Channel>(6, 23)));
    const auto quote = engine.quotes(23);
    REQUIRE(quote);
    CHECK(quote->sequence == 6);
}

TEST_CASE("Final dropped packet blocks quotes before stale backlog is consumed", "[recovery][adversarial]") {
    using SmallBook = RecoveringBook<4, 2, 1, 4>;
    SmallBook::Channel channel;
    SmallBook engine(channel);
    (void)initial_live(channel, engine);
    const auto live = engine.quotes(12);
    REQUIRE(live);
    REQUIRE(channel.try_publish(delta<SmallBook::Channel>(102, 13)));
    REQUIRE_FALSE(channel.try_publish(delta<SmallBook::Channel>(103, 14)));
    // Producer stops here. No later event exists to reveal a sequence gap.
    CHECK_FALSE(engine.quotes(14));
    CHECK_FALSE(engine.current(*live, 14));
    REQUIRE(engine.snapshot_request());
    CHECK(engine.snapshot_request()->minimum_sequence == 101);
    CHECK(engine.committed_sequence() == 101);
    CHECK_FALSE(engine.quotes(15));
}

TEST_CASE("Stale sequence traffic cannot extend the applied-event freshness deadline", "[recovery][adversarial]") {
    Book::Channel channel;
    RecoveryConfig config{};
    config.max_age_ns = 10;
    Book engine(channel, config);
    (void)initial_live(channel, engine);
    REQUIRE(channel.try_publish(delta<Book::Channel>(101, 20)));
    CHECK(engine.quotes(20));
    CHECK_FALSE(engine.quotes(23));
    CHECK(engine.reason() == RecoveryReason::stale_feed);
    REQUIRE(engine.snapshot_request());
    CHECK(engine.snapshot_request()->minimum_sequence == 101);
}

TEST_CASE("Bad clock or config fails closed rather than reopening on a later call", "[recovery][adversarial]") {
    SECTION("regressing owner clock") {
        Book::Channel channel;
        Book engine(channel);
        (void)initial_live(channel, engine);
        CHECK_FALSE(engine.quotes(11));
        CHECK(engine.state() == RecoveryState::failed);
        CHECK(engine.reason() == RecoveryReason::clock_error);
        CHECK_FALSE(engine.quotes(13));
        CHECK_FALSE(engine.snapshot_request());
    }
    SECTION("zero timestamp") {
        Book::Channel channel;
        Book engine(channel);
        (void)initial_live(channel, engine);
        REQUIRE(channel.try_publish(delta<Book::Channel>(102, 0)));
        CHECK_FALSE(engine.quotes(13));
        CHECK(engine.reason() == RecoveryReason::invalid_timestamp);
    }
    SECTION("future receive timestamp") {
        Book::Channel channel;
        Book engine(channel);
        (void)initial_live(channel, engine);
        REQUIRE(channel.try_publish(delta<Book::Channel>(102, 100)));
        CHECK_FALSE(engine.quotes(13));
        CHECK(engine.reason() == RecoveryReason::invalid_timestamp);
    }
    SECTION("zero freshness threshold") {
        Book::Channel channel;
        RecoveryConfig config{};
        config.max_age_ns = 0;
        Book engine(channel, config);
        (void)channel.begin_session();
        CHECK_FALSE(engine.quotes(10));
        CHECK(engine.state() == RecoveryState::failed);
        CHECK_FALSE(engine.snapshot_request());
    }
    SECTION("decision depth exceeds supported capacity") {
        Book::Channel channel;
        RecoveryConfig config{};
        config.decision_levels = 5;
        Book engine(channel, config);
        (void)channel.begin_session();
        CHECK_FALSE(engine.quotes(10));
        CHECK(engine.state() == RecoveryState::failed);
        CHECK_FALSE(engine.snapshot_request());
    }
}

TEST_CASE("Recovery timeout attempts are bounded and outstanding tokens expire", "[recovery][adversarial]") {
    Book::Channel channel;
    RecoveryConfig config{};
    config.snapshot_timeout_ns = 5;
    config.max_snapshot_attempts = 2;
    Book engine(channel, config);
    (void)channel.begin_session();
    engine.poll(10);
    REQUIRE(engine.snapshot_request());
    const auto first = *engine.snapshot_request();
    engine.poll(15);
    REQUIRE(engine.snapshot_request());
    CHECK(engine.snapshot_request()->request_id > first.request_id);
    CHECK_FALSE(engine.accept_snapshot(first, 100, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      16, 16));
    engine.poll(20);
    CHECK(engine.state() == RecoveryState::failed);
    CHECK(engine.reason() == RecoveryReason::exhausted);
    CHECK_FALSE(engine.snapshot_request());
    CHECK_FALSE(engine.quotes(21));
}

TEST_CASE("Bootstrap overflow invalidates the response token before it can load a snapshot", "[recovery][adversarial]") {
    using BoundedBook = RecoveringBook<4, 2, 4, 2>;
    BoundedBook::Channel channel;
    BoundedBook engine(channel);
    (void)channel.begin_session();
    engine.poll(10);
    REQUIRE(engine.snapshot_request());
    const auto first = *engine.snapshot_request();
    REQUIRE(channel.try_publish(delta<BoundedBook::Channel>(101, 11)));
    REQUIRE(channel.try_publish(delta<BoundedBook::Channel>(102, 12)));
    REQUIRE(channel.try_publish(delta<BoundedBook::Channel>(103, 13)));
    engine.poll(13);
    CHECK(engine.reason() == RecoveryReason::bootstrap_overflow);
    REQUIRE(engine.snapshot_request());
    CHECK(engine.snapshot_request()->request_id > first.request_id);
    CHECK_FALSE(engine.accept_snapshot(first, 100, bids, asks,
                                      CoverageKind::top_prefix, CoverageKind::top_prefix,
                                      14, 14));
    CHECK_FALSE(engine.quotes(14));
}
