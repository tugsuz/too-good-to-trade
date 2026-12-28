"""Compares one Fed day with ordinary days of the same weeks, around 14:00.

Usage:  python3 python/fed_day_against_ordinary_days.py --path-run DAY_FILE ENGINE_PREFIX
            runs the engine once more with a dense set of snapshots and keeps ENGINE_PREFIX.path.snapshots.csv
        python3 python/fed_day_against_ordinary_days.py --compare OUT "FED LABEL|ENGINE_PREFIX" "LABEL|ENGINE_PREFIX" ...
            writes OUT_tables.md, OUT.png, OUT_auctions.png, OUT_note.png and OUT_path.csv

The first day after OUT is the Fed day, all others are ordinary days. A third part names a scheduled event at 13:00 on
that day, for example "8 December 2025|out/20251208|3-year note auction". For each day the script needs the output
files of an engine run with the standard options (python/run_day.py) and the dense snapshots of --path-run.
DAY_FILE may be the whole day or a file with only the 13 symbols (tools/filter_itch.c). OUT.* hold only computed numbers.

Measures, all from the Nasdaq book alone:
  depth    shares at the best bid and the best ask, averaged over time, as a share of the level from T - 30 to T - 5 minutes
  spread   best ask minus best bid, averaged over time, in basis points of the mid price
  cost     what a trade of one million dollars pays against the mid price, the mean of buying and selling, in basis points
  gain     for executed resting orders: the mid price some time after the execution against the price of the execution,
           in basis points, weighted by dollars. Plus means that the resting order was ahead. No fees and rebates.
A number for a day is the median over ten funds, except the gain, which pools the executions of the ten funds,
and the tables about auctions, which use the median of the three Treasury funds.
"""
import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slow_reference as ref  # noqa: E402
import streams  # noqa: E402

NS = ref.NS
FUNDS = ref.SYMBOLS[:10]
TREASURY = ("TLT", "IEF", "SHY")
T14 = ref.clock(14)
BINS = np.arange(-600, 1201, 10)                                       # edges of the 10-second windows, seconds from 14:00
SNAPS = sorted(set(range(-600, 1201, 10)) | set(range(-60, 61)))       # times of the dense snapshots, seconds from 14:00
MID_OFFSETS = (-0.1, 0.005, 0.1, 1.0, 10.0, 60.0)                      # times at which the mid price is read
GAIN_WINDOWS = ((-60, 0), (0, 10), (10, 60), (0, 60), (60, 300))
GAIN_DELAYS = (1, 10, 60)


def path_run(day_file, prefix, engine):
    """Runs the engine with the standard options and the dense snapshots, and keeps only the snapshots."""
    extra = [T14 + s * NS for s in SNAPS if T14 + s * NS not in ref.SNAPS]
    streams.run_engine(day_file, prefix + ".path", engine=engine, extra=["--snapshots", ",".join(streams.clock_text(t) for t in extra)])
    for ending in (".quotes.bin", ".executions.bin", ".activity.bin", ".trace.bin", ".summary.txt"):
        os.remove(prefix + ".path" + ending)


def integral(t, total, x):
    """A running total that grows evenly between two rows, read at the times x."""
    j = np.clip(np.searchsorted(t, x, side="right") - 1, 0, len(t) - 1)
    end = np.r_[t[1:], ref.CLOSE][j]
    return total[j] + (total[j + 1] - total[j]) * (x - t[j]) / np.maximum(end - t[j], 1)


def cost(bids, asks, dollars=1e6):
    """Mean cost of buying and selling this many dollars, in basis points of the mid price. nan: the book holds less."""
    if not bids or not asks:
        return np.nan
    mid, total = (bids[0][0] + asks[0][0]) / 2, 0.0
    for levels, sign in ((asks, 1.0), (bids, -1.0)):
        need, paid, got = dollars * 10000.0, 0.0, 0.0
        for price, shares in levels:
            use = min(shares, (need - paid) / price)
            paid, got = paid + use * price, got + use
            if paid >= need - 1e-6:
                break
        if paid < need - 1e-6:
            return np.nan
        total += sign * (paid / got - mid) / mid * 1e4
    return total / 2


def measure(prefix):
    """Everything the comparison needs from one day, for each symbol."""
    day = {}
    for b in streams.books_from_engine(prefix).values():
        t, bid, ask, bid_size, ask_size = b.q
        ok = (bid > 0) & (ask > bid)
        mid = (bid + ask) / 2.0
        length = np.diff(np.r_[t, ref.CLOSE]).astype(float) * ok
        totals = {k: np.r_[0.0, np.cumsum(length * v)] for k, v in
                  (("time", 1.0), ("size", bid_size + ask_size), ("spread", ask - bid), ("mid", mid))}

        def over(name, edges):
            return np.diff(integral(t, totals[name], edges))

        def mid_at(x):
            j = np.clip(np.searchsorted(t, x, side="right") - 1, 0, len(t) - 1)
            return np.where(ok[j], mid[j], np.nan)

        out = {"windows": {}}
        for hour in ref.HOURS:
            T = ref.clock(hour)
            base = np.array([T - 1800 * NS, T - 300 * NS])
            level = float((over("size", base) / over("time", base))[0])
            edges = T + BINS * NS
            with np.errstate(invalid="ignore", divide="ignore"):
                out["windows"][hour] = {"depth": over("size", edges) / over("time", edges) / level,
                                        "spread": over("spread", edges) / over("mid", edges) * 1e4}
                for name, a, e in (("depth_last_10s", -10, -1), ("depth_last_5s", -5, 0), ("depth_1m_to_5m", 60, 300)):
                    w = np.array([T + a * NS, T + e * NS])
                    out["windows"][hour][name] = float((over("size", w) / over("time", w))[0]) / level
            out["windows"][hour]["trades_10ms"] = int(((b.f[0] >= T) & (b.f[0] < T + 10_000_000)).sum())
            out["windows"][hour]["trades"] = np.histogram(b.f[0], bins=edges)[0]
        out["mid"] = mid_at(T14 + (np.array(MID_OFFSETS) * NS).astype(np.int64))
        ft, side, price, shares, age, printable = b.f
        keep = (printable == 1) & (ft >= T14 - 60 * NS) & (ft < T14 + 300 * NS)
        when, sign = ft[keep], np.where(side[keep] == ref.BUY, 1.0, -1.0)
        out["fills"] = {"second": (when - T14) / NS, "dollars": shares[keep] * price[keep] / 1e4, "age": age[keep] / NS, "bid": sign > 0}
        after = ft[(ft >= T14) & (ft < T14 + 60 * NS)]
        away = np.flatnonzero(np.abs(mid / float(mid_at(T14 - 1)) - 1) * 1e4 >= 2.0)
        away = away[(t[away] >= T14) & ok[away]]
        out["start"] = {"first_trade_ms": (after[0] - T14) / 1e6 if len(after) else np.nan, "trades_10ms": int((after < T14 + 10_000_000).sum()),
                        "trades_1s": int((after < T14 + NS).sum()), "away_ms": (t[away[0]] - T14) / 1e6 if len(away) else np.nan}
        for d in GAIN_DELAYS:
            out["fills"][d] = sign * (mid_at(when + d * NS) - price[keep]) / mid_at(when) * 1e4
        day[b.sym] = out
    levels, wanted = {}, set(SNAPS)
    with open(prefix + ".path.snapshots.csv", newline="") as fh:
        for row in csv.DictReader(fh):
            second, part = divmod(int(row["time_ns"]) - T14, NS)
            if part != 0 or second not in wanted:
                continue
            sides = levels.setdefault((row["symbol"], second), ([], []))
            sides[0 if row["side"] == "B" else 1].append((int(row["price"]), int(row["shares"])))
    for (symbol, second), (bids, asks) in levels.items():
        day[symbol].setdefault("cost", {})[second] = cost(bids, asks)
    return day


def middle(day, pick):
    """Median over the ten funds."""
    return np.nanmedian(np.array([pick(day[s]) for s in FUNDS], dtype=float), axis=0)


def gain(day, a, e, delay, symbols=FUNDS, bid=None):
    """Pooled gain of executed resting orders with fills from a to e seconds, the number of executions and the dollars.

    bid: True takes only resting buy orders, False only resting sell orders, None both."""
    total = dollars = 0.0
    n = 0
    for s in symbols:
        f = day[s]["fills"]
        m = (f["second"] >= a) & (f["second"] < e) & ~np.isnan(f[delay])
        if bid is not None:
            m &= f["bid"] == bid
        total += float((f["dollars"][m] * f[delay][m]).sum())
        dollars += float(f["dollars"][m].sum())
        n += int(m.sum())
    return (total / dollars if dollars else np.nan), n, dollars


def compare(out, days):
    parts = [(d + "||").split("|")[:3] for d in days]
    labels = [p[0] for p in parts]
    data = [measure(p[1]) for p in parts]
    events = {(i, 13): p[2] for i, p in enumerate(parts) if p[2]}
    events[0, 14] = "Fed statement"
    fed, rest = data[0], data[1:]
    L = []
    say = L.append

    def row(name, value, form):
        v = [form.format(value(d)) for d in rest]
        x = sorted(value(d) for d in rest)
        return f"| {name} | {form.format(value(fed))} | {form.format(float(np.median(x)))} | {form.format(x[0])} to {form.format(x[-1])} |", v

    say("Made by `python/fed_day_against_ordinary_days.py`. The measures are explained at the top of that file.\n")
    say(f"Fed day: {labels[0]}. Ordinary days: {'; '.join(labels[1:])}.\n")
    say("## Table A. Around 14:00, medians over ten funds\n")
    say("| | Fed day | Ordinary days, median | Ordinary days, range |")
    say("|---|---|---|---|")
    W = lambda key: (lambda d: float(middle(d, lambda s: s["windows"][14][key])))
    C = lambda second: (lambda d: float(middle(d, lambda s: s["cost"][second])))
    B = lambda key, second: (lambda d: float(middle(d, lambda s: s["windows"][14][key][int(np.flatnonzero(BINS == second)[0])])))
    for name, value, form in [("Depth, 5 minutes before (10-second window)", B("depth", -300), "{:.0%}"), ("Depth, 2 minutes before", B("depth", -120), "{:.0%}"),
                              ("Depth, 1 minute before", B("depth", -60), "{:.0%}"), ("Depth, 10 seconds to 1 second before", W("depth_last_10s"), "{:.0%}"),
                              ("Depth, last 5 seconds", W("depth_last_5s"), "{:.0%}"), ("Depth, first 10 seconds after", B("depth", 0), "{:.0%}"),
                              ("Depth, 1 to 5 minutes after", W("depth_1m_to_5m"), "{:.0%}"), ("Depth, 10 minutes after", B("depth", 600), "{:.0%}"),
                              ("Spread, last 10 seconds, bp", B("spread", -10), "{:.2f}"), ("Spread, first 10 seconds after, bp", B("spread", 0), "{:.2f}"),
                              ("Cost, 5 minutes before, bp", C(-300), "{:.1f}"), ("Cost, 1 minute before", C(-60), "{:.1f}"), ("Cost, 10 seconds before", C(-10), "{:.1f}"),
                              ("Cost, 1 second before", C(-1), "{:.1f}"), ("Cost, 1 second after", C(1), "{:.1f}"), ("Cost, 10 seconds after", C(10), "{:.1f}"),
                              ("Cost, 1 minute after", C(60), "{:.1f}"), ("Cost, 5 minutes after", C(300), "{:.1f}"), ("Cost, 15 minutes after", C(900), "{:.1f}")]:
        say(row(name, value, form)[0])

    say("\n## Table B. The Fed window among all windows\n")
    say(f"Every day has five windows: 11:00, 12:00, 13:00, 14:00 and 15:00. That makes {5 * len(data)} windows, and one of them holds a Fed release.\n")
    for name, key in (("Depth, 10 seconds to 1 second before the hour", "depth_last_10s"), ("Depth, 1 to 5 minutes after the hour", "depth_1m_to_5m")):
        cells = sorted((float(middle(d, lambda s: s["windows"][h][key])), h, i) for i, d in enumerate(data) for h in ref.HOURS)
        others = np.array([c[0] for c in cells if c[1:] != (14, 0)])
        say(f"**{name}.** The eight lowest of {len(cells)} windows. The windows without the Fed release have a mean of {others.mean():.0%} and a standard deviation of {others.std(ddof=1) * 100:.0f} points.\n")
        say("| Place | Window | Depth | Scheduled event |")
        say("|---|---|---|---|")
        for k, (value, h, i) in enumerate(cells[:8]):
            say(f"| {k + 1} | {labels[i].split(',')[0]}, {h}:00 | {value:.0%} | {events.get((i, h), 'none')} |")
        say("")
    say("## Table C. The path in 10-second windows\n")
    path = [(int(a), [float(middle(d, lambda s: s["windows"][14]["depth"][k])) for d in data], [float(middle(d, lambda s: s["windows"][14]["spread"][k])) for d in data],
             [float(middle(d, lambda s: s["cost"][int(a)])) for d in data]) for k, a in enumerate(BINS[:-1])]
    below = [a for a, depth, _, _ in path if depth[0] < min(depth[1:])]
    run = [a for a in below if a < 0 and all(b in below for b in range(a, 0, 10))]
    back = [a for a, depth, _, _ in path if a >= 0 and depth[0] >= min(depth[1:])]
    say(f"From {-run[0] if run else 0} seconds before the release until the release, every 10-second window of the Fed day lies below all ordinary days. "
        f"After it, the first window that is back inside the range starts {back[0] if back else 'later than 1200'} seconds after 14:00. "
        f"In the 20 minutes after 14:00, {sum(1 for a in below if a >= 0)} of 120 windows lie below the range.\n")
    say("| Seconds from 14:00 | Depth, Fed day | Ordinary days | Cost at the start of the window, Fed day, bp | Ordinary days |")
    say("|---|---|---|---|---|")
    for a, depth, _, c in path:
        if a in (-600, -300, -240, -180, -150, -120, -90, -60, -30, -20, -10, 0, 10, 20, 30, 60, 120, 180, 300, 600, 900, 1190):
            say(f"| {a:+d} | {depth[0]:.0%} | {min(depth[1:]):.0%} to {max(depth[1:]):.0%} | {c[0]:.1f} | {min(c[1:]):.1f} to {max(c[1:]):.1f} |")

    say("\n## Table D. The first moves\n")
    say("Mid price against the mid price 0.1 seconds before 14:00:00, in basis points. In brackets: the largest move of the same symbol, up or down, over the same time on the ordinary days.\n")
    say("| Symbol | after 5 ms | 100 ms | 1 s | 10 s | 60 s |")
    say("|---|---|---|---|---|---|")
    for s in ref.SYMBOLS:
        moves = [(d[s]["mid"][1:] / d[s]["mid"][0] - 1) * 1e4 for d in data]
        say(f"| {s} | " + " | ".join(f"{moves[0][k]:+.1f} ({max(abs(m[k]) for m in moves[1:]):.1f})" for k in range(len(MID_OFFSETS) - 1)) + " |")

    say("\n## Table E. What executed resting orders made or lost\n")
    say("Ten funds together, in basis points, weighted by dollars. Plus means that the resting order was ahead.\n")
    say("| Executed | Measured after | Fed day (executions) | Ordinary days, median | Ordinary days, range |")
    say("|---|---|---|---|---|")
    for a, e in GAIN_WINDOWS:
        for d in GAIN_DELAYS:
            g, n, _ = gain(fed, a, e, d)
            x = sorted(gain(o, a, e, d)[0] for o in rest)
            say(f"| {a} to {e} s | {d} s | {g:+.2f} ({n:,}) | {float(np.median(x)):+.2f} | {x[0]:+.2f} to {x[-1]:+.2f} |")

    say("\n## Table F. The same on the Fed day, by side\n")
    say("Gain after 60 seconds. Resting buy orders are ahead when the price rises, resting sell orders when it falls.\n")
    say("| Executed | Resting buy orders, bp (million dollars) | Resting sell orders, bp (million dollars) | Both |")
    say("|---|---|---|---|")
    for a, e in GAIN_WINDOWS:
        b, o, both = (gain(fed, a, e, 60, bid=side) for side in (True, False, None))
        say(f"| {a} to {e} s | {b[0]:+.1f} ({b[2] / 1e6:.0f}) | {o[0]:+.1f} ({o[2] / 1e6:.0f}) | {both[0]:+.1f} ({both[2] / 1e6:.0f}) |")

    say("\n## Table G. The first trades after 14:00:00 on the Fed day\n")
    say("| Symbol | First trade, ms after 14:00:00 | Trades in the first 10 ms | in the first second | Mid price first 2 bp away, ms |")
    say("|---|---|---|---|---|")
    for s in ref.SYMBOLS:
        x = fed[s]["start"]
        one = lambda v: "after 60 s" if np.isnan(v) else f"{v:,.1f}"
        say(f"| {s} | {one(x['first_trade_ms'])} | {x['trades_10ms']} | {x['trades_1s']} | {one(x['away_ms'])} |")
    quiet = [sum(d[s]["windows"][h]["trades_10ms"] for s in TREASURY) for i, d in enumerate(data) for h in ref.HOURS if (i, h) != (0, 14)]
    say(f"\nTrades of {', '.join(TREASURY)} in the first 10 ms after the hour in the other {len(quiet)} windows, all together: {sum(quiet)}.")

    with_event = [i for i in range(len(data)) if (i, 13) in events]
    without = [i for i in range(len(data)) if (i, 13) not in events]
    treasury = [np.median([d[s]["windows"][13]["depth"] for s in TREASURY], axis=0) for d in data]
    if with_event and without:
        say("\n## Table H. The three Treasury funds around 13:00\n")
        say(f"Depth in 10-second windows, median of {', '.join(TREASURY)}. Competitive bids of these auctions close at 13:00. Days without an auction: {'; '.join(labels[i].split(',')[0] for i in without)}.\n")
        say("| Seconds from 13:00 | " + " | ".join(f"{labels[i].split(',')[0]}, {events[i, 13]}" for i in with_event) + " | Days without, range |")
        say("|---|" + "---|" * (len(with_event) + 1))
        for a in (-300, -120, -60, -30, -10, 0, 10, 30, 60, 80, 90, 100, 110, 120, 150, 180, 240, 300, 420, 590):
            k = int(np.flatnonzero(BINS == a)[0])
            say(f"| {a:+d} | " + " | ".join(f"{treasury[i][k]:.0%}" for i in with_event) + f" | {min(treasury[i][k] for i in without):.0%} to {max(treasury[i][k] for i in without):.0%} |")
        k = int(np.flatnonzero(BINS == 120)[0])
        count = lambda i, k: int(sum(data[i][s]["windows"][13]["trades"][k] for s in ("TLT", "IEF")))
        say(f"\nTrades of TLT and IEF in the ten seconds before 13:02:00: {', '.join(str(count(i, k - 1)) for i in with_event)}. In the ten seconds after: {', '.join(str(count(i, k)) for i in with_event)}. The order is that of the columns.")
        draw_auctions(out + "_auctions.png", treasury, with_event, without, labels, events)
        draw_note(out + "_note.png", np.array([middle(d, lambda s: s["windows"][14]["depth"]) for d in data]), np.array(treasury), with_event, without)

    with open(out + "_tables.md", "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    with open(out + "_path.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["second_from_14_00", "days", "depth_fed_day", "depth_ordinary_lowest", "depth_ordinary_median", "depth_ordinary_highest",
                    "spread_bp_fed_day", "spread_bp_ordinary_median", "cost_bp_fed_day", "cost_bp_ordinary_lowest", "cost_bp_ordinary_median", "cost_bp_ordinary_highest"])
        for a, depth, spread, c in path:
            w.writerow([a, len(data)] + [f"{v:.4f}" for v in (depth[0], min(depth[1:]), np.median(depth[1:]), max(depth[1:]), spread[0], np.median(spread[1:]),
                                                              c[0], min(c[1:]), np.median(c[1:]), max(c[1:]))])
    draw(out + ".png", path, labels, {s: ([float(middle(d, lambda q: q["cost"][s])) for d in data]) for s in SNAPS})
    print("\n".join(L))


def draw(name, path, labels, costs):
    """Two panels: depth and cost around 14:00, the Fed day against the range of the ordinary days."""
    import logging
    import matplotlib
    matplotlib.use("Agg")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # a missing font is no problem, the next one is used
    import matplotlib.pyplot as plt
    blue, ink, soft, band, line, grid = "#257de0", "#191919", "#666666", "#dedede", "#8a8a8a", "#e8e8e8"
    plt.rcParams.update({"font.family": ["Liberation Sans", "Arial", "DejaVu Sans"], "font.size": 11, "text.color": ink, "axes.labelcolor": soft,
                         "xtick.color": soft, "ytick.color": soft})
    fig, axes = plt.subplots(2, 1, figsize=(9, 8.2), gridspec_kw={"hspace": 0.36, "left": 0.07, "right": 0.97, "top": 0.85, "bottom": 0.075})
    seconds = np.array([s for s in sorted(costs) if -60 <= s <= 60])
    minutes = np.array([(a + 5) / 60 for a, *_ in path])
    depth = np.array([d for _, d, _, _ in path]) * 100
    price = np.array([costs[s] for s in seconds])
    n = len(labels) - 1
    count = {5: "five", 6: "six", 7: "seven", 8: "eight"}.get(n, str(n))
    for ax, x, y, title, under, span in (
            (axes[0], minutes, depth, "Shares at the best bid and ask, percent of the level from 13:30 to 13:55", "Minutes from 14:00", (-10, 20)),
            (axes[1], seconds, price, "Cost of trading one million dollars, basis points, one minute before to one minute after", "Seconds from 14:00", (-60, 60))):
        ax.fill_between(x, y[:, 1:].min(1), y[:, 1:].max(1), color=band, lw=0, zorder=1)
        ax.plot(x, np.median(y[:, 1:], 1), color=line, lw=1.4, zorder=2)
        ax.plot(x, y[:, 0], color=blue, lw=2, solid_joinstyle="round", solid_capstyle="round", zorder=4)
        ax.axvline(0, color=soft, lw=1.5, ls=(0, (4, 2.7)), zorder=3)
        ax.set_title(title, loc="left", fontsize=11.5, color=ink, pad=8)
        ax.set_xlabel(under)
        ax.grid(axis="y", color=grid, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#bdbdbd")
        ax.tick_params(length=0)
        ax.set_xlim(*span)
    top, low = axes
    top.set_ylim(0, 20 * np.ceil(depth[:, 1:].max() / 20) + 10)
    top.text(20, top.get_ylim()[1], f"{count.capitalize()} ordinary days: range and median", color=ink, ha="right", va="top")
    k = int(np.argmin(abs(minutes - 5.0)))
    top.text(minutes[k] + 0.25, depth[k, 0] - 7, "Fed day", color=ink, ha="left", va="top")
    top.text(-0.2, 3, "Statement, 14:00", color=soft, ha="right", va="bottom")
    peak = int(np.argmax(price[:, 0]))
    at = int(seconds[peak])
    when = "at 14:00:00" if at == 0 else f"{abs(at)} second{'' if abs(at) == 1 else 's'} {'after' if at > 0 else 'before'}"
    low.set_ylim(0, price[peak, 0] * 1.12)
    low.text(seconds[peak] + 1.6, price[peak, 0], f"{price[peak, 0]:.1f} bp, {when}", color=ink, ha="left", va="center")
    before = int(np.flatnonzero(seconds == -1)[0])
    low.text(-2.4, price[before, 0] + price[peak, 0] * 0.02, f"{price[before, 0]:.1f} bp, 1 second before", color=ink, ha="right", va="bottom")
    fig.text(0.07, 0.957, "Orders leave the book before the Fed statement and come back slowly", fontsize=15, fontweight="bold", color=ink, ha="left")
    fig.text(0.07, 0.926, f"Blue: {labels[0]}. Gray: {count} ordinary days between {labels[1].split(' 2025')[0]} and {labels[-1]}.", fontsize=10.5, color=soft, ha="left")
    fig.text(0.07, 0.902, "Nasdaq book, median of ten funds.", fontsize=10.5, color=soft, ha="left")
    fig.savefig(name, dpi=160)
    plt.close(fig)


def draw_auctions(name, treasury, with_event, without, labels, events):
    """The three Treasury funds around 13:00: days with an auction against days without one."""
    import logging
    import matplotlib
    matplotlib.use("Agg")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    import matplotlib.pyplot as plt
    blue, light, ink, soft, band, line, grid = "#257de0", "#9cc4f0", "#191919", "#666666", "#dedede", "#8a8a8a", "#e8e8e8"
    plt.rcParams.update({"font.family": ["Liberation Sans", "Arial", "DejaVu Sans"], "font.size": 11, "text.color": ink, "axes.labelcolor": soft,
                         "xtick.color": soft, "ytick.color": soft})
    x = (BINS[:-1] + 5) / 60
    keep = (x > -5) & (x < 10)
    y = np.array(treasury) * 100
    fig, ax = plt.subplots(figsize=(9, 5.2), gridspec_kw={"left": 0.07, "right": 0.97, "top": 0.78, "bottom": 0.12})
    ax.fill_between(x[keep], y[without].min(0)[keep], y[without].max(0)[keep], color=band, lw=0, zorder=1)
    for i in with_event:
        ax.plot(x[keep], y[i][keep], color=light, lw=1.1, zorder=3)
    ax.plot(x[keep], np.median(y[with_event], 0)[keep], color=blue, lw=2.4, solid_joinstyle="round", solid_capstyle="round", zorder=5)
    for at, text, side in ((0, "Bids close, 13:00", "right"), (2, "Trades jump, about 13:02", "left")):
        ax.axvline(at, color=soft, lw=1.5, ls=(0, (4, 2.7)), zorder=4)
        ax.text(at + (-0.1 if side == "right" else 0.1), 3, text, color=soft, ha=side, va="bottom", zorder=6)
    top = 20 * np.ceil(max(y[without].max(0)[keep].max(), y[with_event][:, keep].max()) / 20) + 10
    ax.set_ylim(0, top)
    ax.set_xlim(-5, 10)
    ax.text(10, top, f"{len(without)} days without an auction: range", color=ink, ha="right", va="top")
    ax.text(10, 40, f"{len(with_event)} auction days: median and each day", color=ink, ha="right", va="top")
    ax.set_title("Shares at the best bid and ask, percent of the level from 12:30 to 12:55", loc="left", fontsize=11.5, color=ink, pad=8)
    ax.set_xlabel("Minutes from 13:00")
    ax.grid(axis="y", color=grid, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#bdbdbd")
    ax.tick_params(length=0)
    fig.text(0.07, 0.93, "The book of Treasury funds empties at an auction too", fontsize=15, fontweight="bold", color=ink, ha="left")
    fig.text(0.07, 0.88, "Median of TLT, IEF and SHY, Nasdaq book, December 2025.", fontsize=10.5, color=soft, ha="left")
    fig.savefig(name, dpi=160)
    plt.close(fig)


def draw_note(name, fed_path, treasury, with_event, without):
    """The one figure of the note: the Fed statement on the left, the auctions on the right, on the same scale."""
    import logging
    import matplotlib
    matplotlib.use("Agg")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    import matplotlib.pyplot as plt
    blue, light, ink, soft, band, grid = "#257de0", "#9cc4f0", "#191919", "#666666", "#dedede", "#e8e8e8"
    plt.rcParams.update({"font.family": ["Liberation Sans", "Arial", "DejaVu Sans"], "font.size": 12, "text.color": ink, "axes.labelcolor": soft,
                         "xtick.color": soft, "ytick.color": soft})
    x = (BINS[:-1] + 5) / 60
    keep = (x > -5) & (x < 10)
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.45), sharey=True, gridspec_kw={"left": 0.05, "right": 0.985, "top": 0.905, "bottom": 0.155, "wspace": 0.07})
    top = 140
    panels = ((axes[0], "Fed statement, 10 December 2025", "Minutes from 14:00", fed_path[1:] * 100, [fed_path[0] * 100], f"{len(fed_path) - 1} other days, range", "Statement"),
              (axes[1], f"{len(with_event)} Treasury auctions, December 2025", "Minutes from 13:00", treasury[without] * 100, list(treasury[with_event] * 100),
               f"{len(without)} days without an auction, range", "Bids close"))
    for ax, title, under, quiet, lines, note, mark in panels:
        ax.fill_between(x[keep], quiet.min(0)[keep], quiet.max(0)[keep], color=band, lw=0, zorder=1)
        if len(lines) > 1:
            for y in lines:
                ax.plot(x[keep], y[keep], color=light, lw=1.1, zorder=3)
        ax.plot(x[keep], np.median(lines, 0)[keep], color=blue, lw=2.4, solid_joinstyle="round", solid_capstyle="round", zorder=5)
        ax.axvline(0, color=soft, lw=1.5, ls=(0, (4, 2.7)), zorder=4)
        ax.text(-0.15, 4, mark, color=soft, ha="right", va="bottom")
        ax.text(9.95, top - 1, note, color=soft, ha="right", va="top")
        ax.set_title(title, loc="left", fontsize=13, fontweight="bold", color=ink, pad=7)
        ax.set_xlabel(under, labelpad=3)
        ax.set_xlim(-5, 10)
        ax.set_ylim(0, top)
        ax.set_yticks([0, 50, 100], ["0", "50", "100%"])
        ax.grid(axis="y", color=grid, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#bdbdbd")
        ax.tick_params(length=0)
    axes[1].text(9.95, 38, "median and each auction", color=blue, ha="right", va="top")
    fig.savefig(name, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--path-run":
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path_run(sys.argv[2], sys.argv[3], os.path.join(here, "build", "itch_engine"))
    elif len(sys.argv) >= 5 and sys.argv[1] == "--compare":
        compare(sys.argv[2], sys.argv[3:])
    else:
        sys.exit(__doc__)
