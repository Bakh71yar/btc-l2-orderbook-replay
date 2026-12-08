#include "specialbot/l2_book.hpp"
#include "specialbot/recovering_book.hpp"
#include "specialbot/spsc_ring.hpp"
#include "specialbot/types.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <charconv>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <iostream>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string_view>
#include <system_error>
#include <thread>
#include <vector>

namespace {
using Clock = std::chrono::steady_clock;
using Event = specialbot::DepthEvent<8>;
constexpr std::size_t warmup_count = 20000;

// A compiler barrier, not a CPU instruction or a measurement overhead correction.
// The memory clobber requires the mutated object to be materialized before the
// ending clock read, even when its contents are not all inspected by validation.
template <typename T>
inline void escape(const T& value) noexcept {
#if defined(__clang__) || defined(__GNUC__)
    asm volatile("" : : "r"(&value) : "memory");
#else
    std::atomic_signal_fence(std::memory_order_seq_cst);
    (void)value;
#endif
}

struct Result {
    const char* name;
    std::size_t samples;
    std::int64_t p50;
    std::int64_t p99;
    std::int64_t p999;
    std::int64_t minimum;
    std::int64_t maximum;
    std::uint64_t checksum;
};

std::int64_t quantile(const std::vector<std::int64_t>& values,
                      std::size_t per_mille) {
    // Nearest rank: ceil(p * N) - 1. Arguments and N are positive.
    const auto rank = (values.size() * per_mille + 999) / 1000;
    return values[rank - 1];
}

template <typename Operation, typename Validate>
Result measure(const char* name, std::size_t samples, Operation operation,
               Validate validate) {
    std::vector<std::int64_t> durations(samples); // Outside measured operations.
    std::uint64_t checksum = 0;
    for (std::size_t i = 0; i < warmup_count; ++i) {
        checksum ^= validate(operation(i), i);
    }
    for (std::size_t i = 0; i < samples; ++i) {
        const auto index = warmup_count + i;
        std::atomic_signal_fence(std::memory_order_seq_cst);
        const auto before = Clock::now();
        const auto result = operation(index);
        std::atomic_signal_fence(std::memory_order_seq_cst);
        const auto after = Clock::now();
        // Validation, digest calculation, and duration storage are not timed.
        checksum = (checksum * 1099511628211ULL) ^ validate(result, index);
        durations[i] = std::chrono::duration_cast<std::chrono::nanoseconds>(
                           after - before).count();
    }
    std::sort(durations.begin(), durations.end());
    return {name, samples, quantile(durations, 500), quantile(durations, 990),
            quantile(durations, 999), durations.front(), durations.back(), checksum};
}

struct ThreadJoinGuard {
    std::thread& worker;
    std::atomic<bool>& stop;
    ~ThreadJoinGuard() {
        stop.store(true, std::memory_order_relaxed);
        if (worker.joinable()) { worker.join(); }
    }
};

void print(const Result& result) {
    std::cout << result.name << ',' << result.samples << ',' << result.p50 << ','
              << result.p99 << ',' << result.p999 << ',' << result.minimum << ','
              << result.maximum << ',' << result.checksum << '\n';
}

void initialize_book(specialbot::L2Book<256>& book) {
    std::array<specialbot::Level, 128> bids{};
    std::array<specialbot::Level, 128> asks{};
    for (std::size_t i = 0; i < bids.size(); ++i) {
        bids[i] = {100000 - static_cast<std::int64_t>(i), 100};
        asks[i] = {100100 + static_cast<std::int64_t>(i), 100};
    }
    if (book.load_snapshot(0, bids, asks) != specialbot::BookStatus::applied) {
        throw std::runtime_error("benchmark snapshot rejected");
    }
}

std::vector<Event> make_events(std::size_t samples, std::size_t updates) {
    std::vector<Event> events(samples + warmup_count);
    for (std::size_t i = 0; i < events.size(); ++i) {
        auto& event = events[i];
        event.first_sequence = i + 1;
        event.last_sequence = i + 1;
        event.count = updates;
        for (std::size_t j = 0; j < updates; ++j) {
            const auto depth = static_cast<std::int64_t>((i * 17 + j * 13) % 128);
            const auto side = j % 2 == 0 ? specialbot::Side::bid : specialbot::Side::ask;
            const auto price = side == specialbot::Side::bid ? 100000 - depth
                                                           : 100100 + depth;
            event.updates[j] = {side, price,
                               100 + static_cast<std::int64_t>((i + j) % 1024)};
        }
    }
    return events;
}

Result book_case(const char* name, std::size_t samples,
                 const std::vector<Event>& events) {
    specialbot::L2Book<256> book;
    initialize_book(book);
    return measure(name, samples,
        [&](std::size_t i) {
            const auto result = book.apply(events[i]);
            escape(book);
            return result;
        },
        [&](specialbot::BookStatus result, std::size_t i) {
            if (result != specialbot::BookStatus::applied ||
                book.last_sequence() != events[i].last_sequence ||
                !book.synchronized()) {
                throw std::runtime_error("benchmark depth event rejected");
            }
            const auto best = book.best_bid();
            if (!best) { throw std::runtime_error("benchmark book unexpectedly empty"); }
            return static_cast<std::uint64_t>(best->price) ^
                   static_cast<std::uint64_t>(best->quantity) ^ book.last_sequence();
        });
}

Result guarded_feed_case(std::size_t samples) {
    using Owner = specialbot::RecoveringBook<256, 8, 1024, 128>;
    Owner::Channel channel;
    const specialbot::RecoveryConfig config{1000000000, 1000000000, 3, 8};
    Owner owner(channel, config);
    (void)channel.begin_session();
    owner.poll(1);
    const auto request = owner.snapshot_request();
    if (!request) { throw std::runtime_error("guarded benchmark request missing"); }

    std::array<specialbot::Level, 128> bids{};
    std::array<specialbot::Level, 128> asks{};
    for (std::size_t i = 0; i < bids.size(); ++i) {
        bids[i] = {100000 - static_cast<std::int64_t>(i), 100};
        asks[i] = {100100 + static_cast<std::int64_t>(i), 100};
    }
    if (!owner.accept_snapshot(*request, 0, bids, asks,
                               specialbot::CoverageKind::top_prefix,
                               specialbot::CoverageKind::top_prefix, 1, 1)) {
        throw std::runtime_error("guarded benchmark snapshot rejected");
    }
    Event bridge{};
    bridge.first_sequence = 1;
    bridge.last_sequence = 1;
    bridge.receive_time_ns = 1000;
    if (!channel.try_publish(bridge) || !owner.quotes(1000)) {
        throw std::runtime_error("guarded benchmark bridge rejected");
    }

    // Both monotonic timestamps and sequence IDs advance through warmup and
    // measurement. These are synthetic inputs, not measured network timestamps.
    auto events = make_events(samples, 8);
    for (std::size_t i = 0; i < events.size(); ++i) {
        events[i].first_sequence = i + 2;
        events[i].last_sequence = i + 2;
        events[i].receive_time_ns = (i + 2) * 1000;
    }
    return measure("guarded_feed_publish_apply_quote_8", samples,
        [&](std::size_t i) {
            const bool published = channel.try_publish(events[i]);
            auto quote = owner.quotes(events[i].receive_time_ns);
            escape(channel);
            escape(owner);
            if (!published) { quote.reset(); }
            return quote;
        },
        [&](const std::optional<specialbot::GuardedQuotes>& quote, std::size_t i) {
            if (!quote || quote->sequence != events[i].last_sequence ||
                quote->bid.price != 100000 || quote->ask.price != 100100 ||
                owner.committed_sequence() != quote->sequence) {
                throw std::runtime_error("guarded benchmark quote rejected/mismatched");
            }
            return quote->sequence ^ static_cast<std::uint64_t>(quote->bid.price) ^
                   static_cast<std::uint64_t>(quote->bid.quantity);
        });
}

std::int64_t observed_clock_step() {
    auto previous = Clock::now();
    auto minimum = std::numeric_limits<std::int64_t>::max();
    for (std::size_t i = 0; i < 100000; ++i) {
        const auto current = Clock::now();
        const auto delta = std::chrono::duration_cast<std::chrono::nanoseconds>(
                               current - previous).count();
        if (delta > 0) { minimum = std::min(minimum, delta); }
        previous = current;
    }
    return minimum == std::numeric_limits<std::int64_t>::max() ? 0 : minimum;
}

std::size_t parse_samples(int argc, char** argv) {
    if (argc == 1) { return 200000; }
    if (argc != 3 || std::string_view(argv[1]) != "--samples") {
        throw std::runtime_error("usage: latency_bench [--samples N]");
    }
    const std::string_view text(argv[2]);
    std::size_t samples = 0;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), samples);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size() ||
        samples < 1000 || samples > 2000000) {
        throw std::runtime_error("samples must be an integer in [1000, 2000000]");
    }
    return samples;
}
} // namespace

int main(int argc, char** argv) {
    try {
        const auto samples = parse_samples(argc, argv);
        std::cerr << "warmup_per_case=" << warmup_count
                  << " clock=steady_clock clock_period_num=" << Clock::period::num
                  << " clock_period_den=" << Clock::period::den
                  << " min_observed_positive_clock_delta_ns=" << observed_clock_step()
                  << " depth_event_payload_bytes=" << sizeof(Event)
                  << " book_capacity_per_side=256 initial_levels_per_side=128"
                  << " timer_overhead_subtracted=false affinity=uncontrolled\n";
        std::cout << "benchmark,samples,p50_ns,p99_ns,p999_ns,min_ns,max_ns,checksum\n";
        print(measure("clock_baseline", samples,
                      [](std::size_t i) { escape(i); return i; },
                      [](std::size_t result, std::size_t) {
                          return static_cast<std::uint64_t>(result);
                      }));

        auto events = make_events(samples, 1);
        print(book_case("l2_replace_1_at_128_levels", samples, events));
        events = make_events(samples, 8);
        print(book_case("l2_replace_8_at_128_levels", samples, events));

        for (std::size_t i = 0; i < events.size(); ++i) {
            events[i].count = 1;
            // Alternating deletion and reinsertion moves 127 contiguous levels.
            events[i].updates[0] = {specialbot::Side::bid, 100000,
                                   i % 2 == 0 ? 0 : 100};
        }
        print(book_case("l2_best_delete_insert_alternating", samples, events));
        for (std::size_t i = 0; i < events.size(); ++i) {
            // Insert a new best bid, then delete it. The spread remains positive.
            events[i].updates[0] = {specialbot::Side::bid, 100001,
                                   i % 2 == 0 ? 100 : 0};
        }
        print(book_case("l2_front_insert_delete_alternating", samples, events));

        specialbot::SpscRing<Event, 1024> local_queue;
        Event local_output{};
        print(measure("spsc_local_push_pop_pair_event8", samples,
            [&](std::size_t i) {
                const bool pushed = local_queue.try_push(events[i]);
                const bool popped = local_queue.try_pop(local_output);
                escape(local_queue);
                escape(local_output);
                return pushed && popped;
            },
            [&](bool okay, std::size_t i) {
                if (!okay || local_output.last_sequence != events[i].last_sequence ||
                    local_output.updates[0].price != events[i].updates[0].price ||
                    local_output.updates[0].quantity != events[i].updates[0].quantity) {
                    throw std::runtime_error("local SPSC payload mismatch");
                }
                return local_output.last_sequence ^
                       static_cast<std::uint64_t>(local_output.updates[0].quantity);
            }));

        // This is a round trip through two queues and two threads. It is not a
        // measurement of one-way feed latency. Busy waiting and OS scheduling
        // are included; no affinity or real-time scheduling is requested.
        specialbot::SpscRing<Event, 1> requests;
        specialbot::SpscRing<Event, 1> acknowledgements;
        std::atomic<bool> stop{false};
        std::thread responder([&] {
            Event request{};
            while (!stop.load(std::memory_order_relaxed)) {
                if (!requests.try_pop(request)) { continue; }
                while (!acknowledgements.try_push(request)) {
                    if (stop.load(std::memory_order_relaxed)) { return; }
                }
            }
        });
        ThreadJoinGuard join_guard{responder, stop};
        Event response{};
        const auto cross_samples = std::min(samples, std::size_t{100000});
        const auto cross_result = measure("spsc_two_thread_round_trip_event8_each_way",
            cross_samples,
            [&](std::size_t i) {
                while (!requests.try_push(events[i])) {}
                while (!acknowledgements.try_pop(response)) {}
                escape(response);
                return response.last_sequence;
            },
            [&](std::uint64_t sequence, std::size_t i) {
                if (sequence != events[i].last_sequence ||
                    response.updates[0].price != events[i].updates[0].price ||
                    response.updates[0].quantity != events[i].updates[0].quantity) {
                    throw std::runtime_error("round-trip SPSC payload mismatch");
                }
                return sequence ^ static_cast<std::uint64_t>(response.updates[0].quantity);
            });
        stop.store(true, std::memory_order_relaxed);
        responder.join();
        print(cross_result);

        // Same-thread publication + bounded owner pump + guarded quote read.
        // This includes health/epoch, sequence, timestamp and coverage checks;
        // it does not claim inter-thread queueing or real feed latency.
        print(guarded_feed_case(samples));
    } catch (const std::exception& error) {
        std::cerr << "benchmark failed: " << error.what() << '\n';
        return 1;
    }
}
