// The two small records that the order store and the book share.
#pragma once

#include <cstdint>

// One live order.
struct Order {
    uint64_t ref;     // order reference number, unique within a day
    uint64_t time;    // when the order took its place in the queue, in nanoseconds since midnight
    uint32_t price;   // in 1/10000 of a dollar
    uint32_t shares;  // shares that are still open
    uint16_t locate;  // number of the symbol on that day
    uint8_t side;     // 'B' for a buy order, 'S' for a sell order
    uint8_t used;     // set by the order store
};

// One price level of a book.
struct Level {
    uint32_t price = 0;   // in 1/10000 of a dollar
    uint32_t orders = 0;  // number of orders at this price
    uint64_t shares = 0;  // open shares at this price
};
