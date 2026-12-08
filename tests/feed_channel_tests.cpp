#include <catch_amalgamated.hpp>

#include "specialbot/feed_channel.hpp"

#include <atomic>
#include <cstdint>
#include <thread>
#include <type_traits>

namespace {
using Channel = specialbot::FeedChannel<2, 1>;

Channel::Event event(std::uint64_t sequence) {
    Channel::Event result{};
    result.first_sequence = sequence;
    result.last_sequence = sequence;
    result.receive_time_ns = sequence;
    result.count = 1;
    result.updates[0] = {specialbot::Side::bid, 100,
                         static_cast<std::int64_t>(sequence)};
    return result;
}
static_assert(std::is_trivially_copyable_v<Channel::Envelope>);
} // namespace

TEST_CASE("Feed stamp is one coherently decoded health word", "[feed]") {
    constexpr specialbot::FeedStamp stamp{
        (std::uint64_t{0x71234567} << 33U) |
        (std::uint64_t{0x89abcdef} << 1U) | 1U};
    STATIC_REQUIRE(stamp.connected());
    STATIC_REQUIRE(stamp.generation() == 0x89abcdefU);
    STATIC_REQUIRE(stamp.session() == 0x71234567U);
    STATIC_REQUIRE_FALSE(specialbot::FeedStamp{}.connected());
}

TEST_CASE("Channel is disconnected until a producer starts its session", "[feed]") {
    Channel channel;
    REQUIRE_FALSE(channel.health().connected());
    REQUIRE_FALSE(channel.try_publish(event(1)));
    const auto started = channel.begin_session();
    CHECK(started.connected());
    CHECK(started.session() == 1);
    CHECK(started.generation() == 1);
    REQUIRE(channel.try_publish(event(1)));
    Channel::Envelope received{};
    REQUIRE(channel.try_pop(received));
    CHECK(received.stamp == started);
    CHECK(received.event.last_sequence == 1);
}

TEST_CASE("A terminal full-ring drop changes health without another packet", "[feed]") {
    Channel channel;
    const auto before = channel.begin_session();
    REQUIRE(channel.try_publish(event(91)));
    REQUIRE_FALSE(channel.try_publish(event(92)));
    const auto after = channel.health();
    CHECK(after.connected());
    CHECK(after.session() == before.session());
    CHECK(after.generation() == before.generation() + 1);
    Channel::Envelope old{};
    REQUIRE(channel.try_pop(old));
    CHECK(old.stamp == before);
    CHECK_FALSE(old.stamp == after);
    CHECK(old.event.last_sequence == 91);
    CHECK_FALSE(channel.try_pop(old));
    CHECK(channel.health() == after);
}

TEST_CASE("Reconnect does not imply a reset of the sequence-number domain", "[feed]") {
    Channel channel;
    const auto first = channel.begin_session();
    channel.disconnect();
    const auto disconnected = channel.health();
    CHECK_FALSE(disconnected.connected());
    CHECK(disconnected.session() == first.session());
    CHECK(disconnected.generation() == first.generation() + 1);
    CHECK_FALSE(channel.try_publish(event(2)));
    const auto reconnected = channel.begin_session();
    CHECK(reconnected.connected());
    CHECK(reconnected.session() == first.session());
    CHECK(reconnected.generation() == disconnected.generation() + 1);
    const auto reset = channel.begin_session(true);
    CHECK(reset.session() == first.session() + 1);
    CHECK(reset.generation() == reconnected.generation() + 1);
    channel.report_loss();
    CHECK(channel.health().session() == reset.session());
    CHECK(channel.health().generation() == reset.generation() + 1);
}

TEST_CASE("Disconnect is observable even when no events can be enqueued", "[feed]") {
    Channel channel;
    const auto started = channel.begin_session();
    REQUIRE(channel.try_publish(event(1)));
    channel.disconnect();
    CHECK_FALSE(channel.health().connected());
    CHECK(channel.health().session() == started.session());
    Channel::Envelope old{};
    REQUIRE(channel.try_pop(old));
    CHECK(old.stamp == started);
    CHECK_FALSE(channel.try_publish(event(2)));
}

TEST_CASE("Out-of-band loss and disconnect cross threads with an occupied ring", "[feed][concurrency]") {
    Channel channel;
    std::atomic<bool> ready{false};
    std::atomic<bool> loss_observed{false};
    std::atomic<bool> lost{false};
    specialbot::FeedStamp started{};
    std::thread producer([&] {
        started = channel.begin_session();
        const auto first = channel.try_publish(event(91));
        const auto second = channel.try_publish(event(92));
        lost.store(first && !second, std::memory_order_relaxed);
        ready.store(true, std::memory_order_release);
        while (!loss_observed.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        channel.disconnect();
    });
    while (!ready.load(std::memory_order_acquire)) { std::this_thread::yield(); }
    const auto after_loss = channel.health();
    loss_observed.store(true, std::memory_order_release);
    producer.join();
    REQUIRE(lost.load(std::memory_order_relaxed));
    CHECK(after_loss.connected());
    CHECK(after_loss.generation() == started.generation() + 1);
    CHECK_FALSE(channel.health().connected());
    CHECK(channel.health().generation() == after_loss.generation() + 1);
    Channel::Envelope old{};
    REQUIRE(channel.try_pop(old));
    CHECK(old.stamp == started);
    CHECK_FALSE(old.stamp == channel.health());
}
