"""Turns the tables with one row for each symbol into the public table of medians.

Usage:  python3 python/public_tables.py results/medians_10s.csv PATHS.csv [PATHS.csv ...]

PATHS.csv is a table that export_paths.py wrote. It has one row for each symbol and 10-second step, and it stays
private: the move of one symbol's price together with one public price gives back the price path of that symbol.
The table written here holds no row for a single symbol. For each day, full hour and 10-second step it has the
median over two groups of funds:
  ten_etfs        QQQ, SPY, IWM, TLT, IEF, SHY, HYG, GLD, XLF, KRE
  treasury_etfs   TLT, IEF, SHY

Columns:
  day, hour  the day and the full hour (Eastern time) that the steps are counted from
  second     start of the 10-second step, in seconds from the full hour
  group      ten_etfs or treasury_etfs
  size_pct   shares at the best bid and the best ask, averaged over the step, in percent of the level from 30 to 5
             minutes before the hour
  spread_bp  best ask minus best bid, averaged over the step, in basis points of the mid price
  cost_bp    what a trade of one million dollars pays against the mid price at the start of the step, in basis
             points. Only for 13:00 and 14:00.

Each number is the median over the funds of the group that have a value. A fund has no cost when its book holds
less than one million dollars on one side. The script prints how often that happens.

The median of three funds is the number of one of them. A spread of one cent, written in basis points with three
digits, gives the price of that fund to a few cents. So the spread and the cost of the group of three are written
with one digit only. The median of ten funds is the mean of two of them and keeps its digits.
"""
import csv
import sys

import numpy as np

GROUPS = {"ten_etfs": ["QQQ", "SPY", "IWM", "TLT", "IEF", "SHY", "HYG", "GLD", "XLF", "KRE"],
          "treasury_etfs": ["TLT", "IEF", "SHY"]}
MEASURES = ("size_pct", "spread_bp", "cost_bp")
DIGITS = {"ten_etfs": {"size_pct": 2, "spread_bp": 3, "cost_bp": 3},        # the digits that are written
          "treasury_etfs": {"size_pct": 2, "spread_bp": 1, "cost_bp": 1}}


def read(paths):
    """{(day, hour, second): {symbol: {column: value}}} from the private tables."""
    table = {}
    for path in paths:
        with open(path, newline="") as fh:
            for row in csv.DictReader(fh):
                cell = table.setdefault((row["day"], int(row["hour"]), int(row["second"])), {})
                cell[row["symbol"]] = {name: float(row[name]) if row[name] != "" else np.nan for name in MEASURES}
    return table


def medians(table):
    """The rows of the public table, and the cells in which a fund of a group had no cost at 13:00 or 14:00."""
    rows, empty = [], []
    for (day, hour, second), cell in sorted(table.items()):
        for group, funds in GROUPS.items():
            row = [day, hour, second, group]
            for name in MEASURES:
                values = np.array([cell[fund][name] for fund in funds])
                have = values[~np.isnan(values)]
                row.append(f"{np.median(have):.{DIGITS[group][name]}f}" if len(have) else "")
                if name == "cost_bp" and 0 < len(have) < len(values):
                    empty.append((day, hour, second, group, len(values) - len(have)))
            rows.append(row)
    return rows, empty


def main(out, paths):
    rows, empty = medians(read(paths))
    with open(out, "w", newline="") as fh:
        table = csv.writer(fh, lineterminator="\n")
        table.writerow(["day", "hour", "second", "group"] + list(MEASURES))
        table.writerows(rows)
    days = sorted({row[0] for row in rows})
    print(f"{len(rows)} rows for {len(days)} days written to {out}")
    print(f"cells in which a fund had no cost and the median is taken over the others: {len(empty)}")
    for day, hour, second, group, missing in empty:
        print(f"  {day} {hour}:00 second {second:5d} {group}: {missing} fund without a cost")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
