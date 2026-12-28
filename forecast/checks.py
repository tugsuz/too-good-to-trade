"""More checks on the saved answers. None of them was planned in the protocol, so all of them are exploratory.

  python3 checks.py        writes checks.txt and checks.csv

It needs numpy and pandas, and it asks no model. "Balanced" is the mean of the hit rate on rises and the hit
rate on falls, as in score.py. Intervals are 90 percent intervals from redrawing the statements.
"""
import csv
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from score import DAYS, certain, hits, market, side  # noqa: E402

DRAWS, SEED = 10000, 20261227
WINDOW = 21          # a guess within this many days finds the meeting, as in ask.py
VERSIONS = {"full": "text and date", "date": "only the date", "no_date": "text without the date", "neutered": "hidden text",
            "told": "told to forget", "card": "card"}
TEXT, ROWS = [], []


def say(line=""):
    TEXT.append(line)


def keep(key, value, low="", high=""):
    """One number for checks.csv. The report and the page read their numbers from there."""
    ROWS.append([key, f"{value:.4f}", low if low == "" else f"{low:.4f}", high if high == "" else f"{high:.4f}"])


def balanced_many(h, move, places):
    """The balanced hit rate for many redraws at once. `places` has one row of statement numbers for each redraw."""
    up, down, h = (move > 0)[places], (move < 0)[places], h[places]
    with np.errstate(invalid="ignore", divide="ignore"):
        return ((h * up).sum(1) / up.sum(1) + (h * down).sum(1) / down.sum(1)) / 2


def main():
    rng = np.random.default_rng(SEED)
    m = market()
    test = m[m.pilot == 0]
    move, n = test.month.to_numpy(), len(test)
    answers = pd.read_csv(os.path.join(HERE, "answers.csv"), parse_dates=["date"])
    answers = answers[answers.run == 0]
    get = lambda who, v, q="month": answers[(answers.reader == who) & (answers.version == v) & (answers.question == q)].set_index(
        "date").answer.reindex(test.index).to_numpy(float)
    places = rng.integers(0, n, (DRAWS, n))
    say(f"More checks on the saved answers. {n} statements, the 20 pilot statements are left out. All exploratory.")
    say(f"Seed {SEED}, {DRAWS} redraws of the statements for each interval.")
    keep("statements", n)
    keep("yield_higher", (move > 0).sum())
    keep("yield_lower", (move < 0).sum())

    say("\n1. How often is the direction right? Balanced, with a 90 percent interval, and how sure the model says it is")
    say(f"   {'':8s}{'what the model sees':26s}{'right':>7s}{'interval':>14s}{'sure':>7s}")
    for who in ("opus", "haiku"):
        for v, name in VERSIONS.items():
            p = get(who, v)
            h = hits(side(p), move)
            b = balanced_many(h, move, np.arange(n)[None, :])[0]
            lo, hi = np.nanpercentile(balanced_many(h, move, places), [5, 95])
            say(f"   {who:8s}{name:26s}{b:7.1%}   [{lo:.0%}, {hi:.0%}]{certain(p):6.0f}%")
            keep(f"right_{who}_{v}", 100 * b, 100 * lo, 100 * hi)
            keep(f"sure_{who}_{v}", certain(p))

    say("\n2. Rules that use no model and nothing from the future")
    y = pd.read_csv(os.path.join(HERE, "data", "yields.csv"), parse_dates=["Date"]).dropna(subset=["SVENY02"]).reset_index(drop=True)
    days, y2, y1 = y.Date.to_numpy(), y.SVENY02.to_numpy(), y.SVENY01.to_numpy()
    i = np.searchsorted(days, test.index.to_numpy())
    assert (days[i] == test.index.to_numpy()).all() and abs((y2[i + DAYS] - y2[i]) * 100 - move).max() < 1e-9
    past = {k: (y2[i] - y2[i - k]) * 100 for k in (5, 21, 63)}
    decision = test.decision.to_numpy()
    last, now = [], 0.0
    for d in decision:
        now = 1.0 if d == "raise" else -1.0 if d == "cut" else now
        last.append(now)
    rules = {"always_lower": ("always lower", -np.ones(n)),
             "decision": ("raise: higher, cut: lower, hold: no trade", np.where(decision == "raise", 1.0, np.where(decision == "cut", -1.0, 0.0))),
             "last_change": ("direction of the last rate change", np.array(last)),
             "trend_5": ("trend of the last 5 days", np.sign(past[5])),
             "trend_21": ("trend of the last 21 days", np.sign(past[21])),
             "trend_63": ("trend of the last 63 days", np.sign(past[63])),
             "against_21": ("against the last 21 days", -np.sign(past[21])),
             "slope": ("2-year yield above the 1-year yield: higher", np.sign(y2[i] - y1[i]))}
    say(f"   {'rule':46s}{'right':>7s}{'interval':>14s}")
    best = ("", 0.0)
    for key, (name, pos) in rules.items():
        h = hits(pos, move)
        b = balanced_many(h, move, np.arange(n)[None, :])[0]
        lo, hi = np.nanpercentile(balanced_many(h, move, places), [5, 95])
        say(f"   {name:46s}{b:7.1%}   [{lo:.0%}, {hi:.0%}]")
        keep(f"rule_{key}", 100 * b, 100 * lo, 100 * hi)
        best = max(best, (name, b), key=lambda x: x[1])
    say(f"   The best of these {len(rules)} rules: {best[0]}, {best[1]:.1%}.")
    keep("rule_best", 100 * best[1])
    keep("rules_tried", len(rules))

    say("\n3. The hidden text, by what the large model still knows about it")
    hidden = pd.read_csv(os.path.join(HERE, "hidden.csv"), parse_dates=["date"]).set_index("date").reindex(test.index)
    found = hidden.opus_meeting.astype(bool).to_numpy()
    day = (pd.to_datetime(hidden.opus_guess) == hidden.index).to_numpy()
    say(f"   Texts that passed the check of the small model: {int(hidden.hidden.sum())} of {n}.")
    say(f"   The large model finds the meeting (within {WINDOW} days) for {found.sum()} of them. The exact day: {day.sum()}. The right year: {int(hidden.opus_year.sum())}.")
    keep("passed_small_model", hidden.hidden.sum())
    keep("found", found.sum())
    keep("exact_day", day.sum())
    keep("right_year", hidden.opus_year.sum())
    usual, hid, date = (hits(side(get("opus", v)), move) for v in ("full", "neutered", "date"))
    say("   Share of right answers, and the gap between the usual backtest and the hidden text, in points")
    say(f"   {'':34s}{'texts':>6s}{'usual':>7s}{'hidden':>8s}{'gap':>6s}{'interval':>11s}{'date alone':>12s}")
    for key, name, k in (("all", "all", np.ones(n, bool)), ("found", "the large model finds the meeting", found),
                         ("not_found", "it does not find the meeting", ~found)):
        k = np.flatnonzero(k)
        gap = usual[k] - hid[k]
        lo, hi = np.percentile(gap[rng.integers(0, len(k), (DRAWS, len(k)))].mean(1), [5, 95])
        say(f"   {name:34s}{len(k):6d}{usual[k].mean():7.0%}{hid[k].mean():8.0%}{100 * gap.mean():6.0f}   [{100 * lo:.0f}, {100 * hi:.0f}]{date[k].mean():12.0%}")
        keep(f"texts_{key}", len(k))
        keep(f"usual_right_{key}", 100 * usual[k].mean())
        keep(f"hidden_right_{key}", 100 * hid[k].mean())
        keep(f"date_right_{key}", 100 * date[k].mean())
        keep(f"gap_{key}", 100 * gap.mean(), 100 * lo, 100 * hi)
    keep("hidden_right_count_not_found", hid[~found].sum())
    # Where the large model misses the meeting: which day does it name? sample.csv has all scheduled meetings.
    meetings = np.sort(pd.to_datetime(pd.read_csv(os.path.join(HERE, "sample.csv")).date).to_numpy())
    guess, true = pd.to_datetime(hidden.opus_guess).to_numpy(), hidden.index.to_numpy()
    a_meeting = np.isin(guess, meetings)
    days_off = np.abs((guess - true) / np.timedelta64(1, "D"))
    meetings_off = np.abs(np.searchsorted(meetings, guess) - np.searchsorted(meetings, true))
    next_one = ~found & a_meeting & (meetings_off == 1)
    say(f"   Its guess is the exact day of a scheduled meeting for {int(a_meeting.sum())} of the {n} texts. Where it does not find the meeting, "
        f"it names the meeting before or after for {int(next_one.sum())} texts")
    say(f"   ({int(days_off[next_one].min())} to {int(days_off[next_one].max())} days away). The other {int((~found & ~next_one).sum())} guesses "
        f"are {int(days_off[~found & ~next_one].min())} to {int(days_off[~found & ~next_one].max())} days away.")
    keep("guess_is_a_meeting_day", a_meeting.sum())
    keep("not_found_next_meeting", next_one.sum())
    keep("not_found_next_meeting_days_low", days_off[next_one].min())
    keep("not_found_next_meeting_days_high", days_off[next_one].max())
    keep("not_found_further", (~found & ~next_one).sum())
    keep("not_found_further_days_low", days_off[~found & ~next_one].min())
    keep("not_found_further_days_high", days_off[~found & ~next_one].max())
    read = (hidden.decision_read == hidden.decision).to_numpy()
    say(f"   The loop needed one round for {int((hidden.rounds == 1).sum())} texts and {int(hidden.rounds.max())} rounds at most. "
        f"The decision can still be read in {int(read.sum())} of the {n} hidden texts.")
    say(f"   A hidden text is on average {hidden.length.mean():.0%} as long as the statement, and {hidden.wording_left.mean():.1%} of its runs of five words are in the statement.")
    keep("rounds_one", (hidden.rounds == 1).sum())
    keep("rounds_most", hidden.rounds.max())
    keep("decision_read", read.sum())
    keep("hidden_length", 100 * hidden.length.mean())
    keep("wording_left", 100 * hidden.wording_left.mean())

    say("\n4. Does the text add anything to the date? (large model)")
    a, b = side(get("opus", "full")), side(get("opus", "date"))
    k = a != b
    say(f"   Text and date gives another direction than the date alone in {k.sum()} of {n} statements.")
    say(f"   There the text and date is right in {int(hits(a, move)[k].sum())} and the date alone in {int(hits(b, move)[k].sum())}.")
    keep("text_differs_from_date", k.sum())
    keep("text_right_where_differs", hits(a, move)[k].sum())
    keep("date_right_where_differs", hits(b, move)[k].sum())

    say("\n5. The last three guesses of the small model for each hidden text")
    g = pd.read_csv(os.path.join(HERE, "guesses.csv"), parse_dates=["date", "guess"])
    g = g[g.date.isin(test.index)]
    off = (g.guess - g.date).dt.days.abs()
    say(f"   {len(g)} guesses for {g.date.nunique()} texts. Within {WINDOW} days of the meeting: {int((off <= WINDOW).sum())}. This is the rule that ends the loop.")
    say(f"   Median distance from the true date: {off.median() / 365.25:.1f} years. The right year: {(g.guess.dt.year == g.date.dt.year).mean():.0%} of the guesses.")
    keep("small_guesses", len(g))
    keep("small_guesses_found", (off <= WINDOW).sum())
    keep("small_median_years_off", off.median() / 365.25)
    keep("small_right_year_share", 100 * (g.guess.dt.year == g.date.dt.year).mean())
    year = g.guess.dt.year == g.date.dt.year
    texts = int(year.groupby(g.date).any().sum())
    say(f"   The right year in {int(year.sum())} of the {len(g)} guesses, and at least once for {texts} of the {g.date.nunique()} texts.")
    keep("small_right_year_guesses", year.sum())
    keep("small_right_year_texts", texts)

    say("\n6. Told to forget: what changes? (large model)")
    p, q = get("opus", "full"), get("opus", "told")
    rank = pd.Series(p).rank().corr(pd.Series(q).rank())
    say(f"   Mean distance of the answer from 50: {np.abs(p - 50).mean():.0f} points with text and date, {np.abs(q - 50).mean():.0f} when told to forget.")
    say(f"   Rank correlation of the two sets of answers: {rank:.2f}. Same side of 50: {(side(p) == side(q)).mean():.0%}.")
    keep("distance_from_50_full", np.abs(p - 50).mean())
    keep("distance_from_50_told", np.abs(q - 50).mean())
    keep("rank_correlation_told", rank)

    say("\n7. Answers of 70 or more, or 30 or less (the model sounds sure): how many, and how many of them are right")
    for who in ("opus", "haiku"):
        for v in ("full", "date", "neutered"):
            p = get(who, v)
            sure = np.abs(p - 50) >= 20
            right = hits(side(p), move)[sure].mean() if sure.any() else float("nan")
            say(f"   {who:8s}{VERSIONS[v]:26s}{sure.mean():6.0%} of the answers, {right:.0%} of them right")
            keep(f"sounds_sure_share_{who}_{v}", 100 * sure.mean())
            keep(f"sounds_sure_right_{who}_{v}", 100 * right)

    say("\n8. Cost, in US dollars")
    cost = pd.read_csv(os.path.join(HERE, "cost.csv"))
    part = cost.stage.str.startswith("of which")
    say(f"   All calls of the pilot and the full run: {cost[~part].dollars.sum():.2f}.")
    say(f"   The run with the date alone, {int(cost[part].calls.iloc[0])} questions to the large model: {cost[part].dollars.iloc[0]:.2f}.")
    keep("cost_total", cost[~part].dollars.sum())
    keep("cost_date_alone", cost[part].dollars.iloc[0])

    say("\n9. The answers of the large model that are wrong, by the size of the yield move")
    large = np.abs(move) >= 5
    say(f"   {'what the model sees':26s}{'wrong':>7s}{'largest move it got wrong':>28s}{'moves of 5 bp or more':>24s}{'right there':>13s}")
    for v in ("full", "date", "neutered"):
        right = hits(side(get("opus", v)), move) == 1
        say(f"   {VERSIONS[v]:26s}{int((~right).sum()):7d}{np.abs(move[~right]).max():25.1f} bp{int(large.sum()):24d}{int((right & large).sum()):13d}")
        keep(f"wrong_opus_{v}", (~right).sum())
        keep(f"largest_move_wrong_opus_{v}", np.abs(move[~right]).max())
        keep(f"right_large_moves_opus_{v}", (right & large).sum())
    keep("large_moves", large.sum())
    keep("large_move_bp", 5)

    open(os.path.join(HERE, "checks.txt"), "w", encoding="utf-8").write("\n".join(TEXT) + "\n")
    with open(os.path.join(HERE, "checks.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["key", "value", "low", "high"])
        w.writerows(ROWS)
    print("\n".join(TEXT))


if __name__ == "__main__":
    main()
