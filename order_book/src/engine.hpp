// The engine: it takes the messages of one day in order and rebuilds the book of every symbol.
//
// For a list of chosen symbols it also writes output files:
//   quotes      one row whenever the best bid, the best ask or the size at one of them has changed
//   executions  one row for each execution of a resting order, with the age of that order
//   activity    counts for each second: new orders, cancels, replaces, executions, shares traded
//   trace       every message inside a short time window, for work at the scale of milliseconds
//   snapshots   the price levels of both sides at given times
//
// While it runs, the engine checks rules that must hold in a correct book. It counts every
// break of a rule and reports the counts at the end.
#pragma once

#include <algorithm>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "itch.hpp"
#include "types.hpp"

// SIMPLE_CONTAINERS swaps in the plain versions of both containers.
// SIMPLE_BOOK or SIMPLE_STORE swaps in only one of them, to time each part by itself.
#if defined(SIMPLE_CONTAINERS) || defined(SIMPLE_BOOK)
#include "simple/book.hpp"
#else
#include "book.hpp"
#endif
#if defined(SIMPLE_CONTAINERS) || defined(SIMPLE_STORE)
#include "simple/order_store.hpp"
#else
#include "order_store.hpp"
#endif

constexpr uint64_t NS_PER_SECOND = 1000000000ull;
constexpr uint64_t OPEN_TIME = (9 * 3600 + 30 * 60) * NS_PER_SECOND;  // 09:30, start of regular trading
constexpr uint64_t CLOSE_TIME = 16 * 3600 * NS_PER_SECOND;            // 16:00, end of regular trading

// The rows of the binary output files. Numbers are little-endian, as on x86 and ARM machines.
// Times are in nanoseconds since midnight. Prices are in 1/10000 of a dollar.

struct QuoteRecord {  // 32 bytes
    uint64_t time;
    uint32_t bid;       // best bid, 0 if the book has no bid
    uint32_t ask;       // best ask, 0 if the book has no ask
    uint32_t bid_size;  // shares at the best bid
    uint32_t ask_size;  // shares at the best ask
    uint16_t locate;
    uint8_t unused[6];
};

struct ExecutionRecord {  // 32 bytes
    uint64_t time;
    uint64_t age;       // time since the resting order took its place in the queue
    uint32_t price;     // price of the execution
    uint32_t shares;
    uint16_t locate;
    uint8_t side;       // side of the resting order: 'B' or 'S'
    uint8_t printable;  // 0 if the same trade is also reported inside a cross
    uint8_t type;       // 'E', or 'C' if the execution had a price of its own
    uint8_t unused[3];
};

struct ActivityRecord {  // 40 bytes, only for seconds in which the symbol had a message
    uint32_t second;     // seconds since midnight
    uint16_t locate;
    uint16_t unused;
    uint32_t adds;
    uint32_t cancels;    // full and partial cancels
    uint32_t replaces;
    uint32_t executions;
    uint64_t shares_shown;   // shares executed against shown orders, printable executions only
    uint64_t shares_hidden;  // shares traded against hidden orders
};

struct TraceRecord {  // 16 bytes
    uint64_t time;
    uint16_t locate;
    uint8_t type;  // message type
    uint8_t unused[5];
};

static_assert(sizeof(QuoteRecord) == 32 && sizeof(ExecutionRecord) == 32, "record layout");
static_assert(sizeof(ActivityRecord) == 40 && sizeof(TraceRecord) == 16, "record layout");

struct Options {
    std::string out;                       // start of the output file names. Empty: write no files.
    std::vector<std::string> symbols;      // the chosen symbols
    std::vector<uint64_t> snapshot_times;  // times at which the levels of the chosen symbols are written
    uint64_t snapshot_dollars = 6000000;   // a snapshot goes this many dollars deep into each side
    uint64_t trace_from = 0;               // the trace window: from this time ...
    uint64_t trace_to = 0;                 // ... up to this time, not included
    bool count_only = false;               // only count the messages, build no book
    unsigned order_slots_log2 = 22;        // the order store starts with 2^this slots and doubles when it is half full
};

class Engine {
public:
    explicit Engine(Options options)
        : opt_(std::move(options)), orders_(opt_.order_slots_log2), books_(65536), watch_of_(65536, -1), state_(65536, 0), crossed_at_(65536, 0) {
        std::sort(opt_.snapshot_times.begin(), opt_.snapshot_times.end());
        for (int t = 0; t < 256; ++t) {
            min_length[t] = 0xFFFF;
            max_length[t] = 0;
        }
        for (const std::string& symbol : opt_.symbols) {
            Watch w;
            w.symbol = symbol;
            watches_.push_back(w);
        }
        if (opt_.out.empty() || opt_.count_only || watches_.empty()) return;
        quotes_ = open(".quotes.bin");
        executions_ = open(".executions.bin");
        activity_ = open(".activity.bin");
        if (opt_.trace_to > opt_.trace_from) trace_ = open(".trace.bin");
        if (!opt_.snapshot_times.empty()) {
            snapshots_ = open(".snapshots.csv");
            std::fprintf(snapshots_, "time_ns,locate,symbol,side,level,price,shares,orders\n");
        }
    }

    ~Engine() { close_files(); }
    Engine(const Engine&) = delete;
    Engine& operator=(const Engine&) = delete;

    // Takes one message. The messages of a day must come in the order of the feed.
    void on_message(const uint8_t* m, uint16_t length) {
        ++messages;
        if (length == 0) {
            ++bad_length;
            return;
        }
        const uint8_t type = m[0];
        ++count[type];
        if (length < min_length[type]) min_length[type] = length;
        if (length > max_length[type]) max_length[type] = length;
        if (length < 11) {
            ++bad_length;
            return;
        }
        const uint64_t time = itch::timestamp(m);
        if (time < last_time_) ++time_went_back;
        last_time_ = time;
        if (opt_.count_only) return;
        switch (type) {
            case 'A':
            case 'F': on_add(m, length, type, time); break;
            case 'E':
            case 'C': on_execution(m, length, type, time); break;
            case 'X': on_cancel(m, length, time); break;
            case 'D': on_delete(m, length, time); break;
            case 'U': on_replace(m, length, time); break;
            case 'P': on_hidden_trade(m, length, time); break;
            case 'Q': on_cross(m, length, time); break;
            case 'R': on_directory(m, length); break;
            case 'H': on_trading_action(m, length); break;
            case 'S': on_system_event(m, length, time); break;
            default: break;
        }
    }

    // Loading ahead of time. Most of the engine's time goes into waiting for memory: the slot of an
    // order and the book of a symbol are rarely in the processor cache when their message arrives.
    // The caller therefore hands in a small batch of messages. First it calls prefetch_order_and_book()
    // for each of them, then prefetch_levels(), and only then on_message(). By the time a message is
    // handled, the memory that it needs is already on its way. The results do not change.
    void prefetch_order_and_book(const uint8_t* m, uint16_t length) const {
        if (length < 19 || opt_.count_only) return;
        switch (m[0]) {
            case 'U':
                if (length >= 27) orders_.prefetch(itch::be64(m + 19));  // the slot of the new order
                [[fallthrough]];
            case 'A':
            case 'F':
            case 'E':
            case 'C':
            case 'X':
            case 'D':
                orders_.prefetch(itch::be64(m + 11));
                __builtin_prefetch(&books_[itch::locate(m)]);
                break;
            default: break;
        }
    }

    void prefetch_levels(const uint8_t* m, uint16_t length) const {
        if (length < 19 || opt_.count_only) return;
        switch (m[0]) {
            case 'A':
            case 'F':
            case 'E':
            case 'C':
            case 'X':
            case 'D':
            case 'U': books_[itch::locate(m)].prefetch_best(); break;
            default: break;
        }
    }

    // Call once after the last message.
    void finish() {
        for (Watch& w : watches_) {
            if (!w.known) continue;
            // Snapshot times after the symbol's last message show the book as it stands at the end.
            while (w.next_snapshot < opt_.snapshot_times.size()) write_snapshot(w, opt_.snapshot_times[w.next_snapshot++]);
            if (w.activity_open) write(activity_, w.activity);
            w.activity_open = false;
        }
        close_files();
    }

    // The counts of the day and the results of the checks, as plain text.
    void print_summary(FILE* f, double seconds, uint64_t bytes, bool cut_short, long peak_memory_mb, long own_memory_mb) const {
#if defined(SIMPLE_CONTAINERS) || (defined(SIMPLE_BOOK) && defined(SIMPLE_STORE))
        const char* containers = "simple";
#elif defined(SIMPLE_BOOK)
        const char* containers = "simple_book_fast_store";
#elif defined(SIMPLE_STORE)
        const char* containers = "fast_book_simple_store";
#else
        const char* containers = "fast";
#endif
        std::fprintf(f, "input_bytes: %" PRIu64 "\n", bytes);
        std::fprintf(f, "input_cut_short: %d\n", cut_short ? 1 : 0);
        std::fprintf(f, "messages: %" PRIu64 "\n", messages);
        std::fprintf(f, "seconds: %.3f\n", seconds);
        std::fprintf(f, "messages_per_second: %.0f\n", seconds > 0 ? static_cast<double>(messages) / seconds : 0.0);
        std::fprintf(f, "mode: %s\n", opt_.count_only ? "count_only" : "book");
        std::fprintf(f, "containers: %s\n", containers);
        // The peak counts the pages of a mapped input file too. The second number leaves them out.
        std::fprintf(f, "peak_memory_mb: %ld\n", peak_memory_mb);
        if (own_memory_mb >= 0) std::fprintf(f, "memory_without_input_file_mb: %ld\n", own_memory_mb);
        std::fprintf(f, "symbols_in_directory: %" PRIu64 "\n", symbols_in_directory);
        std::fprintf(f, "peak_live_orders: %zu\n", orders_.peak());
        std::fprintf(f, "live_orders_at_end: %zu\n", orders_.size());
        std::fprintf(f, "order_table_slots: %zu\n", orders_.slots());
        std::fprintf(f, "\nchecks (every count should be 0)\n");
        std::fprintf(f, "bad_length: %" PRIu64 "\n", bad_length);
        std::fprintf(f, "time_went_back: %" PRIu64 "\n", time_went_back);
        std::fprintf(f, "unknown_order: %" PRIu64 "\n", unknown_order);
        std::fprintf(f, "duplicate_order: %" PRIu64 "\n", duplicate_order);
        std::fprintf(f, "more_than_open: %" PRIu64 "\n", more_than_open);
        std::fprintf(f, "level_error: %" PRIu64 "\n", level_error);
        std::fprintf(f, "wrong_symbol: %" PRIu64 "\n", wrong_symbol);
        std::fprintf(f, "bad_side: %" PRIu64 "\n", bad_side);
        std::fprintf(f, "size_too_large_for_record: %" PRIu64 "\n", size_too_large);
        uint64_t crossed_symbols = 0;
        for (uint32_t n : crossed_at_) crossed_symbols += n > 0;
        std::fprintf(f, "crossed_while_trading: %" PRIu64 "\n", crossed_while_trading);
        std::fprintf(f, "symbols_crossed_while_trading: %" PRIu64 "\n", crossed_symbols);
        std::fprintf(f, "\nnot an error: a book may be crossed while its symbol is halted, and while the executions of an auction are reported\n");
        std::fprintf(f, "crossed_while_halted: %" PRIu64 "\n", crossed_while_halted);
        std::fprintf(f, "crossed_in_auction: %" PRIu64 "\n", crossed_in_auction);
        std::fprintf(f, "halts_and_pauses: %" PRIu64 "\n", halts);
        if (crossed_symbols > 0) {
            std::fprintf(f, "\nsymbols with a crossed book while trading (symbol, number of messages after which it was crossed)\n");
            int shown = 0;
            for (size_t loc = 0; loc < crossed_at_.size() && shown < 20; ++loc) {
                if (crossed_at_[loc] == 0) continue;
                std::fprintf(f, "%s %u\n", name_of(loc).c_str(), crossed_at_[loc]);
                ++shown;
            }
        }
        std::fprintf(f, "\nmessages by type (type, name, count, shortest and longest length)\n");
        for (int t = 0; t < 256; ++t)
            if (count[t] > 0)
                std::fprintf(f, "%c %s %" PRIu64 " %u %u\n", t, itch::name(static_cast<uint8_t>(t)), count[t], min_length[t], max_length[t]);
        std::fprintf(f, "\nsystem events (code, time in nanoseconds since midnight)\n");
        for (const auto& event : system_events_) std::fprintf(f, "%c %" PRIu64 "\n", event.first, event.second);
        if (!watches_.empty() && !opt_.count_only) {
            std::fprintf(f, "\nchosen symbols (symbol, locate, messages, quote rows, executions, unknown orders)\n");
            for (const Watch& w : watches_) {
                if (!w.known) {
                    std::fprintf(f, "%s not_in_directory\n", w.symbol.c_str());
                    continue;
                }
                std::fprintf(f, "%s %u %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n", w.symbol.c_str(), w.locate, w.messages, w.quotes,
                             w.executions, w.unknown_orders);
            }
            std::fprintf(f, "\ncross trades of the chosen symbols (symbol, time, type, shares, price)\n");
            for (const Watch& w : watches_)
                for (const CrossTrade& c : w.crosses)
                    std::fprintf(f, "%s %" PRIu64 " %c %" PRIu64 " %u\n", w.symbol.c_str(), c.time, c.type, c.shares, c.price);
        }
    }

    // Read access for tests.
    const Book& book(uint16_t locate) const { return books_[locate]; }
    size_t live_orders() const { return orders_.size(); }
    // True if an output file could not be written to its end, for example on a full disk. Final after finish().
    bool write_failed() const { return write_failed_; }

    // Counts of the day. Public, so that tests and the summary can read them.
    uint64_t messages = 0;
    uint64_t count[256] = {};
    uint16_t min_length[256];
    uint16_t max_length[256];
    uint64_t symbols_in_directory = 0;
    uint64_t halts = 0;

    // Results of the checks.
    uint64_t bad_length = 0;        // a message is shorter or longer than its type allows
    uint64_t time_went_back = 0;    // a message is older than the one before it
    uint64_t unknown_order = 0;     // an execution, cancel, delete or replace names an order that is not live
    uint64_t duplicate_order = 0;   // a new order uses a reference number that is still live
    uint64_t more_than_open = 0;    // an execution or cancel takes more shares than the order has
    uint64_t level_error = 0;       // the level of an order is missing or holds too few shares
    uint64_t wrong_symbol = 0;      // a message names another symbol than the order it refers to
    uint64_t bad_side = 0;          // a new order is neither a buy nor a sell
    uint64_t size_too_large = 0;    // a size at the best price does not fit into a quote row
    uint64_t crossed_while_trading = 0;  // after a message in regular hours, the best bid is at or above the best ask
    uint64_t crossed_while_halted = 0;   // the same, while the symbol is halted or paused: not an error
    uint64_t crossed_in_auction = 0;     // the same, after an execution that belongs to an auction: not an error

private:
    struct CrossTrade {
        uint64_t time;
        uint64_t shares;
        uint32_t price;
        char type;
    };

    // What the engine keeps for each chosen symbol.
    struct Watch {
        std::string symbol;
        uint16_t locate = 0;
        bool known = false;         // the symbol is in the stock directory of the day
        bool seeded = false;        // the first quote row of the day is written
        QuoteRecord last{};         // the last quote row that was written
        size_t next_snapshot = 0;
        ActivityRecord activity{};  // the counts of the current second
        bool activity_open = false;
        uint64_t messages = 0;
        uint64_t quotes = 0;
        uint64_t executions = 0;
        uint64_t unknown_orders = 0;
        std::vector<CrossTrade> crosses;
    };

    void on_add(const uint8_t* m, uint16_t length, uint8_t type, uint64_t time) {
        if (length != (type == 'A' ? 36 : 40)) {
            ++bad_length;
            return;
        }
        const uint16_t loc = itch::locate(m);
        Watch* w = watch(loc);
        if (w) before(*w, time, type);
        const Order order{itch::be64(m + 11), time, itch::be32(m + 32), itch::be32(m + 20), loc, m[19], 1};
        if (order.side != 'B' && order.side != 'S') {
            ++bad_side;
            return;
        }
        if (!orders_.insert(order)) {
            ++duplicate_order;
            return;
        }
        books_[loc].add(order.side, order.price, order.shares);
        if (w) {
            activity(*w, time).adds += 1;
            after(*w, time);
        }
        check_crossed(loc, time);
    }

    void on_execution(const uint8_t* m, uint16_t length, uint8_t type, uint64_t time) {
        if (length != (type == 'E' ? 31 : 36)) {
            ++bad_length;
            return;
        }
        const uint16_t loc = itch::locate(m);
        Watch* w = watch(loc);
        if (w) before(*w, time, type);
        Order* order = orders_.find(itch::be64(m + 11));
        if (!order) {
            unknown(w);
            return;
        }
        const uint32_t shares = itch::be32(m + 19);
        // Message C gives the execution a price of its own. It can differ from the price at which
        // the order was shown, for example when the exchange had to show the order one tick away.
        const bool printable = type == 'E' || m[31] == 'Y';
        const uint32_t price = type == 'E' ? order->price : itch::be32(m + 32);
        const uint16_t book_loc = order->locate;
        if (book_loc != loc) ++wrong_symbol;
        if (w) {
            write(executions_, ExecutionRecord{time, time - order->time, price, shares, loc, order->side,
                                               static_cast<uint8_t>(printable ? 1 : 0), type, {}});
            ++w->executions;
            ActivityRecord& a = activity(*w, time);
            a.executions += 1;
            if (printable) a.shares_shown += shares;
        }
        reduce(order, shares);
        if (w) after(*w, time);
        check_crossed(book_loc, time, type == 'C' && !printable);
    }

    void on_cancel(const uint8_t* m, uint16_t length, uint64_t time) {
        if (length != 23) {
            ++bad_length;
            return;
        }
        const uint16_t loc = itch::locate(m);
        Watch* w = watch(loc);
        if (w) before(*w, time, 'X');
        Order* order = orders_.find(itch::be64(m + 11));
        if (!order) {
            unknown(w);
            return;
        }
        const uint16_t book_loc = order->locate;
        if (book_loc != loc) ++wrong_symbol;
        reduce(order, itch::be32(m + 19));
        if (w) {
            activity(*w, time).cancels += 1;
            after(*w, time);
        }
        check_crossed(book_loc, time);
    }

    void on_delete(const uint8_t* m, uint16_t length, uint64_t time) {
        if (length != 19) {
            ++bad_length;
            return;
        }
        const uint16_t loc = itch::locate(m);
        Watch* w = watch(loc);
        if (w) before(*w, time, 'D');
        Order* order = orders_.find(itch::be64(m + 11));
        if (!order) {
            unknown(w);
            return;
        }
        const uint16_t book_loc = order->locate;
        if (book_loc != loc) ++wrong_symbol;
        reduce(order, order->shares);
        if (w) {
            activity(*w, time).cancels += 1;
            after(*w, time);
        }
        check_crossed(book_loc, time);
    }

    void on_replace(const uint8_t* m, uint16_t length, uint64_t time) {
        if (length != 35) {
            ++bad_length;
            return;
        }
        const uint16_t loc = itch::locate(m);
        Watch* w = watch(loc);
        if (w) before(*w, time, 'U');
        Order* old_order = orders_.find(itch::be64(m + 11));
        if (!old_order) {
            unknown(w);
            return;
        }
        // The new order keeps the side and the symbol of the old one.
        // It gets a new reference number and goes to the back of the queue.
        Order order = *old_order;
        order.ref = itch::be64(m + 19);
        order.shares = itch::be32(m + 27);
        order.price = itch::be32(m + 31);
        order.time = time;
        if (order.locate != loc) ++wrong_symbol;
        reduce(old_order, old_order->shares);
        if (orders_.insert(order)) books_[order.locate].add(order.side, order.price, order.shares);
        else ++duplicate_order;
        if (w) {
            activity(*w, time).replaces += 1;
            after(*w, time);
        }
        check_crossed(order.locate, time);
    }

    // A trade against an order that the feed never showed. It does not change the book.
    void on_hidden_trade(const uint8_t* m, uint16_t length, uint64_t time) {
        if (length != 44) {
            ++bad_length;
            return;
        }
        Watch* w = watch(itch::locate(m));
        if (!w) return;
        before(*w, time, 'P');
        activity(*w, time).shares_hidden += itch::be32(m + 20);
    }

    // The total of an opening, closing or halt auction. It does not change the book.
    void on_cross(const uint8_t* m, uint16_t length, uint64_t time) {
        if (length != 40) {
            ++bad_length;
            return;
        }
        Watch* w = watch(itch::locate(m));
        if (!w) return;
        before(*w, time, 'Q');
        w->crosses.push_back(CrossTrade{time, itch::be64(m + 11), itch::be32(m + 27), static_cast<char>(m[39])});
    }

    void on_directory(const uint8_t* m, uint16_t length) {
        if (length != 39) {
            ++bad_length;
            return;
        }
        const uint16_t loc = itch::locate(m);
        std::string symbol(reinterpret_cast<const char*>(m + 11), 8);
        symbol.erase(symbol.find_last_not_of(' ') + 1);
        if (names_.size() <= loc) names_.resize(static_cast<size_t>(loc) + 1);
        names_[loc] = symbol;
        ++symbols_in_directory;
        for (size_t k = 0; k < watches_.size(); ++k) {
            if (watches_[k].symbol != symbol) continue;
            watches_[k].known = true;
            watches_[k].locate = loc;
            watch_of_[loc] = static_cast<int16_t>(k);
        }
    }

    void on_trading_action(const uint8_t* m, uint16_t length) {
        if (length != 25) {
            ++bad_length;
            return;
        }
        const uint8_t state = m[19];  // 'T' trading, 'H' halted, 'P' paused, 'Q' quotes only
        state_[itch::locate(m)] = state;
        if (state == 'H' || state == 'P') ++halts;
    }

    void on_system_event(const uint8_t* m, uint16_t length, uint64_t time) {
        if (length != 12) {
            ++bad_length;
            return;
        }
        system_events_.push_back({static_cast<char>(m[11]), time});
    }

    Watch* watch(uint16_t locate) {
        const int16_t k = watch_of_[locate];
        return k < 0 ? nullptr : &watches_[static_cast<size_t>(k)];
    }

    void unknown(Watch* w) {
        ++unknown_order;
        if (w) ++w->unknown_orders;
    }

    // Takes shares away from an order and from its level. Removes the order when nothing is left.
    void reduce(Order* order, uint32_t shares) {
        if (shares > order->shares) {
            ++more_than_open;
            shares = order->shares;
        }
        const bool gone = shares == order->shares;
        if (!books_[order->locate].remove(order->side, order->price, shares, gone)) ++level_error;
        if (gone) orders_.erase(order);
        else order->shares -= shares;
    }

    // Runs for a chosen symbol before a message changes its book.
    void before(Watch& w, uint64_t time, uint8_t type) {
        ++w.messages;
        if (!w.seeded && time >= OPEN_TIME) {
            // The first quote row of the day shows the book as it stands at 09:30.
            w.seeded = true;
            w.last = top(w.locate, OPEN_TIME);
            write(quotes_, w.last);
            ++w.quotes;
        }
        while (w.next_snapshot < opt_.snapshot_times.size() && time >= opt_.snapshot_times[w.next_snapshot])
            write_snapshot(w, opt_.snapshot_times[w.next_snapshot++]);
        if (trace_ && time >= opt_.trace_from && time < opt_.trace_to) write(trace_, TraceRecord{time, w.locate, type, {}});
    }

    // Runs for a chosen symbol after a message has changed its book.
    void after(Watch& w, uint64_t time) {
        if (time < OPEN_TIME || time > CLOSE_TIME) return;
        const QuoteRecord q = top(w.locate, time);
        if (q.bid == w.last.bid && q.ask == w.last.ask && q.bid_size == w.last.bid_size && q.ask_size == w.last.ask_size) return;
        write(quotes_, q);
        w.last = q;
        ++w.quotes;
    }

    QuoteRecord top(uint16_t locate, uint64_t time) {
        const Book& book = books_[locate];
        QuoteRecord q{};
        q.time = time;
        q.locate = locate;
        if (book.has_bid()) {
            q.bid = book.best_bid().price;
            q.bid_size = size_for_record(book.best_bid().shares);
        }
        if (book.has_ask()) {
            q.ask = book.best_ask().price;
            q.ask_size = size_for_record(book.best_ask().shares);
        }
        return q;
    }

    uint32_t size_for_record(uint64_t shares) {
        if (shares <= 0xFFFFFFFFull) return static_cast<uint32_t>(shares);
        ++size_too_large;
        return 0xFFFFFFFFu;
    }

    ActivityRecord& activity(Watch& w, uint64_t time) {
        const uint32_t second = static_cast<uint32_t>(time / NS_PER_SECOND);
        if (!w.activity_open || w.activity.second != second) {
            if (w.activity_open) write(activity_, w.activity);
            w.activity = ActivityRecord{};
            w.activity.second = second;
            w.activity.locate = w.locate;
            w.activity_open = true;
        }
        return w.activity;
    }

    // Writes the levels of both sides, from the best price outward, until their value reaches the limit.
    void write_snapshot(const Watch& w, uint64_t snapshot_time) {
        if (!snapshots_) return;
        const Book& book = books_[w.locate];
        const uint64_t limit = opt_.snapshot_dollars * 10000;  // value in 1/10000 of a dollar
        for (const uint8_t side : {static_cast<uint8_t>('B'), static_cast<uint8_t>('S')}) {
            uint64_t value = 0;
            int level_number = 0;
            book.for_each_level(side, [&](const Level& level) {
                std::fprintf(snapshots_, "%" PRIu64 ",%u,%s,%c,%d,%u,%" PRIu64 ",%u\n", snapshot_time, w.locate, w.symbol.c_str(), side,
                             level_number++, level.price, level.shares, level.orders);
                value += static_cast<uint64_t>(level.price) * level.shares;
                return value < limit;
            });
        }
    }

    // In regular hours the best bid of a trading symbol must be below its best ask.
    // Two cases are not errors.
    //   1. While a symbol is halted or paused, orders collect in its book, and they may cross.
    //   2. A halt or a pause ends with an auction. The feed first says that the symbol trades again.
    //      Only then it reports the executions of the auction, one order at a time, as executions
    //      that are not printable. Until the last of them the book still holds orders that are matched.
    void check_crossed(uint16_t locate, uint64_t time, bool auction_execution = false) {
        if (time <= OPEN_TIME || time >= CLOSE_TIME) return;
        const Book& book = books_[locate];
        if (!book.has_bid() || !book.has_ask() || book.best_bid().price < book.best_ask().price) return;
        const uint8_t state = state_[locate];
        if (state == 'H' || state == 'P' || state == 'Q') {
            ++crossed_while_halted;
        } else if (auction_execution) {
            ++crossed_in_auction;
        } else {
            ++crossed_while_trading;
            ++crossed_at_[locate];
        }
    }

    std::string name_of(size_t locate) const { return locate < names_.size() ? names_[locate] : std::string("?"); }

    FILE* open(const char* ending) {
        const std::string path = opt_.out + ending;
        FILE* f = std::fopen(path.c_str(), "wb");
        if (!f) throw std::runtime_error("cannot write " + path);
        std::setvbuf(f, nullptr, _IOFBF, 1 << 20);
        return f;
    }

    template <class Record>
    void write(FILE* f, const Record& record) {
        if (f && std::fwrite(&record, sizeof(Record), 1, f) != 1) write_failed_ = true;
    }

    void close_files() {
        for (FILE** f : {&quotes_, &executions_, &activity_, &trace_, &snapshots_}) {
            if (*f) {
                // The files are buffered, so an error can show only now, when the last bytes go out.
                const bool failed = std::ferror(*f) != 0;
                if (std::fclose(*f) != 0 || failed) write_failed_ = true;
            }
            *f = nullptr;
        }
    }

    Options opt_;
    OrderStore orders_;
    std::vector<Book> books_;         // one book for each stock locate
    std::vector<int16_t> watch_of_;   // for each stock locate: its place in watches_, or -1
    std::vector<uint8_t> state_;      // for each stock locate: the last trading state
    std::vector<uint32_t> crossed_at_;
    std::vector<std::string> names_;  // for each stock locate: the symbol
    std::vector<Watch> watches_;
    std::vector<std::pair<char, uint64_t>> system_events_;
    uint64_t last_time_ = 0;
    FILE* quotes_ = nullptr;
    FILE* executions_ = nullptr;
    FILE* activity_ = nullptr;
    FILE* trace_ = nullptr;
    FILE* snapshots_ = nullptr;
    bool write_failed_ = false;
};
