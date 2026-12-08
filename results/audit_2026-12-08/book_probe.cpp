#include "specialbot/l2_book.hpp"
#include "specialbot/spsc_ring.hpp"
#include <array>
#include <cstdio>

int main() {
    using namespace specialbot;
    L2Book<4> book;
    const std::array bids{Level{100, 1}};
    const std::array asks{Level{102, 1}};
    auto snapshot_status = book.load_snapshot(100, bids, asks);
    DepthEvent<1> current{};
    current.first_sequence = current.last_sequence = 101;
    current.count = 1;
    current.updates[0] = {Side::bid, 100, 9};
    const auto apply_status = book.apply(current);
    const auto before = book.last_sequence();
    snapshot_status = book.load_snapshot(90, bids, asks);
    std::printf("late_snapshot: before_sequence=%llu after_sequence=%llu synchronized=%d qty=%lld snapshot_status=%u apply_status=%u\n",
        static_cast<unsigned long long>(before), static_cast<unsigned long long>(book.last_sequence()),
        static_cast<int>(book.synchronized()), static_cast<long long>(book.best_bid()->quantity),
        static_cast<unsigned>(snapshot_status), static_cast<unsigned>(apply_status));

    SpscRing<DepthEvent<1>, 1> queue;
    DepthEvent<1> final{};
    final.first_sequence = final.last_sequence = 91;
    final.count = 1;
    final.updates[0] = {Side::bid, 100, 2};
    const auto first_queued = queue.try_push(final);
    final.first_sequence = final.last_sequence = 92;
    final.updates[0].quantity = 3;
    const auto final_queued = queue.try_push(final);
    DepthEvent<1> delivered{};
    const auto delivered_ok = queue.try_pop(delivered);
    const auto delivered_status = book.apply(delivered);
    std::printf("last_drop: first_queued=%d final_queued=%d delivered=%d status=%u sequence=%llu synchronized=%d qty=%lld\n",
        static_cast<int>(first_queued), static_cast<int>(final_queued), static_cast<int>(delivered_ok),
        static_cast<unsigned>(delivered_status), static_cast<unsigned long long>(book.last_sequence()),
        static_cast<int>(book.synchronized()), static_cast<long long>(book.best_bid()->quantity));

    DepthEvent<1> delayed{};
    delayed.first_sequence = delayed.last_sequence = 92;
    delayed.receive_time_ns = 0;
    delayed.count = 1;
    delayed.updates[0] = {Side::bid, 100, 4};
    const auto delayed_status = book.apply(delayed);
    std::printf("unvalidated_timestamp: receive_time_ns=0 status=%u synchronized=%d qty=%lld\n",
        static_cast<unsigned>(delayed_status), static_cast<int>(book.synchronized()),
        static_cast<long long>(book.best_bid()->quantity));
}
