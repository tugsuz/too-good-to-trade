// The book of one symbol: for each side, the price levels and the shares at each level.
//
// Each side is a vector of levels, sorted so that the best price is the last element.
// Most orders arrive and leave near the best price. So most changes touch only the end of
// the vector. That is cheap, and the end of the vector stays in the processor cache.
#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "types.hpp"

class Book {
public:
    // Adds one order with these shares at a price. side is 'B' for a bid and 'S' for an ask.
    void add(uint8_t side, uint32_t price, uint32_t shares) {
        const bool bid = side == 'B';
        std::vector<Level>& levels = bid ? bids_ : asks_;
        const size_t i = position(levels, bid, price);
        if (i > 0 && levels[i - 1].price == price) {
            levels[i - 1].shares += shares;
            levels[i - 1].orders += 1;
        } else {
            levels.insert(levels.begin() + static_cast<std::ptrdiff_t>(i), Level{price, 1, shares});
        }
    }

    // Takes shares away from a level. order_gone says that an order leaves the level with them.
    // An empty level is removed. Returns false if the level is not there or holds fewer shares.
    bool remove(uint8_t side, uint32_t price, uint32_t shares, bool order_gone) {
        const bool bid = side == 'B';
        std::vector<Level>& levels = bid ? bids_ : asks_;
        const size_t i = position(levels, bid, price);
        if (i == 0 || levels[i - 1].price != price || levels[i - 1].shares < shares) return false;
        Level& level = levels[i - 1];
        level.shares -= shares;
        if (order_gone && level.orders > 0) level.orders -= 1;
        if (level.shares == 0) levels.erase(levels.begin() + static_cast<std::ptrdiff_t>(i - 1));
        return true;
    }

    bool has_bid() const { return !bids_.empty(); }
    bool has_ask() const { return !asks_.empty(); }
    const Level& best_bid() const { return bids_.back(); }
    const Level& best_ask() const { return asks_.back(); }
    size_t levels(uint8_t side) const { return side == 'B' ? bids_.size() : asks_.size(); }

    // Asks the processor to load the best levels of both sides ahead of time.
    void prefetch_best() const {
        if (!bids_.empty()) __builtin_prefetch(&bids_.back());
        if (!asks_.empty()) __builtin_prefetch(&asks_.back());
    }

    // Calls f for each level of one side, from the best price outward, until f returns false.
    template <class F>
    void for_each_level(uint8_t side, F f) const {
        const std::vector<Level>& levels = side == 'B' ? bids_ : asks_;
        for (size_t i = levels.size(); i > 0; --i)
            if (!f(levels[i - 1])) return;
    }

private:
    // Returns how many levels stand at this price or at a worse one.
    // If the price has a level, it is the last of these.
    static size_t position(const std::vector<Level>& levels, bool bid, uint32_t price) {
        size_t i = levels.size();
        // First look at the eight best levels, one by one.
        for (int step = 0; step < 8 && i > 0; ++step, --i) {
            const uint32_t p = levels[i - 1].price;
            if (bid ? p <= price : p >= price) return i;
        }
        // The price is further away. Jump back from the best price in doubling steps, so that the
        // search stays near the end of the vector as long as it can. Then halve inside the last jump.
        // At every moment: all levels from `high` on are better than the price, and the answer is at least `low`.
        size_t low = 0, high = i, step = 8;
        while (high > low) {
            const size_t probe = high - low > step ? high - step : low;
            const uint32_t p = levels[probe].price;
            if (bid ? p > price : p < price) {
                high = probe;
                step *= 2;
            } else {
                low = probe + 1;
                break;
            }
        }
        while (low < high) {
            const size_t middle = low + (high - low) / 2;
            const uint32_t p = levels[middle].price;
            if (bid ? p > price : p < price) high = middle;
            else low = middle + 1;
        }
        return low;
    }

    std::vector<Level> bids_;  // rising prices: the highest bid is last
    std::vector<Level> asks_;  // falling prices: the lowest ask is last
};
