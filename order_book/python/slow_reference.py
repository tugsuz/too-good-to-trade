"""A slow reference in Python for the C++ engine, and the measures around a clock time.

This file has two jobs.

1. build() rebuilds the Nasdaq book of a few symbols from one day of the TotalView-ITCH 5.0 feed.
   It is written for clarity, not for speed, and it shares no code with the engine. The streams
   of the engine must equal the streams of this reference (see check_against_reference.py).
   The input is the feed in its file layout: two bytes of length, then the message. It may be a
   file that holds only the messages of the symbols below, or a full unpacked day, which is slow.

2. report() measures what happens around a few clock times T. 14:00 is the time of a Fed
   release. The other hours are there for comparison. For each symbol it reports:
     - the move of the mid price after T, and the spread before T
     - the spread and the size at the best prices around T
     - what executed resting orders made or lost against the mid price after the execution
       (the markout), also by the age of the order
     - the cost of buying or selling a fixed amount in the book
   fed_day_report.py runs the same measures on the streams of the engine.

Usage:  python3 slow_reference.py day.bin "label" out.txt
            writes out.txt and out_summary.csv (one row for each symbol and clock time)
        python3 slow_reference.py day.bin "label" out.txt SPY 13:55 14:05
            also writes out_SPY_quotes.csv and out_SPY_executions.csv for that window
"""
import mmap
import os
import struct
import sys
import time
from array import array

import numpy as np

NS = 1_000_000_000
INF = 1 << 60
BUY = 66


def clock(h, m=0, s=0.0):
    return int(round((h * 3600 + m * 60 + s) * NS))


OPEN, CLOSE = clock(9, 30), clock(16, 0)
HOURS = (11, 12, 13, 14, 15)
TIMES = [clock(h) for h in HOURS]
SNAP_OFF = (-60.0, -1.0, 0.5, 2.0, 10.0, 60.0, 300.0)
SNAPS = sorted(T + int(o * NS) for T in TIMES for o in SNAP_OFF)
B0 = clock(14) - 2 * NS                     # burst counter: 10 ms bins from 13:59:58 to 14:00:05
SYMBOLS = ("QQQ", "SPY", "IWM", "TLT", "IEF", "SHY", "HYG", "GLD", "XLF", "KRE", "NVDA", "AAPL", "MSFT")


class Book:
    def __init__(self, sym):
        self.sym, self.orders, self.bid, self.ask, self.bb, self.ba = sym, {}, {}, {}, 0, INF
        self.q = [array("q") for _ in range(5)]          # time, best bid, best ask, size at bid, size at ask
        self.f = [array("q") for _ in range(6)]          # time, side of the resting order, price, shares, age, printable
        self.last, self.seeded, self.err, self.k, self.snap, self.odd = None, False, 0, 0, {}, False
        self.cnt = np.zeros((4, 86400), np.int32)        # per second: adds, cancels and deletes, replaces, executions
        self.vol, self.hid = np.zeros(86400, np.int64), np.zeros(86400, np.int64)
        self.burst, self.cross, self.n, self.bt = np.zeros(700, np.int32), [], 0, array("q")


def state(b):
    bb, ba = b.bb, b.ba
    return (bb, ba if ba < INF else 0, b.bid.get(bb, 0) if bb else 0, b.ask.get(ba, 0) if ba < INF else 0)


def rec(b, ts):
    s = state(b)
    if s != b.last:
        b.last = s
        q = b.q
        q[0].append(ts); q[1].append(s[0]); q[2].append(s[1]); q[3].append(s[2]); q[4].append(s[3])


def add(b, side, price, shares):
    if price % 100:
        b.odd = True
    if side == BUY:
        d = b.bid
        d[price] = d.get(price, 0) + shares
        if price > b.bb:
            b.bb = price
    else:
        d = b.ask
        d[price] = d.get(price, 0) + shares
        if price < b.ba:
            b.ba = price


def take(b, side, price, shares):
    if side == BUY:
        d = b.bid
        left = d[price] - shares
        if left > 0:
            d[price] = left
            return
        del d[price]
        if price == b.bb:
            p = price
            if not b.odd:
                for _ in range(40):
                    p -= 100
                    if p in d:
                        b.bb = p
                        return
            b.bb = max(d) if d else 0
    else:
        d = b.ask
        left = d[price] - shares
        if left > 0:
            d[price] = left
            return
        del d[price]
        if price == b.ba:
            p = price
            if not b.odd:
                for _ in range(40):
                    p += 100
                    if p in d:
                        b.ba = p
                        return
            b.ba = min(d) if d else INF


def snapshot(b, cap=6_000_000 * 10000):
    out = []
    for d, rev in ((b.bid, True), (b.ask, False)):
        lv, cum = [], 0
        for p in sorted(d, reverse=rev):
            lv.append((p, d[p]))
            cum += p * d[p]
            if cum >= cap:
                break
        out.append(lv)
    return out


def build(path):
    fh = open(path, "rb")
    mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
    n, i, books, nsnap, fb = len(mm), 0, {}, len(SNAPS), int.from_bytes
    uA = struct.Struct(">H2x6sQcI8sI").unpack_from
    uE = struct.Struct(">H2x6sQI").unpack_from
    uC = struct.Struct(">H2x6sQIQcI").unpack_from
    uD = struct.Struct(">H2x6sQ").unpack_from
    uU = struct.Struct(">H2x6sQQII").unpack_from
    uP = struct.Struct(">H2x6sQcI8sIQ").unpack_from
    uQ = struct.Struct(">H2x6sQ8sIQc").unpack_from
    while i < n:
        ln = (mm[i] << 8) | mm[i + 1]
        p = i + 2
        t = mm[p]
        i = p + ln
        if t == 82:                                          # R: stock directory. Only the chosen symbols get a book.
            sym = mm[p + 11:p + 19].decode().strip()
            if sym in SYMBOLS:
                books[(mm[p + 1] << 8) | mm[p + 2]] = Book(sym)
            continue
        if t not in (65, 70, 69, 67, 88, 68, 85, 80, 81):
            continue
        b = books.get((mm[p + 1] << 8) | mm[p + 2])
        if b is None:
            continue
        ts = fb(mm[p + 5:p + 11], "big")
        b.n += 1
        if not b.seeded and ts >= OPEN:
            b.seeded = True
            s = state(b)
            b.last = s
            q = b.q
            q[0].append(OPEN); q[1].append(s[0]); q[2].append(s[1]); q[3].append(s[2]); q[4].append(s[3])
        while b.k < nsnap and ts >= SNAPS[b.k]:
            b.snap[SNAPS[b.k]] = snapshot(b)
            b.k += 1
        sec = ts // NS
        if B0 <= ts < B0 + 7 * NS:
            b.burst[(ts - B0) // 10_000_000] += 1
            b.bt.append(ts)
        if t == 65 or t == 70:                               # A, F: add an order
            _, _, ref, side, sh, _, px = uA(mm, p + 1)
            side = side[0]
            b.orders[ref] = [side, px, sh, ts]
            add(b, side, px, sh)
            b.cnt[0, sec] += 1
        elif t == 69 or t == 67:                             # E, C: a resting order is executed
            if t == 69:
                _, _, ref, sh = uE(mm, p + 1)
                pr, epx = 1, None
            else:
                _, _, ref, sh, _, flag, epx = uC(mm, p + 1)
                pr = 1 if flag == b"Y" else 0
            o = b.orders.get(ref)
            if o is None:
                b.err += 1
                continue
            f = b.f
            f[0].append(ts); f[1].append(o[0]); f[2].append(o[1] if epx is None else epx); f[3].append(sh); f[4].append(ts - o[3]); f[5].append(pr)
            take(b, o[0], o[1], sh)
            if o[2] <= sh:
                del b.orders[ref]
            else:
                o[2] -= sh
            b.cnt[3, sec] += 1
            if pr:
                b.vol[sec] += sh
        elif t == 88:                                        # X: a part of an order is cancelled
            _, _, ref, sh = uE(mm, p + 1)
            o = b.orders.get(ref)
            if o is None:
                b.err += 1
                continue
            take(b, o[0], o[1], sh)
            if o[2] <= sh:
                del b.orders[ref]
            else:
                o[2] -= sh
            b.cnt[1, sec] += 1
        elif t == 68:                                        # D: an order is deleted
            _, _, ref = uD(mm, p + 1)
            o = b.orders.pop(ref, None)
            if o is None:
                b.err += 1
                continue
            take(b, o[0], o[1], o[2])
            b.cnt[1, sec] += 1
        elif t == 85:                                        # U: an order is replaced (new price or size, new place in the queue)
            _, _, old, new, sh, px = uU(mm, p + 1)
            o = b.orders.pop(old, None)
            if o is None:
                b.err += 1
                continue
            take(b, o[0], o[1], o[2])
            b.orders[new] = [o[0], px, sh, ts]
            add(b, o[0], px, sh)
            b.cnt[2, sec] += 1
        elif t == 80:                                        # P: a trade against an order that was not shown
            _, _, _, _, sh, _, _, _ = uP(mm, p + 1)
            b.hid[sec] += sh
            continue
        else:                                                # Q: a cross (opening, closing)
            _, _, sh, _, px, _, kind = uQ(mm, p + 1)
            b.cross.append((ts, sh, px, kind.decode()))
            continue
        if OPEN <= ts <= CLOSE:
            rec(b, ts)
    return books


def hm(ts):
    return f"{ts // (3600 * NS):02d}:{ts // (60 * NS) % 60:02d}:{ts % (60 * NS) / NS:09.6f}"


def bp(x):
    return "none" if x != x else f"{x:+.2f}"


def report(books, label):
    L = []
    say = L.append
    by = {b.sym: b for b in books.values()}
    say(label)
    say("Times are Eastern. Prices are those of the Nasdaq book alone, not of all exchanges together.")
    say("Markout: for an executed resting order, the mid some time after the fill against the fill price, in basis points,")
    say("weighted by shares. Plus means the resting side is ahead, minus means it lost. Only printable executions of shown orders.")
    say("Exchange fees and rebates are not counted.")
    summary, busiest = [], []
    for sym in SYMBOLS:
        b = by.get(sym)
        if b is None or len(b.q[0]) < 10:
            say(f"\n{sym}: not in the file")
            continue
        q_ts, bid, ask, bsz, asz = (np.frombuffer(a, dtype=np.int64) for a in b.q)
        f_ts, f_side, f_px, f_sh, f_age, f_pr = (np.frombuffer(a, dtype=np.int64) for a in b.f)
        ok = (bid > 0) & (ask > bid)
        mid = (bid + ask) / 2.0
        crossed = int(((bid > 0) & (ask > 0) & (ask <= bid) & (q_ts > OPEN) & (q_ts < CLOSE)).sum())

        def mid_at(t):
            j = np.searchsorted(q_ts, t, side="right") - 1
            jj = np.clip(j, 0, len(q_ts) - 1)
            return np.where((j >= 0) & ok[jj], mid[jj], np.nan)

        def tw(a, e):
            j0 = max(int(np.searchsorted(q_ts, a, side="right")) - 1, 0)
            j1 = max(int(np.searchsorted(q_ts, e, side="left")), j0 + 1)
            idx = np.arange(j0, j1)
            st = np.maximum(q_ts[idx], a)
            en = np.minimum(np.r_[q_ts[idx[1:]], e], e)
            du = (en - st).astype(float)
            m = ok[idx] & (du > 0)
            if not m.any():
                return np.nan, np.nan, np.nan
            w = du[m]
            sp = ((ask - bid)[idx][m] * w).sum() / w.sum()
            return sp / 100.0, ((bsz + asz)[idx][m] * w).sum() / w.sum(), sp / ((mid[idx][m] * w).sum() / w.sum()) * 1e4

        def markout(a, e, delta, lo=0, hi=INF):
            m = (f_ts >= a) & (f_ts < e) & (f_pr == 1) & (f_age >= lo) & (f_age < hi) & (f_ts >= OPEN) & (f_ts + delta <= CLOSE)
            if not m.any():
                return np.nan, 0, 0
            sg = np.where(f_side[m] == BUY, 1.0, -1.0)
            mk = sg * (mid_at(f_ts[m] + delta) - f_px[m]) / mid_at(f_ts[m]) * 1e4
            w = f_sh[m].astype(float)
            g = ~np.isnan(mk)
            return ((mk[g] * w[g]).sum() / w[g].sum() if g.any() else np.nan), int(m.sum()), int(f_sh[m].sum())

        def cost(snap, dollars):
            bids, asks = snap
            if not bids or not asks:
                return np.nan, np.nan
            m0 = (bids[0][0] + asks[0][0]) / 2.0
            out = []
            for lv, sign in ((asks, 1.0), (bids, -1.0)):
                need, paid, got = dollars * 10000.0, 0.0, 0.0
                for px, sh in lv:
                    use = min(sh, (need - paid) / px)
                    paid += use * px
                    got += use
                    if paid >= need - 1e-6:
                        break
                out.append(sign * (paid / got - m0) / m0 * 1e4 if paid >= need - 1e-6 else np.nan)
            return out[0], out[1]

        sec = lambda t: t / NS
        say(f"\n=== {sym} ===  messages {b.n:,}, changes of the best prices or sizes {len(q_ts):,}, executions of shown orders {len(f_ts):,}, "
            f"unknown order numbers {b.err}, times with a crossed book in regular hours {crossed}")
        closes = [c for c in b.cross if c[3] == "C"]
        if closes:
            say(f"  closing cross: {closes[-1][1]:,} shares at {closes[-1][2] / 1e4:.2f}")
        for H, T in zip(HOURS, TIMES):
            m0 = float(mid_at(np.array([T - 1_000_000]))[0])
            mv = [float(mid_at(np.array([T + int(d * NS)]))[0] / m0 - 1) * 1e4 for d in (0.1, 1, 10, 60, 300)]
            spc, dep, spb = tw(T - 60 * NS, T)
            say(f"  --- T = {H}:00:00 ---  mid {m0 / 1e4:.2f}. Spread in the minute before: {spc:.2f} cents = {spb:.2f} bp.")
            say("    move of the mid after T (bp):  " + ", ".join(f"{d} s {v:+.1f}" for d, v in zip(("0.1", "1", "10", "60", "300"), mv))
                + f".  The 10-second move is {abs(mv[2]) / spb:.1f} spreads.")
            wins = (("-30m to -5m", -1800, -300), ("-5m to -1m", -300, -60), ("-60s to -10s", -60, -10), ("-10s to -1s", -10, -1), ("-1s to T", -1, 0),
                    ("T to 1s", 0, 1), ("1s to 10s", 1, 10), ("10s to 60s", 10, 60), ("1m to 5m", 60, 300), ("5m to 30m", 300, 1800))
            vals = [tw(T + int(a * NS), T + int(e * NS)) for _, a, e in wins]
            say("    window                " + "".join(f"{w[0]:>14s}" for w in wins))
            say("    spread, cents         " + "".join(f"{v[0]:14.2f}" for v in vals))
            say("    depth at best, shares " + "".join(f"{v[1]:14.0f}" for v in vals))
            base = vals[0][1]
            say("    depth, share of the first window " + "".join(f"{v[1] / base:9.0%}" for v in vals[1:]))
            act = lambda a, e, r: int(b.cnt[r, int(sec(T)) + a:int(sec(T)) + e].sum())
            say("    messages per second (adds, cancels, replaces, executions):  "
                + "; ".join(f"{nm} {act(a, e, 0) / (e - a):.0f}, {act(a, e, 1) / (e - a):.0f}, {act(a, e, 2) / (e - a):.0f}, {act(a, e, 3) / (e - a):.0f}"
                            for nm, a, e in (("-30m to -1m", -1800, -60), ("-10s to T", -10, 0), ("T to 1s", 0, 1), ("1s to 10s", 1, 10), ("10s to 60s", 10, 60))))
            say(f"    shares traded per second (shown orders; in brackets against hidden orders):  "
                + "; ".join(f"{nm} {b.vol[int(sec(T)) + a:int(sec(T)) + e].sum() / (e - a):,.0f} ({b.hid[int(sec(T)) + a:int(sec(T)) + e].sum() / (e - a):,.0f})"
                            for nm, a, e in (("-30m to -1m", -1800, -60), ("T to 1s", 0, 1), ("1s to 10s", 1, 10), ("10s to 60s", 10, 60), ("1m to 5m", 60, 300))))
            say("    markout of executed resting orders, bp (number of fills):")
            say(f"      {'fills in the window':22s}{'after 10 ms':>16s}{'100 ms':>16s}{'1 s':>16s}{'10 s':>16s}{'60 s':>16s}")
            for nm, a, e in (("-30m to -1m", -1800, -60), ("-60s to T", -60, 0), ("T to 1s", 0, 1), ("1s to 10s", 1, 10), ("10s to 60s", 10, 60), ("1m to 5m", 60, 300), ("5m to 30m", 300, 1800)):
                row = [markout(T + int(a * NS), T + int(e * NS), int(d * NS)) for d in (0.01, 0.1, 1, 10, 60)]
                say(f"      {nm:22s}" + "".join(f"{bp(r[0])} ({r[1]})".rjust(16) for r in row))
            say("    the same for fills from T to T + 10 s, after 1 s, by the age of the resting order:")
            ages = (("under 1 ms", 0, 1_000_000), ("1 ms to 100 ms", 1_000_000, 100_000_000), ("100 ms to 10 s", 100_000_000, 10 * NS), ("10 s or more", 10 * NS, INF))
            for comp, a, e in (("T to T + 10 s", 0, 10), ("-30m to -1m", -1800, -60)):
                row = [markout(T + int(a * NS), T + int(e * NS), NS, lo, hi) for _, lo, hi in ages]
                say(f"      {comp:16s}" + "; ".join(f"{nm}: {bp(r[0])} bp ({r[1]} fills, {r[2]:,} shares)" for (nm, _, _), r in zip(ages, row)))
            line, c1m = [], {}
            for o in SNAP_OFF:
                sn = b.snap.get(T + int(o * NS))
                if sn is None:
                    continue
                c1, c5 = cost(sn, 1_000_000), cost(sn, 5_000_000)
                c1m[o] = (c1[0] + c1[1]) / 2
                line.append(f"{o:+g}s: {c1[0]:.2f}/{c1[1]:.2f} and {c5[0]:.2f}/{c5[1]:.2f}")
            say("    cost in bp against the mid of buying/selling 1 million dollars, and 5 million, in the Nasdaq book (nan: the book does not hold that much):")
            say("      " + "; ".join(line))
            mk1 = markout(T, T + 10 * NS, NS)
            mkb = markout(T - 1800 * NS, T - 60 * NS, NS)
            summary.append(dict(symbol=sym, T=f"{H}:00", move_10s_bp=abs(mv[2]), move_60s_bp=abs(mv[3]), spread_before_bp=vals[0][2], spread_last_minute_bp=spb,
                                spread_1s_to_10s_bp=vals[6][2], depth_last_10s=vals[3][1] / base, depth_1s_to_10s=vals[6][1] / base, depth_1m_to_5m=vals[8][1] / base,
                                markout_1s_fills_T_to_10s_bp=mk1[0], fills_T_to_10s=mk1[1], markout_1s_before_bp=mkb[0],
                                **{f"cost_1m_{o:+g}s_bp": c1m.get(o, np.nan) for o in SNAP_OFF}))
        bins = b.burst.reshape(70, 10).sum(1)
        say("  messages in each 100 ms from 13:59:58.0 to 14:00:05.0:")
        say("    " + " ".join(str(int(x)) for x in bins))
        k = int(b.burst.argmax())
        bt = np.frombuffer(b.bt, dtype=np.int64) if len(b.bt) else np.zeros(0, np.int64)
        inbin = bt[(bt >= B0 + k * 10_000_000) & (bt < B0 + (k + 1) * 10_000_000)]
        busiest.append((int(inbin[0]) if len(inbin) else 0, sym, int(b.burst[k]), int(b.burst.sum())))
    say("\nThe busiest 10 ms of each symbol between 13:59:58 and 14:00:05, in the order of the first message in it:")
    for t0, sym, n10, nall in sorted(busiest):
        say(f"  {sym:6s}{hm(t0)}   {n10:5d} messages in these 10 ms, {nall:6d} in the 7 seconds")
    say("\nSummary. One row for each symbol and clock time. All numbers are in basis points, except depth and fills.")
    say("Depth is the size at the best prices as a share of the window from T - 30 min to T - 5 min. Spread before is that window's spread.")
    say("Markout: executed resting orders with fills from T to T + 10 s (and, for comparison, from T - 30 min to T - 1 min), one second after the fill.")
    say("Cost 1m: cost against the mid of trading one million dollars in the Nasdaq book, mean of buying and selling.")
    say(f"  {'symbol':7s}{'T':>6s}{'move 10 s':>10s}{'spread before':>14s}{'spread 1-10 s':>14s}{'depth -10..-1 s':>16s}{'depth 1-10 s':>13s}{'depth 1-5 m':>12s}"
        f"{'markout':>9s}{'fills':>6s}{'markout before':>15s}{'cost 1m: -60 s':>15s}{'-1 s':>8s}{'+2 s':>8s}{'+10 s':>8s}{'+60 s':>8s}{'+300 s':>8s}")
    for r in summary:
        say(f"  {r['symbol']:7s}{r['T']:>6s}{r['move_10s_bp']:10.1f}{r['spread_before_bp']:14.2f}{r['spread_1s_to_10s_bp']:14.2f}{r['depth_last_10s']:16.0%}"
            f"{r['depth_1s_to_10s']:13.0%}{r['depth_1m_to_5m']:12.0%}{bp(r['markout_1s_fills_T_to_10s_bp']):>9s}{r['fills_T_to_10s']:6d}{bp(r['markout_1s_before_bp']):>15s}"
            + f"{r['cost_1m_-60s_bp']:15.2f}" + "".join(f"{r[f'cost_1m_{o:+g}s_bp']:8.2f}" for o in (-1.0, 2.0, 10.0, 60.0, 300.0)))
    return "\n".join(L), summary


if __name__ == "__main__":
    t0 = time.time()
    books = build(sys.argv[1])
    text, summary = report(books, sys.argv[2])
    open(sys.argv[3], "w", encoding="utf-8").write(text + "\n")
    import csv
    with open(os.path.splitext(sys.argv[3])[0] + "_summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)
    if len(sys.argv) > 4:
        # Optional: write the two streams of one symbol for a window of the day, as a reference for another engine.
        # Quotes: one row whenever the best bid, the best ask or the size at one of them has changed after a message.
        # Prices are in 1/10000 of a dollar, times in nanoseconds since midnight.
        sym = sys.argv[4]
        a, e = (sys.argv[5], sys.argv[6]) if len(sys.argv) > 6 else ("13:55", "14:05")
        w0, w1 = (clock(int(x[:2]), int(x[3:5])) for x in (a, e))
        b = next(x for x in books.values() if x.sym == sym)
        base = os.path.splitext(sys.argv[3])[0] + f"_{sym}"
        for name, cols, head in (("quotes", b.q, "time_ns,best_bid,best_ask,bid_size,ask_size"),
                                 ("executions", b.f, "time_ns,side_of_the_resting_order_66_buy_83_sell,price,shares,age_ns,printable")):
            c = [np.frombuffer(x, dtype=np.int64) for x in cols]
            m = (c[0] >= w0) & (c[0] < w1)
            np.savetxt(f"{base}_{name}.csv", np.column_stack([x[m] for x in c]), fmt="%d", delimiter=",", header=head, comments="")
            print(f"{base}_{name}.csv: {int(m.sum())} rows")
    print(f"done in {time.time() - t0:.0f} s")
