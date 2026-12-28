"""Puts several days side by side at 14:00, the time of a Fed release.

Usage:  python3 python/compare_days.py OUT.md "LABEL|ENGINE_PREFIX|REPORT_SUMMARY.csv" ...

For each day it needs the output files of the engine (ENGINE_PREFIX) and the summary table that
fed_day_report.py wrote (REPORT_SUMMARY.csv). It writes one Markdown file with four tables:
  1. liquidity of the ten funds around 14:00, as medians
  2. the same measure at the other clock times, to see what an ordinary hour looks like
  3. the start of the reaction, to the millisecond
  4. what executed resting orders made or lost after one second
"""
import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slow_reference as ref  # noqa: E402
import streams  # noqa: E402

FUNDS = ref.SYMBOLS[:10]
STOCKS = ref.SYMBOLS[10:]
T14 = ref.clock(14)
MS = 1_000_000


def read_table(path):
    rows = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append({k: (v if k in ("symbol", "T") else (float(v) if v not in ("", "nan") else float("nan"))) for k, v in row.items()})
    return rows


def median(rows, column, hour, symbols=FUNDS):
    values = [r[column] for r in rows if r["T"] == hour and r["symbol"] in symbols and r[column] == r[column]]
    return float(np.median(values)) if values else float("nan")


def onset(prefix):
    """Looks at the trace window (13:59:58 to 14:00:05) of all chosen symbols together.

    The start of a burst is the first millisecond that holds at least 20 messages and is followed
    by at least 100 messages in the next 10 milliseconds. On a Fed day this is the start of the
    reaction. An ordinary day can have a burst too, so the table also says how many symbols take part.
    """
    day = streams.Day(prefix)
    names = {locate: symbol for symbol, locate in day.symbols().items()}
    times = day.trace["time"].astype(np.int64)
    locates = day.trace["locate"]
    types = day.trace["type"]
    second = lambda a, b: int(((times >= T14 + a * ref.NS) & (times < T14 + b * ref.NS)).sum())
    out = {"second_before_hour": second(-1, 0), "second_after_hour": second(0, 1), "second_after_that": second(1, 2), "found": False}
    per_ms = np.bincount((times - streams.TRACE_FROM) // MS, minlength=7000)
    total = np.concatenate([[0], np.cumsum(per_ms)])
    index = np.arange(len(per_ms))
    next_10 = total[np.minimum(index + 11, len(per_ms))] - total[index + 1]  # messages in the 10 ms after each millisecond
    found = np.flatnonzero((per_ms >= 20) & (next_10 >= 100))
    if len(found) == 0:
        return out
    start_ms = streams.TRACE_FROM + int(found[0]) * MS
    start = int(times[times >= start_ms][0])  # the first message of that millisecond
    earlier = times[times < start]
    first, first_execution = {}, {}
    for t, loc, kind in zip(times[times >= start], locates[times >= start], types[times >= start]):
        first.setdefault(names[int(loc)], int(t))
        if chr(kind) in "ECP":
            first_execution.setdefault(names[int(loc)], int(t))
    symbols_within = lambda ms: sum(1 for t in first.values() if t < start + ms * MS)
    out.update({"found": True, "start": start, "seconds_after_hour": (start - T14) / ref.NS,
                "messages_in_first_ms": int(((times >= start) & (times < start + MS)).sum()),
                "messages_in_10_ms": int(((times >= start) & (times < start + 10 * MS)).sum()),
                "messages_in_10_ms_before": int(((times >= start - 10 * MS) & (times < start)).sum()),
                "silence_before_ms": (start - int(earlier[-1])) / MS if len(earlier) else float("nan"),
                "symbols_within_2_ms": symbols_within(2), "symbols_within_20_ms": symbols_within(20),
                "first_message": sorted(first.items(), key=lambda item: item[1]),
                "first_execution": sorted(first_execution.items(), key=lambda item: item[1])})
    return out


def main(out, days):
    days = [dict(zip(("label", "prefix", "table"), d.split("|"))) for d in days]
    for d in days:
        d["rows"] = read_table(d["table"])
        d["onset"] = onset(d["prefix"])
    L = []
    say = L.append
    head = "| | " + " | ".join(d["label"] for d in days) + " |"
    rule = "|---|" + "---|" * len(days)

    say("# Days compared at 14:00\n")
    say("Made by `python/compare_days.py` from the output files of the engine. All prices, sizes and costs are those of the Nasdaq book alone.\n")
    say("## 1. Liquidity of the ten funds around 14:00\n")
    say("Medians over " + ", ".join(FUNDS) + ". Depth is the size at the best bid and ask, as a share of its level between 13:30 and 13:55. "
        "Cost is what a trade of one million dollars pays against the mid price, the mean of buying and selling, in basis points.\n")
    say(head)
    say(rule)
    lines = [("Depth in the last 10 seconds before 14:00", "depth_last_10s", "{:.0%}"), ("Depth from 1 to 10 seconds after", "depth_1s_to_10s", "{:.0%}"),
             ("Depth from 1 to 5 minutes after", "depth_1m_to_5m", "{:.0%}"), ("Spread between 13:30 and 13:55, bp", "spread_before_bp", "{:.1f}"),
             ("Spread from 1 to 10 seconds after, bp", "spread_1s_to_10s_bp", "{:.1f}"), ("Cost, 1 minute before", "cost_1m_-60s_bp", "{:.1f}"),
             ("Cost, 1 second before", "cost_1m_-1s_bp", "{:.1f}"), ("Cost, 2 seconds after", "cost_1m_+2s_bp", "{:.1f}"),
             ("Cost, 10 seconds after", "cost_1m_+10s_bp", "{:.1f}"), ("Cost, 1 minute after", "cost_1m_+60s_bp", "{:.1f}"),
             ("Cost, 5 minutes after", "cost_1m_+300s_bp", "{:.1f}"), ("Move of the mid price in the first 10 seconds, bp", "move_10s_bp", "{:.1f}"),
             ("Move of the mid price in the first minute, bp", "move_60s_bp", "{:.1f}")]
    for name, column, form in lines:
        say(f"| {name} | " + " | ".join(form.format(median(d["rows"], column, "14:00")) for d in days) + " |")
    say("\nAll times in this table are clock times. A release does not reach the market at 14:00:00 sharp. First burst of messages after 13:59:58 (part 3): "
        + "; ".join(d["label"] + (f" {d['onset']['seconds_after_hour']:+.3f} seconds from 14:00:00" if d["onset"]["found"] else " none") for d in days)
        + ". So a row such as \"2 seconds after\" can lie before the reaction on one day and after it on another.")

    say("\n## 2. The same hour against the other hours\n")
    say("Depth in the last 10 seconds before each clock time, median of the ten funds. On a day without a release every hour should look alike.\n")
    say(head.replace("| |", "| Clock time |", 1))
    say(rule)
    for hour in ("11:00", "12:00", "13:00", "14:00", "15:00"):
        say(f"| {hour} | " + " | ".join("{:.0%}".format(median(d["rows"], "depth_last_10s", hour)) for d in days) + " |")
    say("\nThe three stocks at 14:00 (" + ", ".join(STOCKS) + "), depth in the last 10 seconds: "
        + "; ".join(d["label"] + " " + ", ".join("{:.0%}".format(median(d["rows"], "depth_last_10s", "14:00", (s,))) for s in STOCKS) for d in days) + ".\n")

    say("## 3. The start of the reaction\n")
    say("All messages of the 13 symbols between 13:59:58 and 14:00:05, counted for each millisecond. A burst starts with the first millisecond "
        "that holds at least 20 messages and is followed by at least 100 messages in the next 10 milliseconds. An ordinary day can have a burst too.\n")
    say(head)
    say(rule)
    shown = lambda key, form: (lambda o: form.format(o[key]) if o["found"] else "none")
    rows = [("Messages in the second before 14:00:00", lambda o: str(o["second_before_hour"])),
            ("Messages from 14:00:00 to 14:00:01", lambda o: str(o["second_after_hour"])),
            ("Messages from 14:00:01 to 14:00:02", lambda o: str(o["second_after_that"])),
            ("The first burst starts at", lambda o: streams.clock_text(o["start"])[:15] if o["found"] else "none"),
            ("Messages in its first millisecond", shown("messages_in_first_ms", "{}")),
            ("Messages in its first 10 milliseconds", shown("messages_in_10_ms", "{}")),
            ("Messages in the 10 milliseconds before it", shown("messages_in_10_ms_before", "{}")),
            ("Time since the last message before it, in milliseconds", shown("silence_before_ms", "{:.3f}")),
            ("Symbols with a message within 2 milliseconds", shown("symbols_within_2_ms", "{} of 13")),
            ("Symbols with a message within 20 milliseconds", shown("symbols_within_20_ms", "{} of 13"))]
    for name, value in rows:
        say(f"| {name} | " + " | ".join(value(d["onset"]) for d in days) + " |")
    say("")
    for d in days:
        o = d["onset"]
        if not o["found"]:
            continue
        say(f"{d['label']}: first message of each symbol from the start of the burst, in milliseconds after it: "
            + ", ".join(f"{s} {(t - o['start']) / MS:.3f}" for s, t in o["first_message"]) + ".\n")
        say(f"{d['label']}: first trade of each symbol from the start of the burst, in milliseconds after it: "
            + ", ".join(f"{s} {(t - o['start']) / MS:.3f}" for s, t in o["first_execution"]) + ".\n")

    say("## 4. What executed resting orders made or lost\n")
    say("For resting orders that were executed between 14:00:00 and 14:00:10: the mid price one second after the execution against the price "
        "of the execution, in basis points, weighted by shares. Plus means that the resting order was ahead. The number of executions is in brackets. "
        "Fees and rebates of the exchange are not counted.\n")
    say(head.replace("| |", "| Symbol |", 1))
    say(rule)
    for symbol in ref.SYMBOLS:
        cells = []
        for d in days:
            row = [r for r in d["rows"] if r["symbol"] == symbol and r["T"] == "14:00"]
            if not row or row[0]["fills_T_to_10s"] == 0 or row[0]["markout_1s_fills_T_to_10s_bp"] != row[0]["markout_1s_fills_T_to_10s_bp"]:
                cells.append("none (0)")
            else:
                cells.append(f"{row[0]['markout_1s_fills_T_to_10s_bp']:+.1f} ({int(row[0]['fills_T_to_10s'])})")
        say(f"| {symbol} | " + " | ".join(cells) + " |")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
