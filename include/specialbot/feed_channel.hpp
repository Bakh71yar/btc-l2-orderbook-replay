#pragma once

#include "specialbot/spsc_ring.hpp"
#include "specialbot/types.hpp"

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <limits>

namespace specialbot {

// One coherent health word: connected[0], generation[1..32], session[33..63].
// Session identifies the sequence-number domain; ordinary reconnect/recovery
// changes generation without implicitly permitting sequence-number rollback.
struct FeedStamp {
    std::uint64_t value{};

    [[nodiscard]] constexpr bool connected() const noexcept {
        return (value & 1U) != 0;
    }
    [[nodiscard]] constexpr std::uint32_t generation() const noexcept {
        return static_cast<std::uint32_t>(value >> 1U);
    }
    [[nodiscard]] constexpr std::uint32_t session() const noexcept {
        return static_cast<std::uint32_t>(value >> 33U);
    }
    friend constexpr bool operator==(const FeedStamp&, const FeedStamp&) = default;
};

// Network-owner/engine-owner channel. Only the producer calls begin_session,
// report_loss, disconnect and try_publish; only the consumer calls try_pop.
// Either owner may acquire a coherent health stamp, including while the event
// ring is full. A failed enqueue signals loss out of band before returning.
// The consumer owns book invalidation; the network owner never accesses a book.
template <std::size_t MaxUpdates = 64, std::size_t Capacity = 1024>
class FeedChannel final {
    static_assert(std::atomic<std::uint64_t>::is_always_lock_free);

public:
    using Event = DepthEvent<MaxUpdates>;
    struct Envelope {
        FeedStamp stamp{};
        Event event{};
    };

    FeedChannel() noexcept = default;
    FeedChannel(const FeedChannel&) = delete;
    FeedChannel& operator=(const FeedChannel&) = delete;

    // Explicit true means an actual new sequence-number domain. Reconnecting
    // an ordinary transport does not by itself establish such a reset.
    [[nodiscard]] FeedStamp begin_session(bool reset_sequence_domain = false) noexcept {
        const auto previous = local_health();
        if (exhausted(previous)) { return previous; }
        auto session = previous.session();
        if (session == 0) {
            session = 1;
        } else if (reset_sequence_domain) {
            if (session == maximum_session) { return fail_closed(); }
            ++session;
        }
        return transition(previous, session, true);
    }

    void report_loss() noexcept {
        const auto previous = local_health();
        if (!exhausted(previous)) {
            (void)transition(previous, previous.session(), previous.connected());
        }
    }

    void disconnect() noexcept {
        const auto previous = local_health();
        if (!exhausted(previous) && previous.connected()) {
            (void)transition(previous, previous.session(), false);
        }
    }

    [[nodiscard]] bool try_publish(const Event& event) noexcept {
        const auto stamp = local_health();
        if (!stamp.connected()) { return false; }
        if (!queue_.try_push(Envelope{stamp, event})) {
            report_loss();
            return false;
        }
        return true;
    }

    [[nodiscard]] bool try_pop(Envelope& envelope) noexcept {
        return queue_.try_pop(envelope);
    }

    [[nodiscard]] FeedStamp health() const noexcept {
        return {health_.load(std::memory_order_acquire)};
    }

private:
    static constexpr std::uint32_t maximum_generation =
        std::numeric_limits<std::uint32_t>::max();
    static constexpr std::uint32_t maximum_session = 0x7fffffffU;
    static constexpr std::uint64_t exhausted_word =
        std::numeric_limits<std::uint64_t>::max() & ~std::uint64_t{1};

    [[nodiscard]] FeedStamp local_health() const noexcept {
        return {health_.load(std::memory_order_relaxed)};
    }
    static bool exhausted(FeedStamp stamp) noexcept {
        return stamp.value == exhausted_word;
    }
    [[nodiscard]] FeedStamp fail_closed() noexcept {
        health_.store(exhausted_word, std::memory_order_release);
        return {exhausted_word};
    }
    [[nodiscard]] FeedStamp transition(FeedStamp previous, std::uint32_t session,
                                       bool connected) noexcept {
        if (previous.generation() == maximum_generation) { return fail_closed(); }
        const auto generation = previous.generation() + 1U;
        const FeedStamp next{(static_cast<std::uint64_t>(session) << 33U) |
                             (static_cast<std::uint64_t>(generation) << 1U) |
                             static_cast<std::uint64_t>(connected)};
        health_.store(next.value, std::memory_order_release);
        return next;
    }

    // A single producer writes health. No CAS loop, lock, allocation, or queue
    // capacity is needed for loss publication. Saturation permanently disconnects
    // before generation/session reuse (32-bit generation, 31-bit session).
    alignas(128) std::atomic<std::uint64_t> health_{0};
    SpscRing<Envelope, Capacity> queue_{};
};

} // namespace specialbot
