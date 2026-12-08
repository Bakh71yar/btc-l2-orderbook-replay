#include <catch_amalgamated.hpp>
#include "specialbot/l2_book.hpp"
#include "specialbot/spsc_ring.hpp"
#include "specialbot/recovering_book.hpp"

#include <cstdlib>
#include <limits>
#include <new>

namespace {
thread_local bool tracking = false;
thread_local std::size_t allocations = 0;

void* allocate(std::size_t size, std::size_t alignment = 0) {
    if (tracking) { ++allocations; }
    void* memory = nullptr;
    if (alignment == 0) {
        memory = std::malloc(size == 0 ? 1 : size);
    } else if (posix_memalign(&memory, alignment, size == 0 ? 1 : size) != 0) {
        memory = nullptr;
    }
    if (memory == nullptr) { throw std::bad_alloc(); }
    return memory;
}
struct AllocationScope {
    AllocationScope() { allocations = 0; tracking = true; }
    ~AllocationScope() { tracking = false; }
};
} // namespace

void* operator new(std::size_t size) { return allocate(size); }
void* operator new[](std::size_t size) { return allocate(size); }
void* operator new(std::size_t size, std::align_val_t align) {
    return allocate(size, static_cast<std::size_t>(align));
}
void* operator new[](std::size_t size, std::align_val_t align) {
    return allocate(size, static_cast<std::size_t>(align));
}
void* operator new(std::size_t size, const std::nothrow_t&) noexcept {
    try { return allocate(size); } catch (...) { return nullptr; }
}
void* operator new[](std::size_t size, const std::nothrow_t&) noexcept {
    try { return allocate(size); } catch (...) { return nullptr; }
}
void* operator new(std::size_t size, std::align_val_t align, const std::nothrow_t&) noexcept {
    try { return allocate(size, static_cast<std::size_t>(align)); }
    catch (...) { return nullptr; }
}
void* operator new[](std::size_t size, std::align_val_t align, const std::nothrow_t&) noexcept {
    try { return allocate(size, static_cast<std::size_t>(align)); }
    catch (...) { return nullptr; }
}
void operator delete(void* memory) noexcept { std::free(memory); }
void operator delete[](void* memory) noexcept { std::free(memory); }
void operator delete(void* memory, std::size_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::size_t) noexcept { std::free(memory); }
void operator delete(void* memory, std::align_val_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::align_val_t) noexcept { std::free(memory); }
void operator delete(void* memory, std::size_t, std::align_val_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::size_t, std::align_val_t) noexcept { std::free(memory); }
void operator delete(void* memory, const std::nothrow_t&) noexcept { std::free(memory); }
void operator delete[](void* memory, const std::nothrow_t&) noexcept { std::free(memory); }
void operator delete(void* memory, std::align_val_t, const std::nothrow_t&) noexcept { std::free(memory); }
void operator delete[](void* memory, std::align_val_t, const std::nothrow_t&) noexcept { std::free(memory); }

TEST_CASE("Allocation probe detects explicit allocation", "[allocation]") {
    void* memory = nullptr;
    {
        AllocationScope scope;
        // Call the replacement directly to avoid new-expression allocation elision.
        memory = ::operator new(17);
    }
    ::operator delete(memory);
    REQUIRE(allocations == 1);
}

TEST_CASE("Book and normalized tick queue allocate no C++ heap storage", "[allocation]") {
    bool valid = true;
    {
        AllocationScope scope;
        specialbot::L2Book<16> book;
        specialbot::SpscRing<specialbot::DepthEvent<4>, 8> queue;
        const std::array<specialbot::Level, 2> bids{{{100, 4}, {99, 5}}};
        const std::array<specialbot::Level, 2> asks{{{102, 4}, {103, 5}}};
        valid = book.load_snapshot(0, bids, asks) == specialbot::BookStatus::applied;
        for (std::uint64_t i = 1; i <= 10000; ++i) {
            specialbot::DepthEvent<4> event{};
            event.first_sequence = i;
            event.last_sequence = i;
            event.count = 2;
            event.updates[0] = {specialbot::Side::bid, 100, static_cast<std::int64_t>(i)};
            event.updates[1] = {specialbot::Side::ask, 102, static_cast<std::int64_t>(i)};
            valid = queue.try_push(event) && valid;
            specialbot::DepthEvent<4> received{};
            valid = queue.try_pop(received) && valid;
            valid = (book.apply(received) == specialbot::BookStatus::applied) && valid;
        }
        specialbot::DepthEvent<4> gap{};
        gap.first_sequence = 10002;
        gap.last_sequence = 10002;
        valid = (book.apply(gap) == specialbot::BookStatus::sequence_gap) && valid;
        valid = (book.load_snapshot(10002, bids, asks) == specialbot::BookStatus::applied) && valid;
    }
    // Catch2 assertions can allocate and are intentionally outside the scope.
    REQUIRE(valid);
    REQUIRE(allocations == 0);
}

TEST_CASE("Guarded recovery and quote path allocate no current-thread C++ heap", "[allocation][recovery]") {
    bool valid = true;
    {
        AllocationScope scope;
        specialbot::FeedChannel<4, 8> channel;
        specialbot::RecoveringBook<16, 4, 8, 8> owner(channel);
        (void)channel.begin_session();
        owner.poll(1);
        const auto request = owner.snapshot_request();
        const std::array<specialbot::Level, 1> bids{{{100, 4}}};
        const std::array<specialbot::Level, 1> asks{{{102, 4}}};
        valid = request && owner.accept_snapshot(*request, 0, bids, asks,
                        specialbot::CoverageKind::top_prefix,
                        specialbot::CoverageKind::top_prefix, 1, 1);
        for (std::uint64_t i = 1; i <= 10000; ++i) {
            specialbot::DepthEvent<4> event{};
            event.first_sequence = event.last_sequence = i;
            event.receive_time_ns = i + 1;
            event.count = 1;
            event.updates[0] = {specialbot::Side::bid, 100, static_cast<std::int64_t>(i)};
            valid = channel.try_publish(event) && valid;
            const auto quote = owner.quotes(i + 1);
            valid = quote && quote->sequence == i && valid;
        }
        channel.disconnect();
        valid = !owner.quotes(10002) && valid;
    }
    REQUIRE(valid);
    REQUIRE(allocations == 0);
}
