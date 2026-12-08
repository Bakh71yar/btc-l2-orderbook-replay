#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace specialbot {

using Price = std::int64_t;
using Quantity = std::int64_t;
using Sequence = std::uint64_t;

enum class Side : std::uint8_t { bid, ask };

struct Level {
    Price price{};
    Quantity quantity{};
    friend constexpr bool operator==(const Level&, const Level&) = default;
};

struct LevelUpdate {
    Side side{};
    Price price{};
    Quantity quantity{}; // Absolute quantity; zero deletes the level.
};

// One complete normalized venue event. Oversized wire events must be rejected
// by the adapter, never truncated or split into independently published events.
template <std::size_t MaxUpdates = 64>
struct DepthEvent {
    Sequence first_sequence{};
    Sequence last_sequence{};
    std::uint64_t receive_time_ns{};
    std::size_t count{};
    std::array<LevelUpdate, MaxUpdates> updates{};
};

static_assert(std::is_trivially_copyable_v<DepthEvent<>>);
static_assert(sizeof(Price) == 8 && sizeof(Quantity) == 8);

} // namespace specialbot
