// The plain version of the order store, built on std::unordered_map.
// It gives the same answers as the fast version. It is here for the speed comparison,
// and as a second, independent check of the results.
#pragma once

#include <cstddef>
#include <cstdint>
#include <unordered_map>

#include "../types.hpp"

class OrderStore {
public:
    explicit OrderStore(unsigned = 0) {}

    Order* find(uint64_t ref) {
        auto it = orders_.find(ref);
        return it == orders_.end() ? nullptr : &it->second;
    }

    bool insert(const Order& order) {
        const bool added = orders_.emplace(order.ref, order).second;
        if (orders_.size() > peak_) peak_ = orders_.size();
        return added;
    }

    void erase(Order* order) { orders_.erase(order->ref); }
    void prefetch(uint64_t) const {}  // the plain version does not load anything ahead of time

    size_t size() const { return orders_.size(); }
    size_t peak() const { return peak_; }
    size_t slots() const { return orders_.bucket_count(); }

private:
    std::unordered_map<uint64_t, Order> orders_;
    size_t peak_ = 0;
};
