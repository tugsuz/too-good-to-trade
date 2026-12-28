// The names of the numbers that counter() of engine_browser.cpp gives, in its order.
// The first is a count. From "bad_length" to "crossed_while_trading" they are checks: each should be 0.
"use strict";

const ENGINE_COUNTERS = ["messages", "bad_length", "time_went_back", "unknown_order", "duplicate_order", "more_than_open",
  "level_error", "wrong_symbol", "bad_side", "size_too_large_for_record", "crossed_while_trading", "crossed_while_halted",
  "crossed_in_auction", "symbols_in_directory", "live_orders"];
const ENGINE_CHECKS = ENGINE_COUNTERS.slice(1, 11);

if (typeof module !== "undefined") module.exports = { ENGINE_COUNTERS, ENGINE_CHECKS };
