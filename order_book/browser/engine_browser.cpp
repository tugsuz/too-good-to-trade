// The engine behind a few plain functions, for a web page and for node.
//
// Build (the compiler comes with the Python package ziglang):
//   python3 -m ziglang c++ -target wasm32-wasi -std=c++17 -O3 -s -mexec-model=reactor \
//       -I ../src engine_browser.cpp -o engine.wasm
//
// The caller copies messages into the memory that reserve() gives. Each message has its two length
// bytes in front, as in the file of a day. Then it calls start() once and feed() as often as it likes.
#include <cstdlib>
#include <string>

#include "engine.hpp"

#define EXPORT(name) __attribute__((export_name(#name)))

static Engine* engine = nullptr;

extern "C" {

EXPORT(reserve) uint8_t* reserve(size_t n) { return static_cast<uint8_t*>(std::malloc(n)); }

// A page should not ask for the memory of a real day, where millions of orders are live at once.
// So the order store starts small here. It doubles when it is half full, as everywhere.
constexpr unsigned ORDER_SLOTS_LOG2 = 16;

// A new day without output files. This is what the page uses.
EXPORT(start) void start() {
    Options options;
    options.order_slots_log2 = ORDER_SLOTS_LOG2;
    delete engine;
    engine = new Engine(options);
}

// A new day that writes the output files of the chosen symbols, as the command line program does.
// prefix and symbols end with a zero byte. The symbols are separated by commas. Snapshots are
// taken at `count` times, from `first` on and `step` apart, in nanoseconds since midnight. Every message
// of the chosen symbols from `trace_from` up to `trace_to` goes into the trace file.
// Only the test in node uses this function.
EXPORT(start_with_files) void start_with_files(const char* prefix, const char* symbols, double first, double step, int count,
                                               double trace_from, double trace_to) {
    Options options;
    options.out = prefix;
    options.order_slots_log2 = ORDER_SLOTS_LOG2;
    options.trace_from = static_cast<uint64_t>(trace_from);
    options.trace_to = static_cast<uint64_t>(trace_to);
    const std::string list = symbols;
    for (size_t from = 0; from <= list.size();) {
        size_t to = list.find(',', from);
        if (to == std::string::npos) to = list.size();
        if (to > from) options.symbols.push_back(list.substr(from, to - from));
        from = to + 1;
    }
    for (int i = 0; i < count; ++i) options.snapshot_times.push_back(static_cast<uint64_t>(first + i * step));
    delete engine;
    engine = new Engine(options);
}

// Takes all complete messages of a block, in batches as the command line program does.
// Returns how many messages it took.
EXPORT(feed) double feed(const uint8_t* p, size_t size) {
    constexpr size_t BATCH = 16;
    const uint8_t* messages[BATCH];
    uint16_t lengths[BATCH];
    size_t pos = 0;
    double total = 0;
    for (;;) {
        size_t n = 0;
        while (n < BATCH && size - pos >= 2) {
            const uint16_t length = itch::be16(p + pos);
            if (size - pos - 2 < length) break;
            messages[n] = p + pos + 2;
            lengths[n++] = length;
            pos += 2u + length;
        }
        if (n == 0) return total;
        for (size_t i = 0; i < n; ++i) engine->prefetch_order_and_book(messages[i], lengths[i]);
        for (size_t i = 0; i < n; ++i) engine->prefetch_levels(messages[i], lengths[i]);
        for (size_t i = 0; i < n; ++i) engine->on_message(messages[i], lengths[i]);
        total += static_cast<double>(n);
    }
}

// Call once after the last message of a day that writes files.
EXPORT(finish) void finish() { engine->finish(); }

// The counts and the results of the checks, by number. The names are in engine_names.js.
EXPORT(counter) double counter(int k) {
    const uint64_t values[] = {engine->messages,        engine->bad_length,           engine->time_went_back,
                               engine->unknown_order,   engine->duplicate_order,      engine->more_than_open,
                               engine->level_error,     engine->wrong_symbol,         engine->bad_side,
                               engine->size_too_large,  engine->crossed_while_trading, engine->crossed_while_halted,
                               engine->crossed_in_auction, engine->symbols_in_directory, engine->live_orders()};
    const int count = static_cast<int>(sizeof values / sizeof values[0]);
    return k >= 0 && k < count ? static_cast<double>(values[k]) : -1.0;
}

// How many messages of one type the engine has seen. type is the letter of the message, such as 'A'.
EXPORT(messages_of_type) double messages_of_type(int type) {
    return type >= 0 && type < 256 ? static_cast<double>(engine->count[type]) : -1.0;
}

// Writes the best `count` levels of one side of a book to `out`: for each level the price, the
// shares and the number of orders. side is 'B' or 'S'. Returns the number of levels written.
EXPORT(top_levels) int top_levels(int locate, int side, int count, double* out) {
    int n = 0;
    engine->book(static_cast<uint16_t>(locate)).for_each_level(static_cast<uint8_t>(side), [&](const Level& level) {
        if (n >= count) return false;
        out[3 * n] = static_cast<double>(level.price);
        out[3 * n + 1] = static_cast<double>(level.shares);
        out[3 * n + 2] = static_cast<double>(level.orders);
        ++n;
        return true;
    });
    return n;
}

// This build has no exceptions. A failed allocation or a file that cannot be written stops the program.
void* __cxa_allocate_exception(size_t) { std::abort(); }
void __cxa_throw(void*, void*, void (*)(void*)) { std::abort(); }

}  // extern "C"
