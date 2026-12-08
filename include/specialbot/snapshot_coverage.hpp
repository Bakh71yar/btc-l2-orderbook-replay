#pragma once

#include "specialbot/l2_book.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace specialbot {

enum class CoverageKind : std::uint8_t { complete, top_prefix };

// Coverage of a normalized, best-to-worst venue snapshot. A top-prefix snapshot
// certifies every price at least as competitive as its final returned level;
// unchanged depth beyond that boundary remains unknown. Completeness must come
// from a verified venue/adapter contract, never from local storage capacity.
// The boundary cannot be widened merely because later deltas reveal deeper keys.
class SnapshotCoverage final {
public:
    [[nodiscard]] static std::optional<SnapshotCoverage> from_snapshot(
        std::span<const Level> bids, std::span<const Level> asks,
        CoverageKind bids_kind, CoverageKind asks_kind) noexcept {
        if (!valid_side(bids, Side::bid, bids_kind) ||
            !valid_side(asks, Side::ask, asks_kind)) {
            return std::nullopt;
        }
        if (!bids.empty() && !asks.empty() && bids.front().price >= asks.front().price) {
            return std::nullopt;
        }
        return SnapshotCoverage{bids_kind, asks_kind,
                                bids.empty() ? Price{} : bids.back().price,
                                asks.empty() ? Price{} : asks.back().price};
    }

    [[nodiscard]] static std::optional<SnapshotCoverage> from_snapshot(
        std::span<const Level> bids, std::span<const Level> asks,
        bool bids_complete, bool asks_complete) noexcept {
        return from_snapshot(bids, asks,
                             bids_complete ? CoverageKind::complete : CoverageKind::top_prefix,
                             asks_complete ? CoverageKind::complete : CoverageKind::top_prefix);
    }

    // Both sides must supply the entire decision depth. Looking only at the best
    // level when a feature consumes multiple levels would incorrectly authorize
    // features whose lower levels lie outside certified snapshot coverage.
    template <std::size_t MaxLevels>
    [[nodiscard]] bool covers(const L2Book<MaxLevels>& book,
                              std::size_t decision_levels = 1) const noexcept {
        if (decision_levels == 0 || !book.synchronized()) { return false; }
        const auto bids = book.bids();
        const auto asks = book.asks();
        if (bids.size() < decision_levels || asks.size() < decision_levels) {
            return false;
        }
        return (bids_kind_ == CoverageKind::complete ||
                bids[decision_levels - 1].price >= bid_floor_) &&
               (asks_kind_ == CoverageKind::complete ||
                asks[decision_levels - 1].price <= ask_ceiling_);
    }

    [[nodiscard]] std::optional<Price> bid_floor() const noexcept {
        return bids_kind_ == CoverageKind::complete ? std::nullopt
                                                   : std::optional<Price>{bid_floor_};
    }
    [[nodiscard]] std::optional<Price> ask_ceiling() const noexcept {
        return asks_kind_ == CoverageKind::complete ? std::nullopt
                                                   : std::optional<Price>{ask_ceiling_};
    }

private:
    SnapshotCoverage(CoverageKind bids_kind, CoverageKind asks_kind,
                     Price bid_floor, Price ask_ceiling) noexcept
        : bids_kind_(bids_kind), asks_kind_(asks_kind),
          bid_floor_(bid_floor), ask_ceiling_(ask_ceiling) {}

    static bool valid_side(std::span<const Level> levels, Side side,
                           CoverageKind kind) noexcept {
        if (kind != CoverageKind::complete && kind != CoverageKind::top_prefix) {
            return false;
        }
        if (levels.empty()) { return kind == CoverageKind::complete; }
        for (std::size_t index = 0; index < levels.size(); ++index) {
            const auto& level = levels[index];
            if (level.price <= 0 || level.quantity <= 0) { return false; }
            if (index != 0) {
                const auto previous = levels[index - 1].price;
                if (side == Side::bid ? previous <= level.price : previous >= level.price) {
                    return false;
                }
            }
        }
        return true;
    }

    CoverageKind bids_kind_;
    CoverageKind asks_kind_;
    Price bid_floor_;
    Price ask_ceiling_;
};

} // namespace specialbot
