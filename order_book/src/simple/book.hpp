// The plain version of the book, built on std::map.
// It gives the same answers as the fast version. It is here for the speed comparison,
// and as a second, independent check of the results.
#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <map>

#include "../types.hpp"

class Book {
public:
    void add(uint8_t side, uint32_t price, uint32_t shares) {
        Level& level = side == 'B' ? bids_[price] : asks_[price];
        level.price = price;
        level.orders += 1;
        level.shares += shares;
    }

    bool remove(uint8_t side, uint32_t price, uint32_t shares, bool order_gone) {
        return side == 'B' ? remove_from(bids_, price, shares, order_gone)
                           : remove_from(asks_, price, shares, order_gone);
    }

    bool has_bid() const { return !bids_.empty(); }
    bool has_ask() const { return !asks_.empty(); }
    const Level& best_bid() const { return bids_.begin()->second; }
    const Level& best_ask() const { return asks_.begin()->second; }
    size_t levels(uint8_t side) const { return side == 'B' ? bids_.size() : asks_.size(); }
    void prefetch_best() const {}  // the plain version does not load anything ahead of time

    // Calls f for each level of one side, from the best price outward, until f returns false.
    template <class F>
    void for_each_level(uint8_t side, F f) const {
        if (side == 'B') {
            for (const auto& entry : bids_)
                if (!f(entry.second)) return;
        } else {
            for (const auto& entry : asks_)
                if (!f(entry.second)) return;
        }
    }

private:
    template <class Map>
    static bool remove_from(Map& levels, uint32_t price, uint32_t shares, bool order_gone) {
        auto it = levels.find(price);
        if (it == levels.end() || it->second.shares < shares) return false;
        it->second.shares -= shares;
        if (order_gone && it->second.orders > 0) it->second.orders -= 1;
        if (it->second.shares == 0) levels.erase(it);
        return true;
    }

    std::map<uint32_t, Level, std::greater<uint32_t>> bids_;  // the highest bid comes first
    std::map<uint32_t, Level> asks_;                          // the lowest ask comes first
};
