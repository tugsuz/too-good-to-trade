// The parts of the Nasdaq TotalView-ITCH 5.0 feed that the engine needs.
//
// In the file layout of the feed, each message has two bytes of length in front.
// Every message starts with the same eleven bytes:
//   type (1), stock locate (2), tracking number (2), time stamp (6).
// The stock locate is the number of the symbol on that day.
// The time stamp is in nanoseconds since midnight, Eastern time.
// All numbers are big-endian. Prices are whole numbers of 1/10000 of a dollar.
#pragma once

#include <cstdint>
#include <cstring>

namespace itch {

inline uint16_t be16(const uint8_t* p) {
    uint16_t v;
    std::memcpy(&v, p, 2);
    return __builtin_bswap16(v);
}

inline uint32_t be32(const uint8_t* p) {
    uint32_t v;
    std::memcpy(&v, p, 4);
    return __builtin_bswap32(v);
}

inline uint64_t be64(const uint8_t* p) {
    uint64_t v;
    std::memcpy(&v, p, 8);
    return __builtin_bswap64(v);
}

// Time stamps have six bytes.
inline uint64_t be48(const uint8_t* p) {
    return (static_cast<uint64_t>(be16(p)) << 32) | be32(p + 2);
}

inline uint16_t locate(const uint8_t* message) { return be16(message + 1); }
inline uint64_t timestamp(const uint8_t* message) { return be48(message + 5); }

// A short name for each message type, for the summary. Empty if the type is not known.
inline const char* name(uint8_t type) {
    switch (type) {
        case 'S': return "system_event";
        case 'R': return "stock_directory";
        case 'H': return "trading_action";
        case 'Y': return "short_sale_restriction";
        case 'L': return "participant_position";
        case 'V': return "circuit_breaker_levels";
        case 'W': return "circuit_breaker_status";
        case 'K': return "ipo_quoting_period";
        case 'J': return "auction_collar";
        case 'h': return "operational_halt";
        case 'A': return "add_order";
        case 'F': return "add_order_with_participant";
        case 'E': return "order_executed";
        case 'C': return "order_executed_with_price";
        case 'X': return "order_cancel";
        case 'D': return "order_delete";
        case 'U': return "order_replace";
        case 'P': return "trade_against_hidden_order";
        case 'Q': return "cross_trade";
        case 'B': return "broken_trade";
        case 'I': return "order_imbalance";
        case 'N': return "retail_interest";
        case 'O': return "direct_listing_price";
        default: return "";
    }
}

}  // namespace itch
