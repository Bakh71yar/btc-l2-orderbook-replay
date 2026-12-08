#pragma once

#include "specialbot/feed_channel.hpp"
#include "specialbot/l2_book.hpp"
#include "specialbot/snapshot_coverage.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <span>

namespace specialbot {

enum class RecoveryState { disconnected, waiting_snapshot, awaiting_bridge, live, failed };
enum class RecoveryReason {
    session_change, transport_loss, sequence_error, invalid_timestamp,
    stale_feed, snapshot_timeout, snapshot_rejected, bootstrap_overflow,
    coverage_exhausted, clock_error, exhausted
};

struct RecoveryConfig {
    std::uint64_t max_age_ns{100000000};
    std::uint64_t snapshot_timeout_ns{500000000};
    std::size_t max_snapshot_attempts{3};
    std::size_t decision_levels{1};
};

struct SnapshotRequest {
    FeedStamp stamp{};
    std::uint64_t request_id{};
    std::uint64_t requested_at_ns{};
    Sequence minimum_sequence{};
    friend bool operator==(const SnapshotRequest&, const SnapshotRequest&) = default;
};

struct GuardedQuotes {
    Level bid{};
    Level ask{};
    Sequence sequence{};
    FeedStamp stamp{};
};

// Consumer/engine-thread owner. I/O services snapshot_request() off the hot path
// and returns its unchanged token with a response. No network thread touches
// the book. All times use the same local monotonic clock, never exchange time.
template <std::size_t MaxLevels = 256, std::size_t MaxUpdates = 64,
          std::size_t QueueCapacity = 1024, std::size_t BootstrapCapacity = 128>
class RecoveringBook {
    static_assert(BootstrapCapacity > 0);
public:
    using Channel = FeedChannel<MaxUpdates, QueueCapacity>;
    using Event = DepthEvent<MaxUpdates>;

    explicit RecoveringBook(Channel& channel, RecoveryConfig config = {}) noexcept
        : channel_(channel), config_(config),
          valid_config_(config.max_age_ns > 0 && config.snapshot_timeout_ns > 0 &&
                        config.max_snapshot_attempts > 0 && config.decision_levels > 0 &&
                        config.decision_levels <= MaxLevels) {}

    [[nodiscard]] RecoveryState state() const noexcept { return state_; }
    [[nodiscard]] RecoveryReason reason() const noexcept { return reason_; }
    [[nodiscard]] Sequence committed_sequence() const noexcept { return floor_; }
    [[nodiscard]] std::optional<SnapshotRequest> snapshot_request() const noexcept {
        return pending_;
    }

    // Bounded pump. If the bound is reached, quotes remain gated until a later
    // pump observes an empty queue, avoiding authorization under unknown backlog.
    void poll(std::uint64_t now_ns) noexcept {
        if (!check_clock(now_ns)) { return; }
        observe_health(now_ns);
        typename Channel::Envelope envelope{};
        backlog_ = true;
        for (std::size_t i = 0; i < QueueCapacity; ++i) {
            if (!channel_.try_pop(envelope)) { backlog_ = false; break; }
            if (envelope.stamp == stamp_ && stamp_.connected() &&
                state_ != RecoveryState::failed) {
                consume(envelope.event, now_ns);
            }
        }
        observe_health(now_ns);
        if (state_ == RecoveryState::live &&
            (last_applied_rx_ == 0 || now_ns - last_applied_rx_ > config_.max_age_ns)) {
            recover(now_ns, RecoveryReason::stale_feed);
        } else if (pending_ && now_ns - pending_->requested_at_ns >= config_.snapshot_timeout_ns) {
            recover(now_ns, RecoveryReason::snapshot_timeout);
        } else if (state_ == RecoveryState::awaiting_bridge &&
                   now_ns - bridge_started_ns_ >= config_.snapshot_timeout_ns) {
            recover(now_ns, RecoveryReason::snapshot_timeout);
        }
    }

    [[nodiscard]] std::optional<GuardedQuotes> quotes(std::uint64_t now_ns) noexcept {
        poll(now_ns);
        if (state_ != RecoveryState::live || backlog_ ||
            channel_.health() != stamp_ || !coverage_ ||
            !coverage_->covers(book_, config_.decision_levels)) { return std::nullopt; }
        return GuardedQuotes{*book_.best_bid(), *book_.best_ask(),
                             book_.last_sequence(), stamp_};
    }

    // Recheck immediately before a future gateway submits a decision. A token
    // cannot freeze a concurrent producer; authorization is for this observation.
    [[nodiscard]] bool current(const GuardedQuotes& quote, std::uint64_t now_ns) noexcept {
        const auto latest = quotes(now_ns);
        return latest && latest->stamp == quote.stamp && latest->sequence == quote.sequence;
    }

    // A snapshot alone never opens the quote gate. At least one fresh advancing
    // diff must bridge it, including when the snapshot covers all buffered events.
    [[nodiscard]] bool accept_snapshot(const SnapshotRequest& token, Sequence sequence,
                                       std::span<const Level> bids,
                                       std::span<const Level> asks,
                                       CoverageKind bid_kind, CoverageKind ask_kind,
                                       std::uint64_t received_at_ns,
                                       std::uint64_t now_ns) noexcept {
        poll(now_ns);
        if (!pending_ || *pending_ != token || channel_.health() != stamp_) { return false; }
        if (received_at_ns == 0 || received_at_ns < token.requested_at_ns ||
            received_at_ns > now_ns || now_ns - received_at_ns > config_.max_age_ns ||
            sequence < token.minimum_sequence) {
            recover(now_ns, RecoveryReason::snapshot_rejected);
            return false;
        }
        const auto coverage = SnapshotCoverage::from_snapshot(bids, asks, bid_kind, ask_kind);
        if (!coverage || book_.load_snapshot(sequence, bids, asks) != BookStatus::applied ||
            !coverage->covers(book_, config_.decision_levels)) {
            recover(now_ns, RecoveryReason::snapshot_rejected);
            return false;
        }
        coverage_ = coverage;
        pending_.reset();
        snapshot_sequence_ = sequence;
        if (sequence > floor_) { floor_ = sequence; }
        state_ = RecoveryState::awaiting_bridge;
        bridge_started_ns_ = now_ns;
        const auto count = buffered_;
        buffered_ = 0;
        for (std::size_t i = 0; i < count; ++i) {
            if (now_ns - bootstrap_[i].receive_time_ns > config_.max_age_ns) {
                recover(now_ns, RecoveryReason::invalid_timestamp);
                return false;
            }
            if (!apply(bootstrap_[i], now_ns)) { return false; }
        }
        // A producer can fault during replay; observe it before any gate opens.
        observe_health(now_ns);
        return state_ == RecoveryState::live || state_ == RecoveryState::awaiting_bridge;
    }

    void snapshot_failed(const SnapshotRequest& token, std::uint64_t now_ns) noexcept {
        poll(now_ns);
        if (pending_ && *pending_ == token) { recover(now_ns, RecoveryReason::snapshot_rejected); }
    }

private:
    bool check_clock(std::uint64_t now) noexcept {
        if (!valid_config_ || now == 0 || now < last_now_) {
            fail(RecoveryReason::clock_error);
            return false;
        }
        last_now_ = now;
        return true;
    }

    void observe_health(std::uint64_t now) noexcept {
        const auto health = channel_.health();
        if (health == stamp_) { return; }
        const bool changed_session = health.session() != stamp_.session();
        stamp_ = health;
        if (changed_session) { floor_ = 0; last_seen_rx_ = 0; }
        attempts_ = 0;
        book_.invalidate();
        coverage_.reset();
        pending_.reset();
        buffered_ = 0;
        last_applied_rx_ = 0;
        if (!health.connected()) { state_ = RecoveryState::disconnected; return; }
        recover(now, changed_session ? RecoveryReason::session_change : RecoveryReason::transport_loss);
    }

    void fail(RecoveryReason reason) noexcept {
        book_.invalidate();
        state_ = RecoveryState::failed;
        reason_ = reason;
        pending_.reset();
        coverage_.reset();
        buffered_ = 0;
    }

    void recover(std::uint64_t now, RecoveryReason reason) noexcept {
        book_.invalidate();
        coverage_.reset();
        pending_.reset();
        buffered_ = 0;
        reason_ = reason;
        if (attempts_ >= config_.max_snapshot_attempts ||
            request_id_ == std::numeric_limits<std::uint64_t>::max()) {
            fail(RecoveryReason::exhausted);
            return;
        }
        ++attempts_;
        pending_ = SnapshotRequest{stamp_, ++request_id_, now, floor_};
        state_ = RecoveryState::waiting_snapshot;
    }

    void consume(const Event& event, std::uint64_t now) noexcept {
        const auto rx = event.receive_time_ns;
        if (rx == 0 || rx > now || rx < last_seen_rx_ || now - rx > config_.max_age_ns) {
            recover(now, RecoveryReason::invalid_timestamp);
            return;
        }
        last_seen_rx_ = rx;
        if (state_ == RecoveryState::waiting_snapshot) {
            if (buffered_ == BootstrapCapacity) {
                recover(now, RecoveryReason::bootstrap_overflow);
            } else {
                bootstrap_[buffered_++] = event;
            }
            return;
        }
        if (state_ == RecoveryState::live || state_ == RecoveryState::awaiting_bridge) {
            (void)apply(event, now);
        }
    }

    bool apply(const Event& event, std::uint64_t now) noexcept {
        const auto status = book_.apply(event);
        if (status == BookStatus::stale) { return true; }
        if (status != BookStatus::applied) {
            recover(now, RecoveryReason::sequence_error);
            return false;
        }
        floor_ = book_.last_sequence();
        last_applied_rx_ = event.receive_time_ns;
        if (!coverage_ || !coverage_->covers(book_, config_.decision_levels)) {
            recover(now, RecoveryReason::coverage_exhausted);
            return false;
        }
        if (state_ == RecoveryState::awaiting_bridge &&
            book_.last_sequence() > snapshot_sequence_) {
            state_ = RecoveryState::live;
            attempts_ = 0;
        }
        return true;
    }

    Channel& channel_;
    RecoveryConfig config_;
    bool valid_config_{};
    L2Book<MaxLevels> book_{};
    std::optional<SnapshotCoverage> coverage_{};
    std::optional<SnapshotRequest> pending_{};
    std::array<Event, BootstrapCapacity> bootstrap_{};
    std::size_t buffered_{};
    std::size_t attempts_{};
    std::uint64_t request_id_{};
    std::uint64_t last_now_{};
    std::uint64_t last_seen_rx_{};
    std::uint64_t last_applied_rx_{};
    std::uint64_t bridge_started_ns_{};
    Sequence floor_{};
    Sequence snapshot_sequence_{};
    FeedStamp stamp_{};
    RecoveryState state_{RecoveryState::disconnected};
    RecoveryReason reason_{RecoveryReason::session_change};
    bool backlog_{};
};

} // namespace specialbot
