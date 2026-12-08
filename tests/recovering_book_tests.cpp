#include <catch_amalgamated.hpp>
#include "specialbot/recovering_book.hpp"

#include <array>

namespace {
using namespace specialbot;
using Channel = FeedChannel<4, 8>;
using Owner = RecoveringBook<8, 4, 8, 4>;
const std::array bids{Level{100, 4}, Level{99, 5}};
const std::array asks{Level{102, 4}, Level{103, 5}};
constexpr RecoveryConfig config{50, 100, 3, 1};

DepthEvent<4> delta(Sequence seq, std::uint64_t time) {
    DepthEvent<4> result{};
    result.first_sequence = result.last_sequence = seq;
    result.receive_time_ns = time;
    result.count = 1;
    result.updates[0] = {Side::bid, 100, 7};
    return result;
}
void snapshot(Owner& owner, Sequence seq, std::uint64_t time) {
    const auto request = owner.snapshot_request();
    REQUIRE(request);
    REQUIRE(owner.accept_snapshot(*request, seq, bids, asks,
                                  CoverageKind::top_prefix, CoverageKind::top_prefix,
                                  time, time));
}
void live(Channel& channel, Owner& owner) {
    (void)channel.begin_session();
    owner.poll(100);
    snapshot(owner, 10, 100);
    REQUIRE_FALSE(owner.quotes(100));
    REQUIRE(channel.try_publish(delta(11, 101)));
    REQUIRE(owner.quotes(101));
}
} // namespace

TEST_CASE("Recovery discards crossed responses and refuses same-session rollback", "[recovery][A-001]") {
    Channel channel;
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    const auto request_a = *owner.snapshot_request();
    owner.snapshot_failed(request_a, 100);
    const auto request_b = *owner.snapshot_request();
    REQUIRE(request_a.request_id != request_b.request_id);
    CHECK_FALSE(owner.accept_snapshot(request_a, 9, bids, asks,
                                     CoverageKind::top_prefix, CoverageKind::top_prefix, 100, 100));
    CHECK(owner.snapshot_request() == request_b);
    snapshot(owner, 10, 100);
    REQUIRE(channel.try_publish(delta(11, 101)));
    REQUIRE(owner.quotes(101));
    REQUIRE(channel.try_publish(delta(14, 102)));
    CHECK_FALSE(owner.quotes(102));
    const auto recovery = *owner.snapshot_request();
    CHECK(recovery.minimum_sequence == 11);
    CHECK_FALSE(owner.accept_snapshot(recovery, 9, bids, asks,
                                     CoverageKind::top_prefix, CoverageKind::top_prefix, 102, 102));
    CHECK(owner.committed_sequence() == 11);
    CHECK_FALSE(owner.quotes(102));
    const auto retry = *owner.snapshot_request();
    CHECK(retry.request_id > recovery.request_id);
    snapshot(owner, 14, 102);
    REQUIRE(channel.try_publish(delta(15, 103)));
    REQUIRE(owner.quotes(103));
    CHECK(owner.quotes(103)->sequence == 15);
}

TEST_CASE("Bootstrap replays buffered complete ranges but requires an advancing bridge", "[recovery][A-001]") {
    Channel channel;
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    REQUIRE(channel.try_publish(delta(11, 101)));
    REQUIRE(channel.try_publish(delta(12, 102)));
    snapshot(owner, 10, 102);
    REQUIRE(owner.quotes(102));
    CHECK(owner.quotes(102)->sequence == 12);

    channel.report_loss();
    owner.poll(103);
    REQUIRE(channel.try_publish(delta(13, 104)));
    snapshot(owner, 20, 104);
    CHECK(owner.state() == RecoveryState::awaiting_bridge);
    CHECK_FALSE(owner.quotes(104));
    REQUIRE(channel.try_publish(delta(21, 105)));
    CHECK(owner.quotes(105)->sequence == 21);
}

TEST_CASE("Bootstrap overflow invalidates an outstanding snapshot request", "[recovery][A-001]") {
    Channel channel;
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    const auto old = *owner.snapshot_request();
    for (Sequence seq = 11; seq <= 15; ++seq) {
        REQUIRE(channel.try_publish(delta(seq, 101)));
    }
    owner.poll(101);
    CHECK(owner.reason() == RecoveryReason::bootstrap_overflow);
    REQUIRE(owner.snapshot_request());
    CHECK(owner.snapshot_request()->request_id > old.request_id);
    CHECK_FALSE(owner.accept_snapshot(old, 15, bids, asks,
                                     CoverageKind::top_prefix, CoverageKind::top_prefix, 101, 101));
    CHECK_FALSE(owner.quotes(101));
}

TEST_CASE("Snapshot requests retry on timeout and stop at a bounded attempt budget", "[recovery][A-001]") {
    Channel channel;
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    const auto first = *owner.snapshot_request();
    owner.poll(200);
    REQUIRE(owner.snapshot_request());
    CHECK(owner.snapshot_request()->request_id > first.request_id);
    owner.poll(300);
    REQUIRE(owner.snapshot_request());
    owner.poll(400);
    CHECK(owner.state() == RecoveryState::failed);
    CHECK_FALSE(owner.snapshot_request());
    CHECK_FALSE(owner.quotes(400));
}

TEST_CASE("Feed silence and nonadvancing deltas cannot keep quotes fresh", "[recovery][A-002]") {
    Channel channel;
    Owner owner(channel, config);
    live(channel, owner);
    REQUIRE(channel.try_publish(delta(11, 151))); // Duplicate ID, recent receive time.
    CHECK(owner.quotes(151)); // Inclusive max age: 151 - 101 == 50.
    CHECK_FALSE(owner.quotes(152));
    CHECK(owner.reason() == RecoveryReason::stale_feed);
    CHECK(owner.snapshot_request());
}

TEST_CASE("Zero future regressing and delayed receive times fail closed", "[recovery][A-002]") {
    Channel channel;
    Owner owner(channel, config);
    live(channel, owner);
    const auto bad_time = GENERATE(std::uint64_t{0}, std::uint64_t{103}, std::uint64_t{100});
    REQUIRE(channel.try_publish(delta(12, bad_time)));
    CHECK_FALSE(owner.quotes(102));
    CHECK(owner.reason() == RecoveryReason::invalid_timestamp);
}

TEST_CASE("Consumer backlog age uses producer receive time instead of process time", "[recovery][A-002]") {
    Channel channel;
    Owner owner(channel, config);
    live(channel, owner);
    REQUIRE(channel.try_publish(delta(12, 102)));
    CHECK_FALSE(owner.quotes(153));
    CHECK(owner.reason() == RecoveryReason::invalid_timestamp);
}

TEST_CASE("Unknown depth cannot become eligible after known snapshot prefix is exhausted", "[recovery][A-003]") {
    Channel channel;
    Owner owner(channel, config);
    live(channel, owner);
    auto outside = delta(12, 102);
    outside.updates[0] = {Side::bid, 97, 8};
    REQUIRE(channel.try_publish(outside));
    REQUIRE(owner.quotes(102));
    auto remove = delta(13, 103);
    remove.count = 2;
    remove.updates[0] = {Side::bid, 100, 0};
    remove.updates[1] = {Side::bid, 99, 0};
    REQUIRE(channel.try_publish(remove));
    // Unknown unchanged price 98 could outrank known 97. Never expose 97.
    CHECK_FALSE(owner.quotes(103));
    CHECK(owner.reason() == RecoveryReason::coverage_exhausted);
    CHECK(owner.snapshot_request());
}

TEST_CASE("Quote token is rejected after newer committed data", "[recovery]") {
    Channel channel;
    Owner owner(channel, config);
    live(channel, owner);
    const auto quote = *owner.quotes(101);
    REQUIRE(owner.current(quote, 101));
    REQUIRE(channel.try_publish(delta(12, 102)));
    CHECK_FALSE(owner.current(quote, 102));
    CHECK(owner.quotes(102)->sequence == 12);
}

TEST_CASE("Ring overflow during bootstrap revokes the outstanding response", "[recovery][A-001][A-002]") {
    using Small = RecoveringBook<8, 4, 1, 4>;
    Small::Channel channel;
    Small owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    const auto before = *owner.snapshot_request();
    REQUIRE(channel.try_publish(delta(11, 101)));
    REQUIRE_FALSE(channel.try_publish(delta(12, 102)));
    CHECK_FALSE(owner.accept_snapshot(before, 12, bids, asks,
                                     CoverageKind::top_prefix, CoverageKind::top_prefix, 102, 102));
    REQUIRE(owner.snapshot_request());
    CHECK(owner.snapshot_request()->stamp != before.stamp);
    CHECK_FALSE(owner.quotes(102));
}

TEST_CASE("Buffered replay that ages while snapshot is in flight restarts recovery", "[recovery][A-001][A-002]") {
    Channel channel;
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    const auto request = *owner.snapshot_request();
    REQUIRE(channel.try_publish(delta(11, 101)));
    owner.poll(101);
    CHECK_FALSE(owner.accept_snapshot(request, 10, bids, asks,
                                     CoverageKind::top_prefix, CoverageKind::top_prefix, 160, 160));
    CHECK(owner.reason() == RecoveryReason::invalid_timestamp);
    REQUIRE(owner.snapshot_request());
    CHECK(owner.snapshot_request()->request_id > request.request_id);
    CHECK_FALSE(owner.quotes(160));
}

TEST_CASE("Snapshot response receive time is checked against request and local clock", "[recovery][A-001]") {
    Channel channel;
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(100);
    const auto request = *owner.snapshot_request();
    const auto received = GENERATE(std::uint64_t{0}, std::uint64_t{99}, std::uint64_t{102});
    CHECK_FALSE(owner.accept_snapshot(request, 10, bids, asks,
                                     CoverageKind::top_prefix, CoverageKind::top_prefix, received, 101));
    CHECK(owner.reason() == RecoveryReason::snapshot_rejected);
    CHECK_FALSE(owner.quotes(101));
}

TEST_CASE("Recovery enforces configured feature depth rather than only best quotes", "[recovery][A-003]") {
    Channel channel;
    auto depth_config = config;
    depth_config.decision_levels = 2;
    Owner owner(channel, depth_config);
    live(channel, owner);
    auto replace = delta(12, 102);
    replace.count = 2;
    replace.updates[0] = {Side::bid, 99, 0};
    replace.updates[1] = {Side::bid, 97, 8};
    REQUIRE(channel.try_publish(replace));
    CHECK_FALSE(owner.quotes(102));
    CHECK(owner.reason() == RecoveryReason::coverage_exhausted);
}
