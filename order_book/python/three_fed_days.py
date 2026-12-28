"""Puts the Fed days side by side at 14:00, in plain numbers and against the usual level of the same day.

Usage:  python3 python/three_fed_days.py REPORTS/fed_days_side_by_side.md 20190130 20191030 20251210

REPORTS is the folder with the reports of the days (report_DAY_summary.csv, written by run_day.py). The script reads
only those files and writes its table next to them. Keep that folder outside the repository: the reports name single
symbols with prices. Every number is the median over the ten funds, Nasdaq book alone.
The usual level of a day is the median over 11:00, 12:00, 13:00 and 15:00 of the same measure, taken one minute
before the hour for the cost. Prices and sizes change over the years, so days of different years should be compared
by the lines that divide by the usual level.
"""
import csv
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slow_reference as ref  # noqa: E402

FUNDS = ref.SYMBOLS[:10]
QUIET = ("11:00", "12:00", "13:00", "15:00")


def number(text):
    return None if text in ("", "nan") else float(text)


def main(out, days):
    folder = os.path.dirname(os.path.abspath(out))
    table = {}
    for day in days:
        with open(os.path.join(folder, f"report_{day}_summary.csv"), newline="") as fh:
            rows = {(r["symbol"], r["T"]): r for r in csv.DictReader(fh)}

        def middle(column, hour="14:00", rows=rows):  # rows=rows keeps the rows of this day, not of the last one
            return statistics.median(v for v in (number(rows[s, hour][column]) for s in FUNDS) if v is not None)

        usual_cost = statistics.median(middle("cost_1m_-60s_bp", h) for h in QUIET)
        table[day] = (middle, usual_cost)
    lines = ["Made by `python/three_fed_days.py` from the reports of the days. Medians over ten funds, clock times.\n",
             "| | " + " | ".join(f"{int(d[6:])} {('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December')[int(d[4:6]) - 1]} {d[:4]}" for d in days) + " |",
             "|---|" + "---|" * len(days)]

    def row(name, value):
        lines.append(f"| {name} | " + " | ".join(value(*table[d]) for d in days) + " |")

    row("Depth, 10 seconds to 1 second before 14:00", lambda m, u: f"{m('depth_last_10s'):.0%}")
    row("Depth, 1 to 10 seconds after", lambda m, u: f"{m('depth_1s_to_10s'):.0%}")
    row("Depth, 1 to 5 minutes after", lambda m, u: f"{m('depth_1m_to_5m'):.0%}")
    row("Spread from 13:30 to 13:55, bp", lambda m, u: f"{m('spread_before_bp'):.1f}")
    row("Spread, 1 to 10 seconds after, bp", lambda m, u: f"{m('spread_1s_to_10s_bp'):.1f}")
    row("Usual cost of one million dollars on that day, bp", lambda m, u: f"{u:.1f}")
    for name, column in (("1 minute before", "cost_1m_-60s_bp"), ("1 second before", "cost_1m_-1s_bp"), ("10 seconds after", "cost_1m_+10s_bp"), ("5 minutes after", "cost_1m_+300s_bp")):
        row(f"Cost {name}, bp (times the usual cost)", lambda m, u, c=column: f"{m(c):.1f} ({m(c) / u:.1f} times)")
    row("Move of the mid price in the first minute, bp", lambda m, u: f"{m('move_60s_bp'):.1f}")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
