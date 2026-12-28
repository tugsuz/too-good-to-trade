// Tests on small made-up inputs. They need no market data.
//
// 1. The order store is compared with std::unordered_map over two million random steps.
// 2. The book is compared with a std::map over many random steps, for bids and for asks.
// 3. The engine gets a short made-up day, message by message, and every output row is checked against
//    the row that is written out here. Each rule that a message can break is broken at least once.
// 4. The input reader is checked on a small file and on a pipe, also when the input is cut in the middle.

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#include <unistd.h>

#include "../src/engine.hpp"
#include "../src/input.hpp"

#define CHECK(condition)                                                              \
    do {                                                                              \
        if (!(condition)) {                                                           \
            std::printf("FAILED at %s:%d: %s\n", __FILE__, __LINE__, #condition);     \
            std::exit(1);                                                             \
        }                                                                             \
    } while (0)

namespace {

void test_order_store() {
    OrderStore store(4);  // start with 16 slots, so that the table has to grow many times
    std::unordered_map<uint64_t, Order> model;
    std::vector<uint64_t> live;
    std::mt19937_64 rng(1);
    uint64_t next_ref = 1;
    for (int step = 0; step < 2000000; ++step) {
        const uint64_t r = rng();
        if (live.empty() || r % 100 < 55) {
            next_ref += 1 + (r >> 61);  // reference numbers rise, with small gaps
            const Order order{next_ref, r, static_cast<uint32_t>(r >> 8), static_cast<uint32_t>(r >> 40) | 1u,
                              static_cast<uint16_t>(r), static_cast<uint8_t>('B'), 1};
            CHECK(store.insert(order));
            CHECK(!store.insert(order));  // the same number a second time must be refused
            model[order.ref] = order;
            live.push_back(order.ref);
        } else {
            const size_t k = static_cast<size_t>((r >> 8) % live.size());
            const uint64_t ref = live[k];
            Order* found = store.find(ref);
            CHECK(found != nullptr);
            const Order& want = model[ref];
            CHECK(found->ref == ref && found->time == want.time && found->price == want.price);
            CHECK(found->shares == want.shares && found->locate == want.locate);
            store.erase(found);
            model.erase(ref);
            CHECK(store.find(ref) == nullptr);
            live[k] = live.back();
            live.pop_back();
        }
        CHECK(store.size() == model.size());
        if (step % 997 == 0) CHECK(store.find(next_ref + 1 + r % 1000) == nullptr);
    }
    for (const auto& entry : model) {
        Order* found = store.find(entry.first);
        CHECK(found != nullptr && found->shares == entry.second.shares && found->time == entry.second.time);
    }
    CHECK(store.peak() >= store.size());
}

void test_book(uint8_t side) {
    struct LiveOrder {
        uint32_t price, shares;
    };
    Book book;
    std::map<uint32_t, Level> model;  // price -> level
    std::vector<LiveOrder> live;
    std::mt19937_64 rng(side);
    for (int step = 0; step < 300000; ++step) {
        const uint64_t r = rng();
        if (live.empty() || r % 100 < 52) {
            // Most prices are near a centre that moves slowly. One in twelve is far away.
            const uint32_t centre = 100000 + static_cast<uint32_t>(step / 40);
            const uint32_t price = (r >> 8) % 12 == 0 ? 1 + static_cast<uint32_t>((r >> 16) % 300000)
                                                     : centre - 20 + static_cast<uint32_t>((r >> 16) % 41);
            const uint32_t shares = 1 + static_cast<uint32_t>((r >> 40) % 500);
            book.add(side, price, shares);
            Level& level = model[price];
            level.price = price;
            level.orders += 1;
            level.shares += shares;
            live.push_back({price, shares});
        } else {
            const size_t k = static_cast<size_t>((r >> 8) % live.size());
            LiveOrder& order = live[k];
            const bool all = (r >> 40) % 3 != 0 || order.shares == 1;
            const uint32_t shares = all ? order.shares : 1 + static_cast<uint32_t>((r >> 44) % (order.shares - 1));
            CHECK(book.remove(side, order.price, shares, all));
            Level& level = model[order.price];
            level.shares -= shares;
            if (all) level.orders -= 1;
            if (level.shares == 0) model.erase(order.price);
            if (all) {
                live[k] = live.back();
                live.pop_back();
            } else {
                order.shares -= shares;
            }
        }
        CHECK(book.levels(side) == model.size());
        if (!model.empty()) {
            const Level& got = side == 'B' ? book.best_bid() : book.best_ask();
            const Level& want = side == 'B' ? model.rbegin()->second : model.begin()->second;
            CHECK(got.price == want.price && got.shares == want.shares && got.orders == want.orders);
        }
        if (step % 5000 == 0) {
            // The whole side, from the best price outward.
            std::vector<Level> got;
            book.for_each_level(side, [&](const Level& level) {
                got.push_back(level);
                return true;
            });
            std::vector<Level> want;
            if (side == 'B')
                for (auto it = model.rbegin(); it != model.rend(); ++it) want.push_back(it->second);
            else
                for (const auto& entry : model) want.push_back(entry.second);
            CHECK(got.size() == want.size());
            for (size_t i = 0; i < got.size(); ++i)
                CHECK(got[i].price == want[i].price && got[i].shares == want[i].shares && got[i].orders == want[i].orders);
        }
    }
    CHECK(!book.remove(side, 0, 1, true));  // no level has the price 0
    CHECK(side == 'B' ? !book.has_ask() : !book.has_bid());
}

// Builds one message of the feed, field by field.
struct Message {
    std::vector<uint8_t> bytes;
    Message(char type, uint16_t locate, uint64_t time) {
        bytes.push_back(static_cast<uint8_t>(type));
        number(locate, 2).number(0, 2).number(time, 6);
    }
    Message& number(uint64_t value, int size) {
        for (int i = size - 1; i >= 0; --i) bytes.push_back(static_cast<uint8_t>(value >> (8 * i)));
        return *this;
    }
    Message& text(const std::string& s, size_t size) {
        for (size_t i = 0; i < size; ++i) bytes.push_back(i < s.size() ? static_cast<uint8_t>(s[i]) : static_cast<uint8_t>(' '));
        return *this;
    }
};

Message directory(uint16_t locate, const std::string& symbol) { return Message('R', locate, 0).text(symbol, 8).number(0, 8).number(0, 8).number(0, 4); }
Message action(uint16_t locate, const std::string& symbol, char state) { return Message('H', locate, 0).text(symbol, 8).number(static_cast<uint8_t>(state), 1).number(0, 5); }
Message add(uint16_t locate, uint64_t time, uint64_t ref, char side, uint32_t shares, uint32_t price) {
    return Message('A', locate, time).number(ref, 8).number(static_cast<uint8_t>(side), 1).number(shares, 4).text("TEST", 8).number(price, 4);
}
Message executed(uint16_t locate, uint64_t time, uint64_t ref, uint32_t shares) { return Message('E', locate, time).number(ref, 8).number(shares, 4).number(1, 8); }
Message executed_at(uint16_t locate, uint64_t time, uint64_t ref, uint32_t shares, char printable, uint32_t price) {
    return Message('C', locate, time).number(ref, 8).number(shares, 4).number(2, 8).number(static_cast<uint8_t>(printable), 1).number(price, 4);
}
Message cancel(uint16_t locate, uint64_t time, uint64_t ref, uint32_t shares) { return Message('X', locate, time).number(ref, 8).number(shares, 4); }
Message delete_order(uint16_t locate, uint64_t time, uint64_t ref) { return Message('D', locate, time).number(ref, 8); }
Message replace(uint16_t locate, uint64_t time, uint64_t old_ref, uint64_t new_ref, uint32_t shares, uint32_t price) {
    return Message('U', locate, time).number(old_ref, 8).number(new_ref, 8).number(shares, 4).number(price, 4);
}
Message hidden_trade(uint16_t locate, uint64_t time, uint32_t shares, uint32_t price) {
    return Message('P', locate, time).number(0, 8).number('B', 1).number(shares, 4).text("TEST", 8).number(price, 4).number(3, 8);
}
Message cross(uint16_t locate, uint64_t time, uint64_t shares, uint32_t price, char type) {
    return Message('Q', locate, time).number(shares, 8).text("TEST", 8).number(price, 4).number(4, 8).number(static_cast<uint8_t>(type), 1);
}

void feed(Engine& engine, const Message& m) { engine.on_message(m.bytes.data(), static_cast<uint16_t>(m.bytes.size())); }

template <class Record>
std::vector<Record> read_rows(const std::string& path) {
    std::vector<Record> rows;
    FILE* f = std::fopen(path.c_str(), "rb");
    CHECK(f != nullptr);
    Record row;
    while (std::fread(&row, sizeof(Record), 1, f) == 1) rows.push_back(row);
    std::fclose(f);
    return rows;
}

std::string read_text(const std::string& path) {
    std::ifstream in(path);
    std::stringstream text;
    text << in.rdbuf();
    return text.str();
}

bool same_quote(const QuoteRecord& q, uint64_t time, uint32_t bid, uint32_t ask, uint32_t bid_size, uint32_t ask_size) {
    return q.time == time && q.bid == bid && q.ask == ask && q.bid_size == bid_size && q.ask_size == ask_size && q.locate == 7;
}

// order_slots_log2 sets the first size of the order store. With a very small one the store has to
// grow several times during the day, and every output row must stay the same.
void test_engine(unsigned order_slots_log2) {
    const std::string prefix = "/tmp/itch_engine_test_" + std::to_string(getpid());
    const uint64_t before_open = 9 * 3600 * NS_PER_SECOND;  // 09:00
    const uint64_t open = OPEN_TIME;
    const uint64_t after_close = CLOSE_TIME + NS_PER_SECOND;
    const uint64_t evening = 17 * 3600 * NS_PER_SECOND;

    Options options;
    options.out = prefix;
    options.symbols = {"TEST", "NONE"};
    options.snapshot_times = {evening, open + 5};  // not sorted on purpose
    options.trace_from = open;
    options.trace_to = open + 45;
    options.order_slots_log2 = order_slots_log2;
    Engine engine(options);

    feed(engine, directory(7, "TEST"));
    feed(engine, directory(9, "XBK"));
    feed(engine, directory(11, "HLT"));
    feed(engine, action(7, "TEST", 'T'));
    feed(engine, action(9, "XBK", 'T'));
    feed(engine, action(11, "HLT", 'H'));

    // Before the open: a bid of 100 shares at 10.00 and an ask of 200 shares at 10.02.
    feed(engine, add(7, before_open, 1, 'B', 100, 100000));
    feed(engine, add(7, before_open + NS_PER_SECOND, 2, 'S', 200, 100200));
    // After the open: a better bid, then an execution, a partial cancel and a replace of that bid.
    feed(engine, add(7, open + 1, 3, 'B', 50, 100100));
    feed(engine, executed(7, open + 10, 3, 20));
    feed(engine, cancel(7, open + 20, 3, 10));
    feed(engine, replace(7, open + 30, 3, 4, 40, 100000));
    // An execution of the ask at a price of its own, reported as not printable.
    feed(engine, executed_at(7, open + 40, 2, 100, 'N', 100300));
    // An execution of an order that does not exist.
    feed(engine, executed(7, open + 50, 999, 10));
    feed(engine, hidden_trade(7, open + 60, 300, 100100));
    feed(engine, delete_order(7,open + 70, 2));
    feed(engine, cross(7, CLOSE_TIME + 500, 5000, 100050, 'C'));
    feed(engine, add(7, after_close, 5, 'S', 10, 100500));

    // A second symbol whose bid is above its ask while it trades, and a third one that is halted.
    feed(engine, add(9, after_close - 2 * NS_PER_SECOND, 20, 'S', 10, 200000));
    CHECK(engine.time_went_back == 1);  // this message is older than the one before it
    feed(engine, add(9, after_close - 2 * NS_PER_SECOND, 21, 'B', 10, 200500));
    feed(engine, add(11, after_close - 2 * NS_PER_SECOND, 30, 'S', 10, 300000));
    feed(engine, add(11, after_close - 2 * NS_PER_SECOND, 31, 'B', 10, 300000));
    // A message that is too short for its type, and a second order with a number that is still live.
    feed(engine, Message('D', 7, after_close));
    feed(engine, add(7, after_close, 5, 'S', 10, 100500));
    engine.finish();
    CHECK(!engine.write_failed());

    CHECK(engine.messages == 24);
    CHECK(engine.count['A'] == 9 && engine.count['E'] == 2 && engine.count['C'] == 1 && engine.count['R'] == 3);
    CHECK(engine.unknown_order == 1 && engine.bad_length == 1 && engine.duplicate_order == 1);
    CHECK(engine.more_than_open == 0 && engine.level_error == 0 && engine.wrong_symbol == 0 && engine.bad_side == 0);
    CHECK(engine.crossed_while_trading == 1 && engine.crossed_while_halted == 1);
    CHECK(engine.symbols_in_directory == 3 && engine.halts == 1);
    CHECK(engine.live_orders() == 7);  // orders 1, 4 and 5 of TEST, and two each of the other symbols
    CHECK(engine.book(7).best_bid().price == 100000 && engine.book(7).best_bid().shares == 140 && engine.book(7).best_bid().orders == 2);
    CHECK(engine.book(7).best_ask().price == 100500 && engine.book(7).levels('S') == 1);

    const std::vector<QuoteRecord> quotes = read_rows<QuoteRecord>(prefix + ".quotes.bin");
    CHECK(quotes.size() == 7);
    CHECK(same_quote(quotes[0], open, 100000, 100200, 100, 200));      // the book at 09:30
    CHECK(same_quote(quotes[1], open + 1, 100100, 100200, 50, 200));   // the better bid
    CHECK(same_quote(quotes[2], open + 10, 100100, 100200, 30, 200));  // 20 shares executed
    CHECK(same_quote(quotes[3], open + 20, 100100, 100200, 20, 200));  // 10 shares cancelled
    CHECK(same_quote(quotes[4], open + 30, 100000, 100200, 140, 200)); // replaced to 10.00, joins the 100 shares there
    CHECK(same_quote(quotes[5], open + 40, 100000, 100200, 140, 100)); // 100 shares of the ask executed
    CHECK(same_quote(quotes[6], open + 70, 100000, 0, 140, 0));        // the ask is deleted, no ask is left

    const std::vector<ExecutionRecord> executions = read_rows<ExecutionRecord>(prefix + ".executions.bin");
    CHECK(executions.size() == 2);
    CHECK(executions[0].time == open + 10 && executions[0].age == 9 && executions[0].price == 100100 && executions[0].shares == 20);
    CHECK(executions[0].side == 'B' && executions[0].printable == 1 && executions[0].type == 'E' && executions[0].locate == 7);
    CHECK(executions[1].time == open + 40 && executions[1].age == open + 40 - (before_open + NS_PER_SECOND));
    CHECK(executions[1].price == 100300 && executions[1].shares == 100 && executions[1].side == 'S');
    CHECK(executions[1].printable == 0 && executions[1].type == 'C');

    const std::vector<ActivityRecord> activity = read_rows<ActivityRecord>(prefix + ".activity.bin");
    CHECK(activity.size() == 4);
    CHECK(activity[0].second == 9 * 3600 && activity[0].adds == 1 && activity[1].second == 9 * 3600 + 1 && activity[1].adds == 1);
    const ActivityRecord& a = activity[2];
    CHECK(a.second == 9 * 3600 + 30 * 60 && a.locate == 7 && a.adds == 1 && a.cancels == 2 && a.replaces == 1 && a.executions == 2);
    CHECK(a.shares_shown == 20 && a.shares_hidden == 300);
    CHECK(activity[3].second == 16 * 3600 + 1 && activity[3].adds == 1);

    // The trace window holds the messages from 09:30:00 up to 45 nanoseconds later.
    const std::vector<TraceRecord> trace = read_rows<TraceRecord>(prefix + ".trace.bin");
    CHECK(trace.size() == 5);
    const char want_types[5] = {'A', 'E', 'X', 'U', 'C'};
    for (size_t i = 0; i < 5; ++i) CHECK(trace[i].type == want_types[i] && trace[i].locate == 7);

    const std::string want_snapshots =
        "time_ns,locate,symbol,side,level,price,shares,orders\n"
        "34200000000005,7,TEST,B,0,100100,50,1\n"
        "34200000000005,7,TEST,B,1,100000,100,1\n"
        "34200000000005,7,TEST,S,0,100200,200,1\n"
        "61200000000000,7,TEST,B,0,100000,140,2\n"
        "61200000000000,7,TEST,S,0,100500,10,1\n";
    CHECK(read_text(prefix + ".snapshots.csv") == want_snapshots);

    for (const char* ending : {".quotes.bin", ".executions.bin", ".activity.bin", ".trace.bin", ".snapshots.csv"})
        std::remove((prefix + ending).c_str());
}

// A pause that ends with an auction. During the pause two bids and two asks collect in the book, and they cross.
// Then the feed says that the symbol trades again, and only after that it reports the executions of the auction,
// one order at a time. Until the last of them the book still holds orders that are matched. That is not an error.
// A new order that crosses the book of a trading symbol is one.
void test_reopening() {
    Engine engine(Options{});  // no output files
    const uint64_t noon = 12 * 3600 * NS_PER_SECOND;
    feed(engine, directory(7, "TEST"));
    feed(engine, action(7, "TEST", 'T'));
    feed(engine, action(7, "TEST", 'P'));
    feed(engine, add(7, noon, 1, 'B', 100, 100500));
    feed(engine, add(7, noon + 1, 2, 'B', 100, 100400));
    feed(engine, add(7, noon + 2, 3, 'S', 100, 100000));  // crosses the bids while the symbol is paused
    feed(engine, add(7, noon + 3, 4, 'S', 100, 100100));  // the book is still crossed
    CHECK(engine.crossed_while_halted == 2 && engine.crossed_in_auction == 0 && engine.crossed_while_trading == 0);
    feed(engine, cross(7, noon + 10, 200, 100300, 'H'));
    feed(engine, action(7, "TEST", 'T'));
    feed(engine, executed_at(7, noon + 10, 1, 100, 'N', 100300));  // the bid at 10.05 leaves: 10.04 against 10.00 is crossed
    feed(engine, executed_at(7, noon + 10, 3, 100, 'N', 100300));  // the ask at 10.00 leaves: 10.04 against 10.01 is crossed
    feed(engine, executed_at(7, noon + 10, 2, 100, 'N', 100300));  // the bid at 10.04 leaves: no bid is left
    feed(engine, executed_at(7, noon + 10, 4, 100, 'N', 100300));  // the book is empty
    CHECK(engine.crossed_while_halted == 2 && engine.crossed_in_auction == 2 && engine.crossed_while_trading == 0);
    CHECK(engine.live_orders() == 0 && engine.halts == 1);
    feed(engine, add(7, noon + 20, 5, 'S', 100, 100000));
    feed(engine, add(7, noon + 21, 6, 'B', 100, 100000));          // a bid at the price of the ask, while the symbol trades
    engine.finish();
    CHECK(engine.crossed_while_trading == 1 && engine.crossed_in_auction == 2 && engine.crossed_while_halted == 2);
    CHECK(engine.level_error == 0 && engine.unknown_order == 0 && engine.more_than_open == 0);
}

void test_count_only() {
    Options options;
    options.count_only = true;
    Engine engine(options);
    feed(engine, directory(7, "TEST"));
    feed(engine, add(7, 1, 1, 'B', 100, 100000));
    feed(engine, add(7, 2, 2, 'S', 100, 100100));
    feed(engine, delete_order(7,3, 1));
    engine.finish();
    CHECK(engine.messages == 4 && engine.count['A'] == 2 && engine.count['D'] == 1 && engine.count['R'] == 1);
    CHECK(engine.live_orders() == 0 && !engine.book(7).has_bid());
    CHECK(engine.min_length['A'] == 36 && engine.max_length['A'] == 36);
}

// Every rule that a message can break is broken here once or twice, so that each counter is seen to count.
// test_engine and test_reopening do this for six of the ten rules, this test for four more. The tenth,
// level_error, says that the order store and the book disagree. No message can cause that.
void test_rules() {
    Options options;
    options.symbols = {"TEST"};  // a chosen symbol, so that its quote rows are worked out. No file is written.
    Engine engine(options);
    const uint64_t noon = 12 * 3600 * NS_PER_SECOND;
    feed(engine, directory(7, "TEST"));
    feed(engine, directory(9, "OTHER"));
    feed(engine, action(7, "TEST", 'T'));
    feed(engine, action(9, "OTHER", 'T'));

    feed(engine, add(7, noon, 1, 'X', 100, 100000));  // neither a buy nor a sell
    CHECK(engine.bad_side == 1 && engine.live_orders() == 0);

    feed(engine, add(7, noon + 1, 2, 'B', 100, 100000));
    feed(engine, cancel(7, noon + 2, 2, 150));        // 150 shares of an order that has 100
    CHECK(engine.more_than_open == 1 && engine.live_orders() == 0 && !engine.book(7).has_bid());

    feed(engine, add(7, noon + 3, 3, 'B', 100, 100000));
    feed(engine, executed(7, noon + 4, 3, 101));      // an execution of 101 shares of an order that has 100
    CHECK(engine.more_than_open == 2 && engine.live_orders() == 0);

    feed(engine, add(7, noon + 5, 4, 'B', 100, 100000));
    feed(engine, cancel(9, noon + 6, 4, 40));         // the message names OTHER, but the order belongs to TEST
    CHECK(engine.wrong_symbol == 1);
    CHECK(engine.book(7).best_bid().shares == 60 && !engine.book(9).has_bid());  // the shares leave the right book
    feed(engine, delete_order(7, noon + 7, 4));

    feed(engine, add(7, noon + 8, 5, 'B', 0xFFFFFFFFu, 100000));
    CHECK(engine.size_too_large == 0);                // the largest size that still fits into a quote row
    feed(engine, add(7, noon + 9, 6, 'B', 0xFFFFFFFFu, 100000));
    CHECK(engine.size_too_large == 1 && engine.book(7).best_bid().shares == 2 * 0xFFFFFFFFull);

    engine.finish();
    CHECK(engine.bad_side == 1 && engine.more_than_open == 2 && engine.wrong_symbol == 1 && engine.size_too_large == 1);
    CHECK(engine.level_error == 0 && engine.unknown_order == 0 && engine.duplicate_order == 0 && engine.bad_length == 0);
    CHECK(engine.time_went_back == 0 && engine.crossed_while_trading == 0);
}

void test_input() {
    const std::string path = "/tmp/itch_input_test_" + std::to_string(getpid());
    const std::vector<Message> messages = {directory(7, "TEST"), add(7, 1, 1, 'B', 100, 100000), delete_order(7,2, 1)};
    std::string file;
    for (const Message& m : messages) {
        file.push_back(static_cast<char>(m.bytes.size() >> 8));
        file.push_back(static_cast<char>(m.bytes.size() & 0xFF));
        file.append(reinterpret_cast<const char*>(m.bytes.data()), m.bytes.size());
    }
    const auto read_all = [&](Input& input, size_t cut) {
        uint16_t length = 0;
        size_t n = 0;
        while (const uint8_t* m = input.next(length)) {
            CHECK(n < messages.size() && length == messages[n].bytes.size());
            CHECK(std::equal(messages[n].bytes.begin(), messages[n].bytes.end(), m));
            ++n;
        }
        CHECK(n == (cut == 0 ? 3u : 2u));
        CHECK(input.cut_short() == (cut != 0) && !input.failed());
        CHECK(cut != 0 || input.bytes() == file.size());
    };
    // The whole file, then the file with its last five bytes missing.
    for (const size_t cut : {static_cast<size_t>(0), static_cast<size_t>(5)}) {
        std::ofstream(path, std::ios::binary).write(file.data(), static_cast<std::streamsize>(file.size() - cut));
        Input input(path);
        CHECK(input.mapped());
        read_all(input, cut);
    }
    std::remove(path.c_str());
    // The same bytes through a pipe on standard input, as from `gzip -dc`. The reader then uses its buffer.
    for (const size_t cut : {static_cast<size_t>(0), static_cast<size_t>(5)}) {
        int ends[2];
        CHECK(::pipe(ends) == 0);
        CHECK(::write(ends[1], file.data(), file.size() - cut) == static_cast<ssize_t>(file.size() - cut));
        ::close(ends[1]);
        const int own_input = ::dup(0);  // the standard input of the test itself. It is put back below.
        CHECK(::dup2(ends[0], 0) == 0);
        if (ends[0] != 0) ::close(ends[0]);
        {
            Input input("-");
            CHECK(!input.mapped());
            read_all(input, cut);
        }
        if (own_input >= 0) {
            CHECK(::dup2(own_input, 0) == 0);
            ::close(own_input);
        } else {
            ::close(0);
        }
    }
    // A read that fails is an error and not the end of the day. A folder can be opened but not read.
    {
        Input input("/tmp");
        uint16_t length = 0;
        CHECK(input.next(length) == nullptr && input.failed());
    }
}

#if defined(__linux__)
// A disk that is full: on Linux /dev/full takes no byte. The quote file is a link to it, so the engine
// must say after the day that an output file is not complete.
void test_full_disk() {
    const std::string prefix = "/tmp/itch_full_disk_test_" + std::to_string(getpid());
    CHECK(::symlink("/dev/full", (prefix + ".quotes.bin").c_str()) == 0);
    Options options;
    options.out = prefix;
    options.symbols = {"TEST"};
    {
        Engine engine(options);
        feed(engine, directory(7, "TEST"));
        feed(engine, action(7, "TEST", 'T'));
        feed(engine, add(7, OPEN_TIME + 1, 1, 'B', 100, 100000));
        CHECK(!engine.write_failed());  // the rows are still in the buffer of the file
        engine.finish();
        CHECK(engine.write_failed());
    }
    for (const char* ending : {".quotes.bin", ".executions.bin", ".activity.bin"}) std::remove((prefix + ending).c_str());
}
#endif

}  // namespace

int main() {
    test_order_store();
    std::printf("order store: ok\n");
    test_book('B');
    test_book('S');
    std::printf("book: ok\n");
    test_engine(22);
    test_engine(2);  // an order store of four slots, which has to grow
    test_reopening();
    test_count_only();
    test_rules();
    std::printf("engine: ok\n");
    test_input();
    std::printf("input: ok\n");
#if defined(__linux__)
    test_full_disk();
    std::printf("full disk: ok\n");
#endif
    std::printf("all tests passed\n");
    return 0;
}
