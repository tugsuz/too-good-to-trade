"""Collects the counts of the full days and of the checks against the reference into three small public tables.

Usage:  python3 python/public_counts.py results FOLDER

FOLDER holds, for each day, the summary that the engine wrote (summary_DAY.txt, a copy of PREFIX.summary.txt) and the
output of check_against_reference.py (check_reference_DAY.txt). Those files name single symbols with prices and sizes,
so they stay private. The three tables written here hold counts only:

  results/full_days.csv         one row for each full day: the number of messages, of symbols and of live orders, and
                                every counter of the engine's own rules. The last column says how many of the 13
                                symbols of the study are among the symbols with a crossed book.
  results/reference_checks.csv  one row for each day that was compared with the slow reference: how much was compared,
                                summed over the symbols, and for how many symbols every row was the same
  results/negative_controls.csv one row for each run of that comparison on input that was made wrong on purpose
                                (negative_controls.txt): how many symbols were compared, how many came out different,
                                and whether the one that was changed is among them
"""
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slow_reference import SYMBOLS  # noqa: E402    the 13 symbols of the study

COUNTS = ["messages", "symbols_in_directory", "peak_live_orders", "live_orders_at_end"]
RULES = ["bad_length", "time_went_back", "unknown_order", "duplicate_order", "more_than_open", "level_error", "wrong_symbol",
         "bad_side", "size_too_large_for_record", "crossed_while_trading"]
ALLOWED = ["symbols_crossed_while_trading", "crossed_while_halted", "crossed_in_auction", "halts_and_pauses"]


def nice(day):
    return f"{day[:4]}-{day[4:6]}-{day[6:]}"


def full_days(folder):
    rows = []
    for name in sorted(os.listdir(folder)):
        m = re.fullmatch(r"summary_(\d{8})\.txt", name)
        if not m:
            continue
        text = open(os.path.join(folder, name)).read()
        seen = dict(re.findall(r"^([a-z_]+): (\d+)$", text, re.M))
        # The summary lists up to 20 symbols with a crossed book, one in a line: the symbol and a count.
        listed = []
        if "symbols with a crossed book while trading" in text:
            for line in text.split("symbols with a crossed book while trading", 1)[1].splitlines()[1:]:
                found = re.fullmatch(r"(\S+) (\d+)", line.strip())
                if not found:
                    break
                listed.append(found.group(1))
        assert len(listed) == int(seen["symbols_crossed_while_trading"]), f"{name}: the list of symbols is cut off"
        rows.append([nice(m.group(1))] + [int(seen[key]) for key in COUNTS + RULES + ALLOWED] + [len(set(listed) & set(SYMBOLS))])
    return rows


def reference_checks(folder):
    rows = []
    for name in sorted(os.listdir(folder)):
        m = re.fullmatch(r"check_reference_(\d{8})\.txt", name)
        if not m:
            continue
        symbols = same = 0
        total = [0, 0, 0, 0]                        # messages, quote rows, executions, messages in the trace window
        snapshots = set()
        for line in open(os.path.join(folder, name)):
            cells = line.split()
            if len(cells) >= 7 and cells[1].isdigit() and cells[5].isdigit():
                symbols += 1
                same += cells[6] == "same"
                total = [a + int(b) for a, b in zip(total, cells[1:5])]
                snapshots.add(int(cells[5]))
        assert symbols and len(snapshots) == 1, name
        rows.append([nice(m.group(1)), symbols] + total + [snapshots.pop(), same])
    return rows


def negative_controls(folder):
    """The runs of the comparison on input that was changed on purpose. Each must name the changed symbol and no other."""
    path = os.path.join(folder, "negative_controls.txt")
    if not os.path.exists(path):
        return []
    text = open(path).read()
    day = re.search(r"on (\d+) (\w+) (\d{4})\.", text)
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    day = f"{day.group(3)}-{months.index(day.group(2)) + 1:02d}-{int(day.group(1)):02d}"
    rows = []
    for number, body in re.findall(r"^Control (\d+)\.(.*?)(?=^Control \d+\.|\Z)", text, re.M | re.S):
        changed = re.search(r"Expected: (\S+) differs", body).group(1)
        result = {cells[0]: cells[6] for cells in (line.split() for line in body.splitlines())
                  if len(cells) >= 7 and cells[1].isdigit() and cells[5].isdigit()}
        different = [symbol for symbol, word in result.items() if word != "same"]
        what = "one size in one quote row of the engine changed by one share" if "raised by one share" in body \
            else "one message taken out of the input of the engine"
        rows.append([day, int(number), what, len(result), len(different), int(different == [changed]),
                     int(re.search(r"Exit code of the check: (\d+)", body).group(1))])
    return rows


def write(path, head, rows):
    with open(path, "w", newline="") as fh:
        table = csv.writer(fh, lineterminator="\n")
        table.writerow(head)
        table.writerows(rows)
    print(f"{len(rows)} rows written to {path}")


def main(out, folder):
    write(os.path.join(out, "full_days.csv"), ["day"] + COUNTS + RULES + ALLOWED + ["study_symbols_crossed_while_trading"],
          full_days(folder))
    write(os.path.join(out, "negative_controls.csv"),
          ["day", "control", "what_was_changed", "symbols_compared", "symbols_different", "only_the_changed_symbol_differs", "exit_code"],
          negative_controls(folder))
    write(os.path.join(out, "reference_checks.csv"),
          ["day", "symbols", "messages", "quote_rows", "executions", "trace_messages", "snapshots_per_symbol", "symbols_all_the_same"],
          reference_checks(folder))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
