# Too good to trade

What a backtest on Fed statements hides: the model's memory and a thin order book.

**[The page](https://tugsuz.github.io/too-good-to-trade/)** with a guessing game, the book around each release and the engine at work.
**[The report](docs/report.pdf)**, five pages.

A large language model read 201 statements of the Federal Reserve from 1998 to 2026. After each one it said whether the 2-year Treasury yield would be higher 21 trading days later. It was right in 94 percent of the cases. Such a backtest looks very good. This repository makes two separate checks around Fed statements. The first asks what the model already knew. It matters for every backtest of a language model. The second asks what the order book holds when a statement comes out. It uses other data, ETFs on Nasdaq in seconds, and it matters for a trade in that minute.

## 1. The forecast is memory

| What the model saw | Right direction, large model | Small model |
|---|---|---|
| Text and date, the usual backtest | 94% | 72% |
| Only the date, no text | 94% | 73% |
| Hidden text | 89% | 48% |
| Best of 8 simple rules, no model | 57% | |

With the release date alone and no text, the model is right as often as with the text. I then hid every statement with the method of Engelberg, Manela, Mullins and Vulicevic: names, dates and numbers are masked, and the text is rewritten until a small model has missed the meeting three times in a row. With these texts the small model is no better than a coin. The large model still named the exact meeting day of 185 of the 201 hidden texts.

The rules, the scripts, the texts and every answer are in [`forecast/`](forecast/). On the page: [guess a meeting yourself](https://tugsuz.github.io/too-good-to-trade/#forecast).

The same check for other texts and other models is a tool of its own: [backtest-memory-audit](https://github.com/tugsuz/backtest-memory-audit). It has a fixed verdict rule and measured error rates.

## 2. The book is thin when the statement comes out

![Size at the best bid and ask of ten large ETFs on Nasdaq around the Fed statement of 10 December 2025, against the range of eight other days. The size falls before 14:00 and comes back slowly.](docs/book.gif)

| | 30 Jan 2019 | 30 Oct 2019 | 10 Dec 2025 | 8 other days |
|---|---|---|---|---|
| Size at the best bid and ask in the last ten seconds before 14:00, percent of its usual level | 27 | 18 | 19 | 88 to 110 |
| Cost of a trade of one million dollars one second before, times the usual cost | 8.9 | 9.4 | 8.2 | 0.9 to 1.3 |
| The same cost in basis points | 11.0 | 11.7 | 5.0 | |
| Size ten minutes after, percent | 44 | 42 | 52 | 92 to 127 |
| Cost ten minutes after, times the usual cost | 2.1 | 1.5 | 1.7 | 0.8 to 1.1 |

This is the Nasdaq order book, rebuilt from the public message files of the exchange, as medians over ten large ETFs. The three days are the only Fed days in that folder. A similar picture shows after the close of five Treasury auctions in December 2025.

The engine, the scripts and the tables are in [`order_book/`](order_book/). On the page: [pick the moment to pull your quotes](https://tugsuz.github.io/too-good-to-trade/#order-book).

## 3. The engine

The engine that rebuilt these books is written in C++17 with the standard library alone. On one thread it reads the 294 million messages of one day in about 45 seconds and keeps the book of every symbol.

- A slow book in Python that shares no code with it gives the same output for 13 symbols on five full days, row by row.
- The unit tests run under the address and undefined-behaviour checkers of the compiler. On macOS only the second one is used.
- The same source runs in the page, built for WebAssembly, on made-up orders. That build and the normal build write the same files, byte for byte.

[`order_book/`](order_book/) stands alone: `make test` builds and tests it. On the page: [run the engine](https://tugsuz.github.io/too-good-to-trade/#engine).

## Limits

- The first check tests a backtest. It does not show that a language model cannot forecast, and it says nothing about a forecast for the next meeting.
- The two checks do not add up to one profit number. They use different data: a one-month move of a yield on 201 dates, and three Fed days in seconds. A trade that is held for a month need not trade at the release. Ten minutes later the same trade costs 1.5 to 2.1 times the usual amount.
- Three Fed days on one exchange are a case study. They do not say whether it pays to keep quotes in the book at the release.
- Parts of both results are known from earlier work. For the forecast: that the date alone is enough, that an order to forget fails, and that masking the dates in a text does not help. For the book: that depth falls and spreads widen around scheduled news. The report names the sources.
- The engine was written and tested on Linux. On macOS it is built and tested by the workflow of this repository.

## Run it again

```
python3 forecast/score.py        # the tables of the forecast from the saved answers. No model is asked.
python3 forecast/checks.py       # more checks on the same answers
make -C order_book test          # builds the engine and runs its unit tests
python3 report/build_all.py      # numbers, figures, report, README files and page, then the check of the numbers
```

The scripts need Python 3 with numpy, pandas, matplotlib and Pillow. The report needs pdflatex, the engine a C++17 compiler, the browser test node.

No number of a result is typed into the report, the page or the README files. `report/collect_numbers.py` reads each one from a result file, and `report/check_numbers.py` fails if a digit stands in a text that is neither filled in nor on a short list of dates, names and definitions.

## What is here

| Path | What it is |
|---|---|
| [`forecast/`](forecast/) | The rules that were fixed first, the scripts, the 221 statements, the rewritten texts, every answer of the models and the results |
| [`order_book/`](order_book/) | The engine, its tests, the slow reference, the scripts of the study and the public tables of medians |
| [`report/`](report/) | The text of the report, its figures, and the scripts that fill in and check the numbers |
| [`docs/`](docs/) | The page, as one file with its data and the engine inside, and the report as PDF |

## Data

The statements are those of the Federal Open Market Committee, from federalreserve.gov. The yields are the zero-coupon yields of the Federal Reserve Board staff. No market data of Nasdaq is in this repository. It holds code and computed, relative numbers: percent, basis points and counts, as medians over groups of funds. The days come from the public folder of sample files of the exchange, and `order_book/README.md` says how to rebuild the tables from them.

The code is under the MIT license.

A separate project asks how much of a model's reading of a statement is hindsight: [fomc-llm-lookahead](https://github.com/tugsuz/fomc-llm-lookahead).

Mehmet Tugsuz, [tugsuz.github.io](https://tugsuz.github.io/)
