"""Writes the paths around every full hour in 10-second steps, for each symbol, as one table for a web page.

Usage:  python3 python/export_paths.py OUT.csv "2025-12-10|DAY_FILE|ENGINE_PREFIX" ...

DAY_FILE is needed once more, because the cost at 13:00 needs its own snapshots of the book. It may be the whole day
or a file with only the 13 symbols (tools/filter_itch.c). ENGINE_PREFIX names the output files of an engine run with the
standard options and with the dense snapshots around 14:00 (fed_day_against_ordinary_days.py --path-run).

The table holds only relative numbers, no price and no number of shares:
  second     start of the 10-second step, in seconds from the full hour
  size_pct   shares at the best bid and the best ask, averaged over the step, in percent of the level from 30 to 5 minutes before the hour
  spread_bp  best ask minus best bid, averaged over the step, in basis points of the mid price
  trades     number of executions of resting orders in the step
  move_bp    mid price at the end of the step against the mid price just before the hour, in basis points
  cost_bp    what a trade of one million dollars pays against the mid price at the start of the step, in basis points.
             Only for 13:00 and 14:00. Empty: the book holds less than one million dollars.
"""
import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fed_day_against_ordinary_days as day_tools  # noqa: E402
import slow_reference as ref  # noqa: E402
import streams  # noqa: E402

NS = ref.NS
STEPS = np.arange(-600, 1201, 10)


def costs(path, hour):
    """Cost of one million dollars for each symbol and second, from a file of snapshots."""
    T, wanted, levels = ref.clock(hour), set(STEPS.tolist()), {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            second, part = divmod(int(row["time_ns"]) - T, NS)
            if part == 0 and second in wanted:
                sides = levels.setdefault((row["symbol"], second), ([], []))
                sides[0 if row["side"] == "B" else 1].append((int(row["price"]), int(row["shares"])))
    return {key: day_tools.cost(*sides) for key, sides in levels.items()}


def snapshots_at_13(day_file, prefix, engine="build/itch_engine"):
    """One more run of the engine that keeps only the snapshots around 13:00."""
    times = [ref.clock(13) + int(s) * NS for s in STEPS]
    extra = [t for t in times if t not in ref.SNAPS]
    streams.run_engine(day_file, prefix + ".path13", engine=engine, extra=["--snapshots", ",".join(streams.clock_text(t) for t in sorted(set(extra) | set(ref.SNAPS)))])
    for ending in (".quotes.bin", ".executions.bin", ".activity.bin", ".trace.bin", ".summary.txt"):
        os.remove(prefix + ".path13" + ending)
    return prefix + ".path13.snapshots.csv"


def rows_of_day(day, day_file, prefix):
    cost = {13: costs(snapshots_at_13(day_file, prefix), 13), 14: costs(prefix + ".path.snapshots.csv", 14)}
    for b in streams.books_from_engine(prefix).values():
        t, bid, ask, bid_size, ask_size = b.q
        ok = (bid > 0) & (ask > bid)
        mid = (bid + ask) / 2.0
        length = np.diff(np.r_[t, ref.CLOSE]).astype(float) * ok
        totals = {k: np.r_[0.0, np.cumsum(length * v)] for k, v in
                  (("time", 1.0), ("size", bid_size + ask_size), ("spread", ask - bid), ("mid", mid))}

        def over(name, edges):
            return np.diff(day_tools.integral(t, totals[name], edges))

        def mid_at(x):
            j = np.clip(np.searchsorted(t, x, side="right") - 1, 0, len(t) - 1)
            return np.where(ok[j], mid[j], np.nan)

        for hour in ref.HOURS:
            T = ref.clock(hour)
            base = np.array([T - 1800 * NS, T - 300 * NS])
            level = float((over("size", base) / over("time", base))[0])
            edges = T + STEPS * NS
            size = over("size", edges) / over("time", edges) / level * 100
            spread = over("spread", edges) / over("mid", edges) * 1e4
            move = (mid_at(edges[1:] - 1) / float(mid_at(np.array([T - 1]))[0]) - 1) * 1e4
            trades = np.histogram(b.f[0], bins=edges)[0]
            for k, second in enumerate(STEPS[:-1].tolist()):
                c = cost[hour].get((b.sym, second), np.nan) if hour in cost else np.nan
                yield [day, hour, b.sym, second, f"{size[k]:.1f}", f"{spread[k]:.2f}", int(trades[k]), f"{move[k]:.1f}", "" if np.isnan(c) else f"{c:.2f}"]


def main():
    with open(sys.argv[1], "w", newline="") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(["day", "hour", "symbol", "second", "size_pct", "spread_bp", "trades", "move_bp", "cost_bp"])
        for part in sys.argv[2:]:
            day, day_file, prefix = part.split("|")
            n = 0
            for row in rows_of_day(day, day_file, prefix):
                out.writerow(row)
                n += 1
            print(day, n, "rows", flush=True)


if __name__ == "__main__":
    main()
