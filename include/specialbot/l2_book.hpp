#pragma once

#include "specialbot/types.hpp"

#include <array>
#include <cstddef>
#include <initializer_list>
#include <limits>
#include <optional>
#include <span>

namespace specialbot {

enum class BookStatus : std::uint8_t {
    applied,
    stale,
    needs_snapshot,
    sequence_gap,
    invalid_sequence,
    invalid_update,
    capacity_exceeded,
    crossed_book
};

// Single-owner, market-by-price book; never a matching engine or L3 queue.
// Two fixed storage banks give whole-event commit with no heap allocation.
template <std::size_t MaxLevels = 256>
class alignas(64) L2Book {
    static_assert(MaxLevels > 0);

    struct BookSide {
        std::array<Level, MaxLevels> levels{};
        std::size_t size{};
    };
    struct Storage {
        BookSide bids{};
        BookSide asks{};
    };

public:
    [[nodiscard]] bool synchronized() const noexcept { return synchronized_; }
    [[nodiscard]] Sequence last_sequence() const noexcept { return sequence_; }
    [[nodiscard]] static constexpr std::size_t capacity_per_side() noexcept {
        return MaxLevels;
    }
    void invalidate() noexcept { synchronized_ = false; }

    // Views become logically invalid at the next mutating call. Invalid books
    // expose no tradable data, including after a gap or failed snapshot.
    [[nodiscard]] std::span<const Level> bids() const noexcept {
        const auto& side = storage_[active_].bids;
        return synchronized_ ? std::span<const Level>(side.levels.data(), side.size)
                             : std::span<const Level>();
    }
    [[nodiscard]] std::span<const Level> asks() const noexcept {
        const auto& side = storage_[active_].asks;
        return synchronized_ ? std::span<const Level>(side.levels.data(), side.size)
                             : std::span<const Level>();
    }
    [[nodiscard]] std::optional<Level> best_bid() const noexcept {
        const auto view = bids();
        return view.empty() ? std::nullopt : std::optional<Level>(view.front());
    }
    [[nodiscard]] std::optional<Level> best_ask() const noexcept {
        const auto view = asks();
        return view.empty() ? std::nullopt : std::optional<Level>(view.front());
    }

    // Caller certifies that snapshot coverage is complete for its configured
    // price domain. Reject oversized snapshots; silently retaining top-N is unsafe.
    [[nodiscard]] BookStatus load_snapshot(Sequence sequence,
                                          std::span<const Level> bids,
                                          std::span<const Level> asks) noexcept {
        if (bids.size() > MaxLevels || asks.size() > MaxLevels) {
            return fail(BookStatus::capacity_exceeded);
        }
        auto& next = storage_[active_ ^ 1U];
        next.bids.size = 0;
        next.asks.size = 0;
        if (!load_side(next.bids, Side::bid, bids) ||
            !load_side(next.asks, Side::ask, asks)) {
            return fail(BookStatus::invalid_update);
        }
        if (crossed(next)) { return fail(BookStatus::crossed_book); }
        active_ ^= 1U;
        sequence_ = sequence;
        synchronized_ = true;
        return BookStatus::applied;
    }

    // Inclusive sequence ranges: accept U <= local_u + 1 <= u, discard u <=
    // local_u, invalidate on U > local_u + 1. Adapter must select a compatible
    // venue contract (e.g. Binance Spot); this is not universal across venues.
    template <std::size_t MaxUpdates>
    [[nodiscard]] BookStatus apply(const DepthEvent<MaxUpdates>& event) noexcept {
        if (!synchronized_) { return BookStatus::needs_snapshot; }
        if (event.first_sequence > event.last_sequence) {
            return fail(BookStatus::invalid_sequence);
        }
        if (event.last_sequence <= sequence_) { return BookStatus::stale; }
        // Avoid overflow in local_u + 1. With local_u == max all events are stale.
        if (sequence_ == std::numeric_limits<Sequence>::max()) {
            return BookStatus::stale;
        }
        if (event.first_sequence > sequence_ + 1) {
            return fail(BookStatus::sequence_gap);
        }
        if (event.count > MaxUpdates) { return fail(BookStatus::invalid_update); }
        for (std::size_t i = 0; i < event.count; ++i) {
            const auto& update = event.updates[i];
            if (!valid_side(update.side) || update.price <= 0 || update.quantity < 0) {
                return fail(BookStatus::invalid_update);
            }
            // Ambiguous duplicate replacements are rejected, not order-dependent.
            for (std::size_t j = 0; j < i; ++j) {
                if (event.updates[j].side == update.side &&
                    event.updates[j].price == update.price) {
                    return fail(BookStatus::invalid_update);
                }
            }
        }
        auto& next = storage_[active_ ^ 1U];
        const auto& current = storage_[active_];
        copy_side(next.bids, current.bids);
        copy_side(next.asks, current.asks);
        // Delete first so a full book can replace a level within one batch.
        for (bool deletions : {true, false}) {
            for (std::size_t i = 0; i < event.count; ++i) {
                const auto& update = event.updates[i];
                if ((update.quantity == 0) != deletions) { continue; }
                auto& side = update.side == Side::bid ? next.bids : next.asks;
                if (!replace(side, update.side, {update.price, update.quantity})) {
                    return fail(BookStatus::capacity_exceeded);
                }
            }
        }
        if (crossed(next)) { return fail(BookStatus::crossed_book); }
        active_ ^= 1U;
        sequence_ = event.last_sequence;
        return BookStatus::applied;
    }

private:
    [[nodiscard]] BookStatus fail(BookStatus status) noexcept {
        synchronized_ = false;
        return status;
    }
    static bool valid_side(Side side) noexcept {
        return side == Side::bid || side == Side::ask;
    }
    static bool before(Price a, Price b, Side side) noexcept {
        return side == Side::bid ? a > b : a < b;
    }
    static std::size_t lower_bound(const BookSide& side, Side direction,
                                   Price price) noexcept {
        std::size_t first = 0;
        std::size_t last = side.size;
        while (first < last) {
            const auto middle = first + (last - first) / 2;
            if (before(side.levels[middle].price, price, direction)) {
                first = middle + 1;
            } else {
                last = middle;
            }
        }
        return first;
    }
    static bool replace(BookSide& side, Side direction, Level level) noexcept {
        const auto index = lower_bound(side, direction, level.price);
        const bool found = index < side.size && side.levels[index].price == level.price;
        if (level.quantity == 0) {
            if (found) {
                for (std::size_t i = index; i + 1 < side.size; ++i) {
                    side.levels[i] = side.levels[i + 1];
                }
                --side.size;
            }
            return true;
        }
        if (found) { side.levels[index].quantity = level.quantity; return true; }
        if (side.size == MaxLevels) { return false; }
        for (auto i = side.size; i > index; --i) { side.levels[i] = side.levels[i - 1]; }
        side.levels[index] = level;
        ++side.size;
        return true;
    }
    static bool load_side(BookSide& destination, Side direction,
                          std::span<const Level> source) noexcept {
        for (const auto& level : source) {
            if (level.price <= 0 || level.quantity <= 0) { return false; }
            const auto index = lower_bound(destination, direction, level.price);
            if (index < destination.size && destination.levels[index].price == level.price) {
                return false;
            }
            if (!replace(destination, direction, level)) { return false; }
        }
        return true;
    }
    static void copy_side(BookSide& destination, const BookSide& source) noexcept {
        destination.size = source.size;
        for (std::size_t i = 0; i < source.size; ++i) {
            destination.levels[i] = source.levels[i];
        }
    }
    static bool crossed(const Storage& storage) noexcept {
        return storage.bids.size != 0 && storage.asks.size != 0 &&
               storage.bids.levels[0].price >= storage.asks.levels[0].price;
    }

    std::array<Storage, 2> storage_{};
    Sequence sequence_{};
    unsigned active_{};
    bool synchronized_{};
};

} // namespace specialbot
