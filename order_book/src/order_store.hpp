// All live orders of the market, found by their order reference number.
//
// This is a hash table with open addressing and linear probing. The orders sit in one flat
// array, so a lookup usually touches one cache line. When an order is removed, the entries
// behind it move back by one place. So the table needs no markers for deleted entries, and
// lookups stay short during a whole day of adding and deleting.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <new>

#if defined(__linux__)
#include <sys/mman.h>
#endif

#include "types.hpp"

class OrderStore {
public:
    explicit OrderStore(unsigned log2_slots = 22) { reset(log2_slots); }
    ~OrderStore() { std::free(slots_); }
    OrderStore(const OrderStore&) = delete;
    OrderStore& operator=(const OrderStore&) = delete;

    // Returns the order with this reference number, or nullptr.
    // The pointer is valid until the next insert or erase.
    Order* find(uint64_t ref) {
        for (size_t i = home(ref);; i = (i + 1) & mask_) {
            Order& slot = slots_[i];
            if (!slot.used) return nullptr;
            if (slot.ref == ref) return &slot;
        }
    }

    // Adds an order. Returns false if the reference number is already in the table.
    bool insert(const Order& order) {
        if ((size_ + 1) * 2 > count_) grow();
        for (size_t i = home(order.ref);; i = (i + 1) & mask_) {
            Order& slot = slots_[i];
            if (!slot.used) {
                slot = order;
                slot.used = 1;
                if (++size_ > peak_) peak_ = size_;
                return true;
            }
            if (slot.ref == order.ref) return false;
        }
    }

    // Removes an order that find() returned.
    void erase(Order* order) {
        size_t hole = static_cast<size_t>(order - slots_);
        for (size_t j = (hole + 1) & mask_; slots_[j].used; j = (j + 1) & mask_) {
            // The entry at j may move into the hole if its home slot is not behind the hole.
            // Otherwise a later lookup would stop at the hole and miss it.
            const size_t from_home = (j - home(slots_[j].ref)) & mask_;
            const size_t from_hole = (j - hole) & mask_;
            if (from_home >= from_hole) {
                slots_[hole] = slots_[j];
                hole = j;
            }
        }
        slots_[hole].used = 0;
        --size_;
    }

    // Asks the processor to load the slot of this reference number ahead of time.
    void prefetch(uint64_t ref) const { __builtin_prefetch(slots_ + home(ref)); }

    size_t size() const { return size_; }
    size_t peak() const { return peak_; }
    size_t slots() const { return count_; }

private:
    // Reference numbers rise during the day, so nearby numbers must land far apart.
    // Multiplying by a large odd number and keeping the top bits does that.
    size_t home(uint64_t ref) const { return static_cast<size_t>((ref * 0x9E3779B97F4A7C15ull) >> shift_); }

    static Order* allocate(size_t count) {
        const size_t bytes = count * sizeof(Order);
        const size_t two_mb = static_cast<size_t>(1) << 21;
        void* memory = nullptr;
        // A large table starts on a 2 MB boundary, so that Linux can back it with huge pages.
        // Then a lookup rarely has to walk the page tables.
        if (posix_memalign(&memory, bytes >= two_mb ? two_mb : 64, bytes) != 0) throw std::bad_alloc();
#if defined(__linux__) && defined(MADV_HUGEPAGE)
        if (bytes >= two_mb) ::madvise(memory, bytes, MADV_HUGEPAGE);
#endif
        std::memset(memory, 0, bytes);
        return static_cast<Order*>(memory);
    }

    void reset(unsigned log2_slots) {
        count_ = static_cast<size_t>(1) << log2_slots;
        slots_ = allocate(count_);
        mask_ = count_ - 1;
        shift_ = 64 - log2_slots;
        log2_slots_ = log2_slots;
    }

    // Doubles the table when it is half full.
    void grow() {
        Order* old = slots_;
        const size_t old_count = count_;
        reset(log2_slots_ + 1);
        size_ = 0;
        for (size_t i = 0; i < old_count; ++i)
            if (old[i].used) insert(old[i]);
        std::free(old);
    }

    Order* slots_ = nullptr;
    size_t count_ = 0;
    size_t mask_ = 0;
    size_t size_ = 0;
    size_t peak_ = 0;
    unsigned shift_ = 0;
    unsigned log2_slots_ = 0;
};
