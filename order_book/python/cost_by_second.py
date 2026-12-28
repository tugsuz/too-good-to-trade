"""Writes the cost of a trade of one million dollars for every second of the minute before and after 14:00.

Usage:  python3 python/cost_by_second.py REPORTS/cost_by_second.csv ENGINE_FOLDER 20190130 20191030 20251210 ...

ENGINE_FOLDER holds DAY.path.snapshots.csv, the dense snapshots around 14:00 (fed_day_against_ordinary_days.py --path-run).
REPORTS is the folder with the reports of the days (report_DAY_summary.csv, written by run_day.py). Both stay outside
the repository. The usual cost of a day comes from its report: the median over 11:00, 12:00, 13:00 and 15:00 of the
cost one minute before the hour, the same as in three_fed_days.py. The table that is written holds no row for a single
symbol, so it is copied to results/cost_by_second.csv.

The table holds only medians over the ten funds:
  day          the day
  second       seconds from 14:00:00
  cost_bp      cost against the mid price, the mean of buying and selling, in basis points
  times_usual  cost_bp divided by the usual cost of that day
"""
import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fed_day_against_ordinary_days as day_tools  # noqa: E402
import slow_reference as ref  # noqa: E402
import three_fed_days  # noqa: E402

FUNDS = ref.SYMBOLS[:10]
SECONDS = range(-60, 61)


def by_second(path):
    """The median cost over the ten funds for every second."""
    T, levels = ref.clock(14), {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            second, part = divmod(int(row["time_ns"]) - T, ref.NS)
            if part == 0 and -60 <= second <= 60 and row["symbol"] in FUNDS:
                sides = levels.setdefault((second, row["symbol"]), ([], []))
                sides[0 if row["side"] == "B" else 1].append((int(row["price"]), int(row["shares"])))
    return [float(np.nanmedian([day_tools.cost(*levels.get((s, f), ([], []))) for f in FUNDS])) for s in SECONDS]


def usual(report):
    """The cost one minute before 11:00, 12:00, 13:00 and 15:00: the median over the funds, then over the four hours."""
    with open(report, newline="") as fh:
        rows = {(r["symbol"], r["T"]): float(r["cost_1m_-60s_bp"]) for r in csv.DictReader(fh)}
    return float(np.median([np.nanmedian([rows[f, h] for f in FUNDS]) for h in three_fed_days.QUIET]))


def main(out, folder, days):
    with open(out, "w", newline="") as fh:
        table = csv.writer(fh, lineterminator="\n")
        table.writerow(["day", "second", "cost_bp", "times_usual"])
        for day in days:
            level = usual(os.path.join(os.path.dirname(os.path.abspath(out)), f"report_{day}_summary.csv"))
            for second, value in zip(SECONDS, by_second(os.path.join(folder, day + ".path.snapshots.csv"))):
                table.writerow([f"{day[:4]}-{day[4:6]}-{day[6:]}", second, f"{value:.2f}", f"{value / level:.2f}"])


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
