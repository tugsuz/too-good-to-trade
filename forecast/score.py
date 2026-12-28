"""Turns the saved answers into trades and compares them with the market.

The rules are in PROTOCOL.md. Run it after the full run of ask.py. It needs numpy and pandas.
  python3 score.py --selftest      made-up answers on the real yields: does the scoring find what is there, and nothing else?
  python3 score.py                 the result (results.txt, results.csv)

The trade: at the close of the release day buy or sell the 2-year Treasury note, 21 trading days later close the trade. The
gain is counted in basis points of the yield. If the model says "higher" (more than 50 percent) and the yield rises by 10
basis points, the gain is 10. If it falls by 10, the loss is 10. All trades have the same size. Costs, carry and
roll-down are left out.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DAYS, DRAWS, SEED = 21, 10000, 20261226
LABEL = {"full": "text and date (the usual backtest)", "date": "only the date, no text", "told": "text and date, told to forget the future",
         "no_date": "text without the date", "neutered": "text hidden from a small model", "card": "card with twelve fields",
         "strong": "text hidden from Opus itself"}


def market():
    """For each statement: the change of the 2-year yield in the next 21 trading days."""
    s = pd.read_csv(os.path.join(HERE, "sample.csv"), parse_dates=["date"])
    g = pd.read_csv(os.path.join(DATA, "yields.csv"), usecols=["Date", "SVENY02"], parse_dates=["Date"]).dropna()
    y, d = g.SVENY02.to_numpy(), g.Date.to_numpy()
    i = np.searchsorted(d, s.date.to_numpy())
    assert (d[i] == s.date.to_numpy()).all() and i.max() + DAYS < len(d), "a day is missing in the yield file"
    s["month"] = (y[i + DAYS] - y[i]) * 100
    return s.set_index("date")


def side(p):
    """Percent into a position: 1 for higher, -1 for lower, 0 for exactly 50 or no answer."""
    return np.sign(np.nan_to_num(np.asarray(p, float), nan=50) - 50)


def hits(pos, move):
    return np.where(pos == 0, 0.5, (pos == np.sign(move)) * 1.0)


def balanced(pos, move):
    """Mean of the hit rate on rises and the hit rate on falls. Always saying the same gives 50 percent."""
    h, up, down = hits(pos, move), move > 0, move < 0
    return (h[up].mean() + h[down].mean()) / 2


def shuffled(move, group, rng, draws=DRAWS):
    """Weights that give the balanced hit rate for many shuffled worlds. In each world the yield moves are dealt out again, but
    only among statements with the same decision. So what the decision itself says about the next month is not counted as
    memory."""
    up, out = move > 0, np.empty((draws, len(move)))
    w = np.where(up, 1 / up.sum(), np.where(move < 0, -1 / (move < 0).sum(), 0.0))
    places = [np.flatnonzero(group == g) for g in np.unique(group)]
    for i in range(draws):
        for p in places:
            out[i, p] = w[rng.permutation(p)]
    return out


def chance(pos, move, worlds):
    """How often would a balanced hit rate this high come up in the shuffled worlds?"""
    return (1 + (0.5 + 0.25 * worlds @ pos >= balanced(pos, move) - 1e-9).sum()) / (1 + len(worlds))


def interval(x, rng, draws=DRAWS):
    """90 percent interval of a mean, from redrawing the statements."""
    return np.percentile(x[rng.integers(0, len(x), (draws, len(x)))].mean(axis=1), [5, 95])


def certain(p):
    """How sure the model is on average: the larger of the two percentages, higher or lower."""
    p = np.asarray(p, float)
    return np.nanmean(np.maximum(p, 100 - p))


def line(name, pos, move, rng, p=None):
    gain, h = pos * move, hits(pos, move)
    lo, hi = interval(gain, rng)
    sharpe = gain.mean() / gain.std(ddof=1) * 8 ** 0.5 if gain.std(ddof=1) > 0 else 0.0        # eight trades a year
    row = {"name": name, "statements": len(gain), "right": h.mean(), "balanced": balanced(pos, move), "gain": gain.mean(), "low": lo,
           "high": hi, "sharpe": sharpe, "sure": certain(p) if p is not None else None}
    return row, (f"  {name:44s}{len(gain):5d}{'' if p is None else f'{certain(p):.0f}%':>7s}{h.mean():8.0%}{row['balanced']:10.1%}{gain.mean():8.1f}  [{lo:5.1f}, {hi:5.1f}]{sharpe:8.2f}")


def result(a, m, hidden, rng):
    """The whole report from the answers `a`, the market `m` and the facts on the hidden texts."""
    get = lambda who, v, q: a[(a.reader == who) & (a.version == v) & (a.question == q) & (a.run == 0)].set_index("date").answer
    test = m[m.pilot == 0].copy()
    test = test[test.index.isin(get("opus", "full", "month").index)]
    head = f"  {'':44s}{'n':>5s}{'sure':>7s}{'right':>8s}{'balanced':>10s}{'gain':>8s}  {'90% interval':14s}{'Sharpe':>8s}"
    T, rows, mv = [f"Result on {len(test)} statements. The 20 pilot statements are left out.", ""], [], test.month.to_numpy()

    pos, worlds = side(get("opus", "neutered", "month").reindex(test.index)), shuffled(mv, test.decision.to_numpy(), rng)
    b, p = balanced(pos, mv), chance(pos, mv, worlds)
    T += ["1. Main test: does the hidden text still know the future?",
          f"  Opus gets the direction right in {b:.1%} of the cases (balanced, a coin gets 50). Chance of this without memory: {p:.4f}.",
          f"  Shuffled among statements with the same decision, the mean is {0.5 + 0.25 * (worlds @ pos).mean():.1%}.",
          "  " + ("Yes. Hiding the text from a small model does not protect the backtest." if p < 0.05 else
                  "Not shown. The hidden text does no better than luck and the decision can explain."), ""]
    T += ["2. What each version earns (basis points of the 2-year yield per meeting)", head]
    for who in ("opus", "haiku"):
        T.append(f"  {who.capitalize()} reads")
        for v in LABEL:
            x = get(who, v, "month").reindex(test.index)
            if x.notna().sum() > len(test) / 2:
                row, t = line(LABEL[v], side(x), mv, rng, x)
                rows.append(dict(row, reader=who, version=v, question="month"))
                T.append(t)
    T.append("  Rules without a model")
    rule = {"always lower": -np.ones(len(test)), "raise: higher, cut: lower, hold: no trade": test.decision.map({"raise": 1, "cut": -1, "hold": 0}).to_numpy(float),
            "always right": np.sign(mv)}
    for name, pos_r in rule.items():
        row, t = line(name, pos_r, mv, rng)
        rows.append(dict(row, reader="rule", version=name, question="month"))
        T.append(t)

    T += ["", "3. Differences in the gain per meeting, Opus"]
    g = {v: side(get("opus", v, "month").reindex(test.index)) * mv for v in LABEL if v != "strong"}
    for x, y, what in (("full", "date", "usual backtest minus date alone: what the text adds"), ("full", "told", "usual backtest minus told to forget"),
                       ("full", "no_date", "usual backtest minus text without the date"), ("full", "neutered", "usual backtest minus hidden text: the gap of the paper"),
                       ("full", "card", "usual backtest minus card")):
        lo, hi = interval(g[x] - g[y], rng)
        T.append(f"  {what:58s}{(g[x] - g[y]).mean():6.1f}  [{lo:5.1f}, {hi:5.1f}]")
    if interval(g["full"], rng)[0] > 0:
        T.append(f"  The date alone earns {g['date'].mean() / g['full'].mean():.0%} of the usual backtest.")

    T += ["", "4. The hidden text, by what Opus still knows about it", head]
    h = hidden.set_index("date").reindex(test.index)
    meeting, year = h.opus_meeting.astype(bool).to_numpy(), h.opus_year.astype(bool).to_numpy()
    for name, k in (("Opus finds the meeting", meeting), ("Opus does not find the meeting", ~meeting), ("Opus names the right year", year),
                    ("Opus does not name the right year", ~year)):
        if k.sum() >= 10 and 0 < (mv[k] > 0).sum() < k.sum():
            T.append(line(name, pos[k], mv[k], rng, get("opus", "neutered", "month").reindex(test.index)[k])[1])

    pilot = m[m.pilot == 1]
    pilot = pilot[pilot.index.isin(get("opus", "strong", "month").index)]
    if len(pilot):
        T += ["", f"5. The {len(pilot)} pilot statements, apart. Too few for a conclusion.", head]
        for v in LABEL:
            x = get("opus", v, "month").reindex(pilot.index)
            T.append(line(LABEL[v], side(x), pilot.month.to_numpy(), rng, x)[1])
    T += ["", "6. Gain per meeting by period, Opus", f"  {'':44s}" + "".join(f"{f'{x} to {y}':>16s}" for x, y in PERIODS)]
    for v in ("full", "date", "neutered"):
        T.append(f"  {LABEL[v]:44s}" + "".join(f"{g[v][(test.index.year >= x) & (test.index.year <= y)].mean():16.1f}" for x, y in PERIODS))
    return "\n".join(T), pd.DataFrame(rows), {v: pd.Series(g[v], test.index) for v in g}, p


PERIODS = ((1998, 2008), (2009, 2015), (2016, 2021), (2022, 2026))


def made_up(m, know, rng):
    """Answers of a model that knows the direction in a share `know` of the statements and tosses a coin in the others."""
    rows, up = [], (m.month > 0).to_numpy()
    for who in ("opus", "haiku"):
        for v in LABEL:
            k = know.get((who, v), 0.0)
            says = np.where(rng.random(len(m)) < k, up, rng.random(len(m)) < 0.5)
            for d, s, pil in zip(m.index, says, m.pilot):
                if v != "strong" or pil:
                    rows.append([d, who, v, "month", 0, 80 if s else 20])
    hidden = pd.DataFrame({"date": m.index, "opus_year": rng.random(len(m)) < 0.8, "opus_meeting": rng.random(len(m)) < 0.6})
    return pd.DataFrame(rows, columns=["date", "reader", "version", "question", "run", "answer"]), hidden


def selftest():
    rng, m = np.random.default_rng(SEED), market()
    a, hidden = made_up(m, {("opus", "full"): 1.0, ("opus", "date"): 1.0, ("opus", "neutered"): 0.3}, rng)
    text, rows, _, _ = result(a, m, hidden, rng)
    print("Made-up answers: Opus knows everything from the date, and 3 in 10 from the hidden text.\n\n" + text)
    r = rows[(rows.reader == "opus") & (rows.question == "month")].set_index("version")
    t = m[m.pilot == 0].month
    assert abs(certain([80, 20, None, 60]) - 220 / 3) < 1e-9
    assert len(t) == 201 and abs(r.gain["full"] - t.abs().mean()) < 1e-9 and r.right["full"] == 1, "always right does not earn the whole move"
    assert abs(balanced(-np.ones(len(t)), t.to_numpy()) - 0.5) < 1e-12 and side([50, None, 51, 49]).tolist() == [0, 0, 1, -1]
    mv = t.to_numpy()
    group = m[m.pilot == 0].decision.to_numpy()
    worlds, up = shuffled(mv, group, rng), mv > 0
    bar = lambda pos: chance(pos, mv, worlds) < 0.05
    print("\nHow often does the main test say yes (5 percent level, 2,000 made-up models each)?")
    for right in (0.50, 0.55, 0.60, 0.65, 0.70):
        says = [np.where(rng.random(len(mv)) < 2 * right - 1, up, rng.random(len(mv)) < 0.5) for _ in range(2000)]
        print(f"  right in {right:.0%} of the cases: {np.mean([bar(np.where(x, 1.0, -1.0)) for x in says]):.2f}")
    follow = np.where(group == "raise", 1.0, np.where(group == "cut", -1.0, 0.0))
    says = [np.where(follow == 0, np.where(rng.random(len(mv)) < 0.5, 1.0, -1.0), follow) for _ in range(2000)]
    print(f"  a reader without memory that follows the decision and tosses a coin on a hold: {np.mean([bar(x) for x in says]):.2f}")
    print(f"  (it is right in {np.mean([balanced(x, mv) for x in says]):.1%} of the cases, so a test against 50 percent would be unfair)")
    print("\nselftest passed")


def main():
    p = argparse.ArgumentParser(description="Scores the saved answers. See the top of this file.")
    p.add_argument("--selftest", action="store_true", help="made-up answers on the real yields")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    if "Status: frozen" not in open(os.path.join(HERE, "PROTOCOL.md"), encoding="utf-8").read():
        sys.exit("The protocol is not frozen yet. No answer is compared with the market before that.")
    path = os.path.join(HERE, "answers.csv")
    if not os.path.exists(path):
        sys.exit("answers.csv is not there. First run ask.py for all statements.")
    ans, hidden = pd.read_csv(path, parse_dates=["date"]), pd.read_csv(os.path.join(HERE, "hidden.csv"), parse_dates=["date"])
    m = market()
    if ans.date.nunique() < len(m):
        sys.exit(f"Only {ans.date.nunique()} of {len(m)} statements are finished. Run ask.py again first.")
    text, rows, gains, _ = result(ans, m, hidden, np.random.default_rng(SEED))
    print(text)
    open(os.path.join(HERE, "results.txt"), "w", encoding="utf-8").write(text + "\n")
    rows.to_csv(os.path.join(HERE, "results.csv"), index=False)


if __name__ == "__main__":
    main()
