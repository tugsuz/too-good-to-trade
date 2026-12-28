# A Nasdaq order book engine, and the book around Fed statements

This folder is one half of [Too good to trade](../README.md). It stands alone: a C++ engine that rebuilds the order book of every Nasdaq symbol from the raw order feed, its tests, and a study of the book in the seconds around a Fed statement.

```
make            # builds build/itch_engine and build/itch_engine_simple
make test       # unit tests, with the checkers of the compiler
```

The engine needs a C++17 compiler and nothing else. The Python scripts need Python 3 with numpy.

## What is here

| Path | What it is |
|---|---|
| `src/` | The engine, in C++17. <<engine_source_lines|,d>> lines in <<engine_source_files|d>> files, with no library beyond the standard one |
| `src/simple/` | Plain versions of the two main containers, built on `std::map` and `std::unordered_map`. They are a second check of the results and the baseline of the timing table |
| `tests/test_units.cpp` | Tests on made-up input: random tests of the containers, short days for the engine with every expected row written out, a test of each rule that a message can break, and tests of the input reader |
| `browser/` | The same engine built for a web page (WebAssembly), the generator of made-up orders, and the test that both builds write the same files |
| `python/slow_reference.py` | A slow book in Python that shares no code with the engine, and the measures of the study |
| `python/check_against_reference.py` | Compares the output of the engine with the slow reference, row by row |
| `python/run_day.py`, `python/fed_day_report.py` | Run the engine on one day and write the report of that day |
| `python/export_paths.py` | Writes the 10-second steps around every full hour for each symbol. That table stays private |
| `python/public_tables.py` | Turns those tables into `results/medians_10s.csv`, which holds medians over groups of funds only |
| `python/cost_by_second.py` | Writes `results/cost_by_second.csv`: the cost of every second around 14:00, as medians |
| `python/public_counts.py` | Writes `results/full_days.csv`, `results/reference_checks.csv` and `results/negative_controls.csv`: counts only |
| `python/compare_days.py`, `python/three_fed_days.py`, `python/fed_day_against_ordinary_days.py` | Put days side by side. Their output names single symbols, so it is not in this repository |
| `python/streams.py` | Reads the output files of the engine into numpy arrays |
| `tools/filter_itch.c` | A small C program that counts the messages of a day by type and cuts out a few symbols. It shares no code with the engine |
| `results/` | The public tables, and the timing of one day |

## How the engine works

**Input.** In its file layout the feed (TotalView-ITCH 5.0) is a long row of messages, each with two bytes of length in front. A regular file is mapped into memory and read in place. A pipe, for example from `gzip -dc`, is read through a buffer.

**Orders.** A message that executes, cancels or deletes an order names only the reference number of the order. So the engine must find any live order by its number, hundreds of millions of times a day. The order store (`src/order_store.hpp`) is a hash table in one flat array, with linear probing. When an order is removed, the entries behind it move back by one place, so the table needs no markers for deleted entries.

**Books.** Each symbol has two sides, and each side is a vector of price levels, sorted so that the best price is the last element (`src/book.hpp`). Most orders arrive and leave near the best price, so most changes touch only the end of the vector. A change further away is found by jumping back from the end in doubling steps.

**Output.** For the symbols that are named on the command line the engine writes five files.

| File | One row for |
|---|---|
| `quotes.bin` | every change of the best bid, the best ask or the size at one of them, in regular hours |
| `executions.bin` | every execution of a resting order, with the side, the price and the age of that order |
| `activity.bin` | every second with a message: new orders, cancels, replaces, executions, shares traded |
| `trace.bin` | every message inside a short time window, to look at single milliseconds |
| `snapshots.csv` | every price level of both sides at given times, as deep as a given number of dollars |

The layouts are at the top of `src/engine.hpp`, and `python/streams.py` reads the files.

**Rules while it runs.** A correct book obeys rules. Every execution, cancel, delete and replace names an order that is live. No order loses more shares than it has. The level of an order exists and holds its shares. Time never runs backwards. In regular hours the best bid of a trading symbol is below its best ask. The engine counts every break of a rule, for all symbols, and prints the counts at the end.

**Loading ahead.** Much of the time of a run goes into waiting for memory, because the slot of an order and the book of a symbol are rarely in the processor cache when their message arrives. So the engine takes the messages in small batches. For each message of a batch it first asks the processor to load the slot of the order and the book of the symbol, and only then it handles the batch. The results are the same. The gain is small.

## Checks

**Unit tests.** `make test` compares the order store with `std::unordered_map` and the book with `std::map` over random steps. A short made-up day checks every output file against rows that are written out in the test, once more with an order store of four slots that has to grow. A second short day checks a trading pause that ends with an auction. A third breaks every rule that a message can break, so that each counter is seen to count. The tenth counter says that the order store and the book disagree, and no message can cause that. The input reader is tested on a file and on a pipe, on input that is cut in the middle, and on a read that fails. On Linux a full disk is tested too. The tests run with both versions of the containers, under the address and undefined-behaviour checkers of the compiler. On macOS they run under the second one only, because a program with the address checker can hang there before it starts (the Makefile has the link).

**An independent reference.** `python/slow_reference.py` rebuilds the book of <<engine_reference_symbols|d>> symbols in plain Python. It shares no code with the engine. On five whole days the two were compared row by row: every quote row, every execution, every message time in the trace window, the counts of every second and <<engine_reference_snapshots|d>> snapshots of the book for each symbol. All of it is the same ([`results/reference_checks.csv`](results/reference_checks.csv)).

| Day | Messages of the <<engine_reference_symbols|d>> symbols | Quote rows | Executions | Result |
|---|---|---|---|---|
| 30 January 2019 | <<engine_reference_2019_01_30_messages|,d>> | <<engine_reference_2019_01_30_quote_rows|,d>> | <<engine_reference_2019_01_30_executions|,d>> | all the same |
| 30 July 2019 | <<engine_reference_2019_07_30_messages|,d>> | <<engine_reference_2019_07_30_quote_rows|,d>> | <<engine_reference_2019_07_30_executions|,d>> | all the same |
| 30 October 2019 | <<engine_reference_2019_10_30_messages|,d>> | <<engine_reference_2019_10_30_quote_rows|,d>> | <<engine_reference_2019_10_30_executions|,d>> | all the same |
| 9 December 2025 | <<engine_reference_2025_12_09_messages|,d>> | <<engine_reference_2025_12_09_quote_rows|,d>> | <<engine_reference_2025_12_09_executions|,d>> | all the same |
| 10 December 2025 | <<engine_reference_2025_12_10_messages|,d>> | <<engine_reference_2025_12_10_quote_rows|,d>> | <<engine_reference_2025_12_10_executions|,d>> | all the same |

**The check can fail.** A check that cannot fail proves nothing. On 30 October 2019, with one size in one quote row changed by one share, the comparison names that symbol and no other. With one message taken out of the input of the engine, it names the symbol of that message and no other ([`results/negative_controls.csv`](results/negative_controls.csv)). The record of these two runs names single symbols, so only its counts are here.

**Rules on full days.** The engine read ten full days, <<engine_messages_all_days_billions|.1f>> billion messages together ([`results/full_days.csv`](results/full_days.csv)). For the eleventh day of the study, 30 July 2019, no summary of all symbols was kept, so it has no row there. Its <<engine_reference_symbols|d>> symbols are in the comparison above.

| | 30 January 2019 | 30 October 2019 | Eight days of December 2025 |
|---|---|---|---|
| Messages | <<engine_2019_01_30_messages|,d>> | <<engine_2019_10_30_messages|,d>> | <<engine_2025_messages_low|,d>> to <<engine_2025_messages_high|,d>> |
| Symbols | <<engine_2019_01_30_symbols_in_directory|,d>> | <<engine_2019_10_30_symbols_in_directory|,d>> | <<engine_2025_symbols_in_directory_low|,d>> to <<engine_2025_symbols_in_directory_high|,d>> |
| Most live orders at one moment | <<engine_2019_01_30_peak_live_orders|,d>> | <<engine_2019_10_30_peak_live_orders|,d>> | <<engine_2025_peak_live_orders_low|,d>> to <<engine_2025_peak_live_orders_high|,d>> |
| Live orders at the end of the day | <<engine_live_orders_at_end|d>> | <<engine_live_orders_at_end|d>> | <<engine_live_orders_at_end|d>> |
| Breaks of nine of the ten rules | <<engine_rule_breaks_2019|d>> | <<engine_rule_breaks_2019|d>> | <<engine_other_rule_breaks_2025|d>> |
| Messages after which the book of a trading symbol was crossed, the tenth rule | <<engine_2019_01_30_crossed_while_trading|,d>> | <<engine_2019_10_30_crossed_while_trading|,d>> | <<engine_2025_crossed_while_trading_low|,d>> to <<engine_2025_crossed_while_trading_high|,d>> |
| Symbols with such a message | <<engine_2019_01_30_symbols_crossed_while_trading|d>> | <<engine_2019_10_30_symbols_crossed_while_trading|d>> | <<engine_2025_symbols_crossed_while_trading_low|d>> to <<engine_2025_symbols_crossed_while_trading_high|d>> |
| Of these, symbols of the study | <<engine_study_symbols_crossed|d>> | <<engine_study_symbols_crossed|d>> | <<engine_study_symbols_crossed|d>> |
| Halts and pauses | <<engine_2019_01_30_halts_and_pauses|d>> | <<engine_2019_10_30_halts_and_pauses|d>> | <<engine_2025_halts_and_pauses_low|d>> to <<engine_2025_halts_and_pauses_high|d>> |
| Crossed during a halt or pause, which is allowed | <<engine_2019_01_30_crossed_while_halted|,d>> | <<engine_2019_10_30_crossed_while_halted|,d>> | <<engine_2025_crossed_while_halted_low|,d>> to <<engine_2025_crossed_while_halted_high|,d>> |
| Crossed while an auction was reported, which is allowed | <<engine_2019_01_30_crossed_in_auction|d>> | <<engine_2019_10_30_crossed_in_auction|d>> | <<engine_2025_crossed_in_auction_low|,d>> to <<engine_2025_crossed_in_auction_high|,d>> |

On the two days of 2019 no rule breaks. On the eight days of December 2025 one rule counts messages: the book of a trading symbol is crossed. The next paragraph says what is known about these cases.

**The rule on crossed books.** On 30 January 2019 this rule first counted <<engine_2019_01_30_crossed_in_auction|d>> breaks. All were executions of the auction that ends a trading pause. The feed reports the auction and the new state "trading" in the same nanosecond, and only then the executions of the single orders. Until the last of these the book still holds orders that are already matched. The rule now allows this case and counts it apart. The days of December 2025 have many more pauses, and the rule counts again. These cases are not sorted yet. None of them is in one of the <<engine_reference_symbols|d>> symbols of the study, so the tables of the study do not rest on them. A wider rule could be: after a pause a book may be crossed until it is uncrossed for the first time, for one second at most. It is not in the code.

**Two versions of the containers.** The containers of the engine and the plain ones in `src/simple/` write the same output files, byte for byte, on the day of the timing table.

**The browser build.** `make browser` builds the same source for WebAssembly. `make same-output` sends a made-up feed of one million messages through both builds and compares all five output files, byte for byte. The generator of the feed keeps a book of its own, and the best prices of the engine must equal it. Then the normal build reads the same feed once more through a pipe, and its files must be the same again. A workflow runs the unit tests and this test on Linux and on macOS at every push. Its results are on the Actions page of the repository.

**What is not checked.** The reference and the engine come from the same reading of the feed specification. If that reading is wrong in a field, both are wrong in the same way. The prices of the rebuilt days are not compared with a second source. The check against the reference needs the files of Nasdaq, so nobody can repeat it from this repository alone. The engine was written and tested on Linux, and macOS is covered by the workflow only. A failed read from a pipe and an output file that cannot be written end the run with an error. A fault while a mapped file is read is not caught.

## Speed

One full day, 30 October 2019, with <<engine_messages_millions|.0f>> million messages. One thread of a cloud machine with two cores at <<engine_machine_ghz|.1f>> GHz, the file in memory ([`results/timing_20191030.txt`](results/timing_20191030.txt)).

| Version | Seconds for the day | Million messages a second |
|---|---|---|
| Only reading and counting | <<engine_seconds_counting|.1f>> | <<engine_rate_counting|.1f>> |
| Both containers plain (`std::map`, `std::unordered_map`) | <<engine_seconds_plain|.1f>> | <<engine_rate_plain|.1f>> |
| Plain order store, book of the engine | <<engine_seconds_plain_store|.1f>> | <<engine_rate_plain_store|.1f>> |
| Order store of the engine, plain book | <<engine_seconds_plain_book|.1f>> | <<engine_rate_plain_book|.1f>> |
| Both of the engine, no loading ahead | <<engine_seconds_no_loading_ahead|.1f>> | <<engine_rate_no_loading_ahead|.1f>> |
| Both of the engine, memory loaded ahead, first run | <<engine_seconds_first_run|.1f>> | <<engine_rate_first_run|.1f>> |
| The same, second run | <<engine_seconds_second_run|.1f>> | <<engine_rate_second_run|.1f>> |
| The same, beside another job on the machine | <<engine_seconds_beside_another_job|.1f>> | <<engine_rate_beside_another_job|.1f>> |

So this day takes about <<engine_seconds_about|.0f>> seconds, and the engine itself uses <<engine_memory_mb|d>> MB of memory on it. A download ran on the same machine during these runs, so each number is rough. `make timing` builds all versions.

A day of December 2025 holds <<engine_messages_2025_low_millions|.0f>> to <<engine_messages_2025_high_millions|.0f>> million messages. Those days were read from the packed files through a pipe, so the engine alone was not timed on them. They also need more memory: the order store doubles when it is half full, and these days have about three times as many live orders at their peak ([`results/full_days.csv`](results/full_days.csv)).

Reading is not the problem: reading alone takes <<engine_seconds_counting|.1f>> seconds. The time goes into memory, in two places. The first is the order store. A delete or an execution names only the number of an order, and that order sits somewhere among more than a million live orders. The plain store keeps each order in a piece of memory of its own and follows pointers to it. The store of the engine keeps all orders in one flat array, so a lookup usually touches one place. The second is the book. The plain book is a tree, and each price level is a node of its own somewhere in memory. The book of the engine is a sorted array with the best price at its end. On this day <<engine_new_levels_at_best_percent|d>> percent of all new price levels appear at the very best price, and adding or removing a level moves <<engine_levels_moved|d>> other levels on average. Those lie next to each other, so the move is cheap. These two numbers were counted once, with a changed build that is not in this repository.

## The book around Fed statements

The public folder of the exchange holds three days with a scheduled Fed statement at 14:00: 30 January 2019, 30 October 2019 and 10 December 2025. Eight other days serve as comparison: 30 July 2019 and seven days of December 2025.

Size is the number of shares at the best bid and the best ask, in percent of its level from 30 to 5 minutes before the hour on the same day. If the book is already thinner than normal in those minutes, the numbers here understate the fall. Cost is what a trade of one million dollars pays against the mid price when it takes the orders that stand in the Nasdaq book, as the mean of buying and selling. The usual cost of a day is the cost one minute before four other full hours of that day: <<book_usual_cost_2019_01_30|.1f>>, <<book_usual_cost_2019_10_30|.1f>> and <<book_usual_cost_2025_12_10|.1f>> basis points on the three Fed days. Each number is the median over ten ETFs: QQQ, SPY, IWM, TLT, IEF, SHY, HYG, GLD, XLF and KRE.

| | 30 Jan 2019 | 30 Oct 2019 | 10 Dec 2025 | <<book_other_days|d>> other days |
|---|---|---|---|---|
| Size in the last ten seconds before 14:00, percent | <<book_size_last_10s_2019_01_30|.0f>> | <<book_size_last_10s_2019_10_30|.0f>> | <<book_size_last_10s_2025_12_10|.0f>> | <<book_other_days_last_10s_low|.0f>> to <<book_other_days_last_10s_high|.0f>> |
| Size ten minutes after, percent | <<book_size_10_min_after_2019_01_30|.0f>> | <<book_size_10_min_after_2019_10_30|.0f>> | <<book_size_10_min_after_2025_12_10|.0f>> | <<book_other_days_10_min_after_low|.0f>> to <<book_other_days_10_min_after_high|.0f>> |
| Cost one minute before, times the usual cost | <<book_cost_1_min_before_times_2019_01_30|.1f>> | <<book_cost_1_min_before_times_2019_10_30|.1f>> | <<book_cost_1_min_before_times_2025_12_10|.1f>> | <<book_other_days_cost_1_min_before_low|.1f>> to <<book_other_days_cost_1_min_before_high|.1f>> |
| Cost one second before | <<book_cost_1_s_before_times_2019_01_30|.1f>> | <<book_cost_1_s_before_times_2019_10_30|.1f>> | <<book_cost_1_s_before_times_2025_12_10|.1f>> | <<book_other_days_cost_1_s_before_low|.1f>> to <<book_other_days_cost_1_s_before_high|.1f>> |
| The same in basis points | <<book_cost_1_s_before_2019_01_30|.1f>> | <<book_cost_1_s_before_2019_10_30|.1f>> | <<book_cost_1_s_before_2025_12_10|.1f>> | |
| Highest cost from one minute before to one minute after | <<book_cost_highest_times_2019_01_30|.1f>> | <<book_cost_highest_times_2019_10_30|.1f>> | <<book_cost_highest_times_2025_12_10|.1f>> | <<book_other_days_cost_highest|.1f>> |
| Cost five minutes after | <<book_cost_5_min_after_times_2019_01_30|.1f>> | <<book_cost_5_min_after_times_2019_10_30|.1f>> | <<book_cost_5_min_after_times_2025_12_10|.1f>> | <<book_other_days_cost_5_min_after_low|.1f>> to <<book_other_days_cost_5_min_after_high|.1f>> |
| Cost ten minutes after | <<book_cost_10_min_after_times_2019_01_30|.1f>> | <<book_cost_10_min_after_times_2019_10_30|.1f>> | <<book_cost_10_min_after_times_2025_12_10|.1f>> | <<book_other_days_cost_10_min_after_low|.1f>> to <<book_other_days_cost_10_min_after_high|.1f>> |
| Size twenty minutes after, percent | <<book_size_20_min_after_2019_01_30|.0f>> | <<book_size_20_min_after_2019_10_30|.0f>> | <<book_size_20_min_after_2025_12_10|.0f>> | |

The windows end twenty minutes after the statement. The press conference of the Chair starts at about 14:30 on these days, so they do not cover it.

**What is known.** That depth falls and spreads widen around scheduled news is known. Scholtus, van Dijk and Frijns rebuilt the book of the S&P 500 ETF on Nasdaq from the same feed for 2009 to 2011, and found that depth at the best quotes falls and the spread widens from about three minutes before macroeconomic news ([paper](https://doi.org/10.1016/j.jbankfin.2013.09.016)). What is here are the Fed days of 2019 and 2025 in ten ETFs, the cost of a trade second by second, the auction windows and open code.

**Treasury auctions.** On five of the eight days of December 2025 the Treasury sold a note, a bond or TIPS, and the bids closed at 13:00. In TLT, IEF and SHY the size then fell to <<auction_size_low|.0f>> to <<auction_size_high|.0f>> percent of its usual level at the four note and bond auctions and to <<auction_size_tips|.0f>> percent at the TIPS auction, <<auction_low_from_second|d>> to <<auction_low_to_second|d>> seconds after the close. The cost of one million dollars rose from <<auction_cost_before|.1f>> basis points to <<auction_cost_3_year|.1f>>, <<auction_cost_10_year|.1f>>, <<auction_cost_30_year|.1f>> and <<auction_cost_20_year|.1f>>, and to <<auction_cost_5_year|.1f>> at the TIPS auction. On the three days without an auction the size stayed at <<auction_size_without_low|.0f>> percent or more. I found the auctions by looking at the data, so this part is a description and no test. The Treasury announces the result of an auction a few minutes after the close, and the low of the book falls into these minutes. That the book waits for the result is my inference. The feed does not say why orders leave.

The [report](../docs/report.pdf) and the [page](https://tugsuz.github.io/too-good-to-trade/#order-book) show the paths.

## The public tables

| File | What it holds |
|---|---|
| `results/medians_10s.csv` | For <<book_days|d>> days, five full hours and every 10-second step from ten minutes before to twenty minutes after: the median size, spread and cost of the ten ETFs and of the three Treasury ETFs. The median of three funds is the number of one of them, and a spread of one cent in basis points gives its price. So the spread and the cost of that group have one digit only |
| `results/cost_by_second.csv` | For the same days and every second from one minute before to one minute after 14:00: the median cost of the ten ETFs, in basis points and as a multiple of the usual cost of the day |
| `results/full_days.csv` | The counts of the full days, and how many symbols of the study had a crossed book |
| `results/reference_checks.csv` | What was compared with the slow reference |
| `results/negative_controls.csv` | The two runs of that comparison on input that was made wrong on purpose |
| `results/timing_20191030.txt` | The timing runs |

The two tables of medians agree where they overlap: they share <<book_tables_shared_values|d>> values, and the largest difference is <<book_tables_largest_difference_bp|.3f>> basis points, which is rounding.

## The data, and how to make the tables again

The days come from the public folder of sample files that Nasdaq keeps at https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/ . Each file is one full day of the feed. No market data is in this repository, and the output files of the engine do not belong in it, because they hold rows of the feed. The folder shows no license text next to the files. So this repository holds code and computed, relative numbers, and it says where the days are.

From a downloaded day to the tables, with `/data` as a folder outside the repository:

```
python3 python/run_day.py /data/10302019.NASDAQ_ITCH50.gz /data/out/20191030 "30 October 2019" /data/reports/report_20191030.txt
python3 python/fed_day_against_ordinary_days.py --path-run /data/10302019.NASDAQ_ITCH50.gz /data/out/20191030
python3 python/export_paths.py /data/paths_2019.csv "2019-10-30|/data/10302019.NASDAQ_ITCH50.gz|/data/out/20191030"
python3 python/public_tables.py results/medians_10s.csv /data/paths_2019.csv
python3 python/cost_by_second.py /data/reports/cost_by_second.csv /data/out 20191030
```

The engine alone, to see its options:

```
gzip -dc /data/10302019.NASDAQ_ITCH50.gz | ./build/itch_engine - \
    --out /data/out/20191030 --symbols SPY,QQQ,TLT \
    --snapshots 13:59:00,13:59:59,14:00:02 --trace 13:59:58-14:00:05
```

`./build/itch_engine FILE --count-only` only counts the messages by type. The check against the slow reference needs a file with only the messages of a few symbols, because the reference is slow:

```
make build/filter_itch
gzip -dc /data/10302019.NASDAQ_ITCH50.gz | ./build/filter_itch /data/d20191030.bin QQQ SPY IWM TLT IEF SHY HYG GLD XLF KRE NVDA AAPL MSFT
python3 python/check_against_reference.py /data/d20191030.bin /data/out/20191030
```

## Limits

- Nasdaq is one exchange among many. Every size and cost here is that of the Nasdaq book alone, and several of the funds are listed on another exchange.
- Orders that are not shown do not appear in the book. They are seen only when they trade.
- The fees and rebates of the exchange are not counted.
- Three Fed days and five auctions are a case study. They do not say whether it pays to keep quotes in the book at the release. `python/fed_day_against_ordinary_days.py` also works out what executed resting orders made or lost in the minute after. On three days the sign depends on the side of the order and on the second in which it was hit, so no number from that table is given here.
- The speed was measured on one small machine, while another job ran on it. `make timing` builds the versions of the table for a measurement of your own.
