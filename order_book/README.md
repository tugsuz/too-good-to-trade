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
| `src/` | The engine, in C++17. 1,309 lines in 7 files, with no library beyond the standard one |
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

**An independent reference.** `python/slow_reference.py` rebuilds the book of 13 symbols in plain Python. It shares no code with the engine. On five whole days the two were compared row by row: every quote row, every execution, every message time in the trace window, the counts of every second and 35 snapshots of the book for each symbol. All of it is the same ([`results/reference_checks.csv`](results/reference_checks.csv)).

| Day | Messages of the 13 symbols | Quote rows | Executions | Result |
|---|---|---|---|---|
| 30 January 2019 | 15,927,576 | 8,699,506 | 491,788 | all the same |
| 30 July 2019 | 10,695,604 | 5,521,959 | 231,030 | all the same |
| 30 October 2019 | 10,463,159 | 5,022,932 | 265,807 | all the same |
| 9 December 2025 | 36,478,228 | 15,106,917 | 886,326 | all the same |
| 10 December 2025 | 62,781,532 | 24,458,648 | 1,343,705 | all the same |

**The check can fail.** A check that cannot fail proves nothing. On 30 October 2019, with one size in one quote row changed by one share, the comparison names that symbol and no other. With one message taken out of the input of the engine, it names the symbol of that message and no other ([`results/negative_controls.csv`](results/negative_controls.csv)). The record of these two runs names single symbols, so only its counts are here.

**Rules on full days.** The engine read ten full days, 7.1 billion messages together ([`results/full_days.csv`](results/full_days.csv)). For the eleventh day of the study, 30 July 2019, no summary of all symbols was kept, so it has no row there. Its 13 symbols are in the comparison above.

| | 30 January 2019 | 30 October 2019 | Eight days of December 2025 |
|---|---|---|---|
| Messages | 368,366,634 | 293,989,079 | 589,560,010 to 940,672,838 |
| Symbols | 8,714 | 8,887 | 12,102 to 12,164 |
| Most live orders at one moment | 1,742,866 | 1,824,830 | 5,159,017 to 5,317,032 |
| Live orders at the end of the day | 0 | 0 | 0 |
| Breaks of nine of the ten rules | 0 | 0 | 0 |
| Messages after which the book of a trading symbol was crossed, the tenth rule | 0 | 0 | 164 to 3,682 |
| Symbols with such a message | 0 | 0 | 5 to 19 |
| Of these, symbols of the study | 0 | 0 | 0 |
| Halts and pauses | 48 | 11 | 72 to 219 |
| Crossed during a halt or pause, which is allowed | 592 | 1,230 | 56,458 to 1,195,586 |
| Crossed while an auction was reported, which is allowed | 63 | 0 | 1,327 to 19,562 |

On the two days of 2019 no rule breaks. On the eight days of December 2025 one rule counts messages: the book of a trading symbol is crossed. The next paragraph says what is known about these cases.

**The rule on crossed books.** On 30 January 2019 this rule first counted 63 breaks. All were executions of the auction that ends a trading pause. The feed reports the auction and the new state "trading" in the same nanosecond, and only then the executions of the single orders. Until the last of these the book still holds orders that are already matched. The rule now allows this case and counts it apart. The days of December 2025 have many more pauses, and the rule counts again. These cases are not sorted yet. None of them is in one of the 13 symbols of the study, so the tables of the study do not rest on them. A wider rule could be: after a pause a book may be crossed until it is uncrossed for the first time, for one second at most. It is not in the code.

**Two versions of the containers.** The containers of the engine and the plain ones in `src/simple/` write the same output files, byte for byte, on the day of the timing table.

**The browser build.** `make browser` builds the same source for WebAssembly. `make same-output` sends a made-up feed of one million messages through both builds and compares all five output files, byte for byte. The generator of the feed keeps a book of its own, and the best prices of the engine must equal it. Then the normal build reads the same feed once more through a pipe, and its files must be the same again. A workflow runs the unit tests and this test on Linux and on macOS at every push. Its results are on the Actions page of the repository.

**What is not checked.** The reference and the engine come from the same reading of the feed specification. If that reading is wrong in a field, both are wrong in the same way. The prices of the rebuilt days are not compared with a second source. The check against the reference needs the files of Nasdaq, so nobody can repeat it from this repository alone. The engine was written and tested on Linux, and macOS is covered by the workflow only. A failed read from a pipe and an output file that cannot be written end the run with an error. A fault while a mapped file is read is not caught.

## Speed

One full day, 30 October 2019, with 294 million messages. One thread of a cloud machine with two cores at 2.1 GHz, the file in memory ([`results/timing_20191030.txt`](results/timing_20191030.txt)).

| Version | Seconds for the day | Million messages a second |
|---|---|---|
| Only reading and counting | 3.3 | 89.9 |
| Both containers plain (`std::map`, `std::unordered_map`) | 123.5 | 2.4 |
| Plain order store, book of the engine | 105.0 | 2.8 |
| Order store of the engine, plain book | 84.9 | 3.5 |
| Both of the engine, no loading ahead | 45.8 | 6.4 |
| Both of the engine, memory loaded ahead, first run | 43.3 | 6.8 |
| The same, second run | 44.4 | 6.6 |
| The same, beside another job on the machine | 47.6 | 6.2 |

So this day takes about 45 seconds, and the engine itself uses 152 MB of memory on it. A download ran on the same machine during these runs, so each number is rough. `make timing` builds all versions.

A day of December 2025 holds 590 to 941 million messages. Those days were read from the packed files through a pipe, so the engine alone was not timed on them. They also need more memory: the order store doubles when it is half full, and these days have about three times as many live orders at their peak ([`results/full_days.csv`](results/full_days.csv)).

Reading is not the problem: reading alone takes 3.3 seconds. The time goes into memory, in two places. The first is the order store. A delete or an execution names only the number of an order, and that order sits somewhere among more than a million live orders. The plain store keeps each order in a piece of memory of its own and follows pointers to it. The store of the engine keeps all orders in one flat array, so a lookup usually touches one place. The second is the book. The plain book is a tree, and each price level is a node of its own somewhere in memory. The book of the engine is a sorted array with the best price at its end. On this day 37 percent of all new price levels appear at the very best price, and adding or removing a level moves 11 other levels on average. Those lie next to each other, so the move is cheap. These two numbers were counted once, with a changed build that is not in this repository.

## The book around Fed statements

The public folder of the exchange holds three days with a scheduled Fed statement at 14:00: 30 January 2019, 30 October 2019 and 10 December 2025. Eight other days serve as comparison: 30 July 2019 and seven days of December 2025.

Size is the number of shares at the best bid and the best ask, in percent of its level from 30 to 5 minutes before the hour on the same day. If the book is already thinner than normal in those minutes, the numbers here understate the fall. Cost is what a trade of one million dollars pays against the mid price when it takes the orders that stand in the Nasdaq book, as the mean of buying and selling. The usual cost of a day is the cost one minute before four other full hours of that day: 1.2, 1.2 and 0.6 basis points on the three Fed days. Each number is the median over ten ETFs: QQQ, SPY, IWM, TLT, IEF, SHY, HYG, GLD, XLF and KRE.

| | 30 Jan 2019 | 30 Oct 2019 | 10 Dec 2025 | 8 other days |
|---|---|---|---|---|
| Size in the last ten seconds before 14:00, percent | 27 | 18 | 19 | 88 to 110 |
| Size ten minutes after, percent | 44 | 42 | 52 | 92 to 127 |
| Cost one minute before, times the usual cost | 2.0 | 1.6 | 1.6 | 0.8 to 1.1 |
| Cost one second before | 8.9 | 9.4 | 8.2 | 0.9 to 1.3 |
| The same in basis points | 11.0 | 11.7 | 5.0 | |
| Highest cost from one minute before to one minute after | 16.6 | 14.9 | 30.5 | 1.3 |
| Cost five minutes after | 2.5 | 2.0 | 2.1 | 0.8 to 1.1 |
| Cost ten minutes after | 2.1 | 1.5 | 1.7 | 0.8 to 1.1 |
| Size twenty minutes after, percent | 84 | 50 | 62 | |

The windows end twenty minutes after the statement. The press conference of the Chair starts at about 14:30 on these days, so they do not cover it.

**What is known.** That depth falls and spreads widen around scheduled news is known. Scholtus, van Dijk and Frijns rebuilt the book of the S&P 500 ETF on Nasdaq from the same feed for 2009 to 2011, and found that depth at the best quotes falls and the spread widens from about three minutes before macroeconomic news ([paper](https://doi.org/10.1016/j.jbankfin.2013.09.016)). What is here are the Fed days of 2019 and 2025 in ten ETFs, the cost of a trade second by second, the auction windows and open code.

**Treasury auctions.** On five of the eight days of December 2025 the Treasury sold a note, a bond or TIPS, and the bids closed at 13:00. In TLT, IEF and SHY the size then fell to 4 to 12 percent of its usual level at the four note and bond auctions and to 32 percent at the TIPS auction, 80 to 120 seconds after the close. The cost of one million dollars rose from 0.6 basis points to 4.8, 9.0, 8.1 and 3.5, and to 1.0 at the TIPS auction. On the three days without an auction the size stayed at 78 percent or more. I found the auctions by looking at the data, so this part is a description and no test. The Treasury announces the result of an auction a few minutes after the close, and the low of the book falls into these minutes. That the book waits for the result is my inference. The feed does not say why orders leave.

The [report](../docs/report.pdf) and the [page](https://tugsuz.github.io/too-good-to-trade/#order-book) show the paths.

## The public tables

| File | What it holds |
|---|---|
| `results/medians_10s.csv` | For 11 days, five full hours and every 10-second step from ten minutes before to twenty minutes after: the median size, spread and cost of the ten ETFs and of the three Treasury ETFs. The median of three funds is the number of one of them, and a spread of one cent in basis points gives its price. So the spread and the cost of that group have one digit only |
| `results/cost_by_second.csv` | For the same days and every second from one minute before to one minute after 14:00: the median cost of the ten ETFs, in basis points and as a multiple of the usual cost of the day |
| `results/full_days.csv` | The counts of the full days, and how many symbols of the study had a crossed book |
| `results/reference_checks.csv` | What was compared with the slow reference |
| `results/negative_controls.csv` | The two runs of that comparison on input that was made wrong on purpose |
| `results/timing_20191030.txt` | The timing runs |

The two tables of medians agree where they overlap: they share 143 values, and the largest difference is 0.005 basis points, which is rounding.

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
