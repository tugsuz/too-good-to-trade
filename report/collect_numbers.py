"""Collects the numbers of the report, the page and the README files from the result files.

  python3 report/collect_numbers.py        writes report/numbers.json

No number is typed in here, with one exception that is marked below. Each number is read from a result file
of forecast/ or order_book/, or it is computed from the public tables there. The report, the figures, the page and
the README files take their numbers from numbers.json, so a number can differ between them only by rounding.
It needs only Python.
"""
import csv
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FORECAST = os.path.join(ROOT, "forecast")
BOOK = os.path.join(ROOT, "order_book", "results")
FED_DAYS = ["2019-01-30", "2019-10-30", "2025-12-10"]
AUCTIONS = {"2025-12-08": "3-year note", "2025-12-09": "10-year note", "2025-12-11": "30-year bond",
            "2025-12-17": "20-year bond", "2025-12-18": "5-year TIPS"}
STEPS = list(range(-600, 1200, 10))
# The one exception: the months in which the knowledge of the two models ends. They are read from the model pages of
# the vendor (https://platform.claude.com/docs/en/models/overview, read on 27 December 2026) and are typed in here.
SMALL_MODEL_KNOWS_UNTIL, LARGE_MODEL_KNOWS_UNTIL = "2026-06-30", "2026-10-31"


def median(values):
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def key_of(day):
    return day.replace("-", "_")


def load_medians():
    """The public table of 10-second steps: {(day, hour, group): {measure: {second: value}}}."""
    table = {}
    with open(os.path.join(BOOK, "medians_10s.csv"), newline="") as f:
        for r in csv.DictReader(f):
            one = table.setdefault((r["day"], int(r["hour"]), r["group"]), {"size": {}, "spread": {}, "cost": {}})
            for name, column in (("size", "size_pct"), ("spread", "spread_bp"), ("cost", "cost_bp")):
                if r[column] != "":
                    one[name][int(r["second"])] = float(r[column])
    return table


def load_cost_by_second():
    """The public table of the minute before and after 14:00: {day: {second: (basis points, times the usual cost)}}."""
    table = {}
    with open(os.path.join(BOOK, "cost_by_second.csv"), newline="") as f:
        for r in csv.DictReader(f):
            table.setdefault(r["day"], {})[int(r["second"])] = (float(r["cost_bp"]), float(r["times_usual"]))
    return table


def usual_cost(by_second, day):
    """The usual cost of one million dollars on a day, in basis points. cost_by_second.csv divides by it."""
    return median([bp / times for bp, times in by_second[day].values()])


def forecast_numbers(n):
    with open(os.path.join(FORECAST, "checks.csv"), newline="") as f:
        for r in csv.DictReader(f):
            n["forecast_" + r["key"]] = float(r["value"])
            if r["low"]:
                n["forecast_" + r["key"] + "_low"], n["forecast_" + r["key"] + "_high"] = float(r["low"]), float(r["high"])
    with open(os.path.join(FORECAST, "sample.csv"), newline="") as f:
        rows = list(csv.DictReader(f))
    dates = [r["date"] for r in rows if r["pilot"] == "0"]
    n["forecast_all_statements"], n["forecast_pilot_statements"] = len(rows), len(rows) - len(dates)
    n["forecast_first_year"], n["forecast_last_year"] = int(min(dates)[:4]), int(max(dates)[:4])
    n["forecast_after_small_model"] = sum(d > SMALL_MODEL_KNOWS_UNTIL for d in dates)
    n["forecast_before_small_model"] = sum(d <= SMALL_MODEL_KNOWS_UNTIL for d in dates)
    n["forecast_after_large_model"] = sum(d > LARGE_MODEL_KNOWS_UNTIL for d in dates)
    # What a model must not know is the yield on the day on which the trade is closed. So count the meetings whose
    # outcome day, as many trading days later as score.py says, still lies inside the knowledge of each model.
    with open(os.path.join(FORECAST, "data", "yields.csv"), newline="") as f:
        trading_days = [r["Date"] for r in csv.DictReader(f) if r["SVENY02"] not in ("", "NA")]
    horizon = int(re.search(r"^DAYS, DRAWS, SEED = (\d+),", open(os.path.join(FORECAST, "score.py"), encoding="utf-8").read(), re.M).group(1))
    outcome = [trading_days[trading_days.index(d) + horizon] for d in dates]
    n["forecast_outcome_before_small_model"] = sum(d <= SMALL_MODEL_KNOWS_UNTIL for d in outcome)
    n["forecast_outcome_before_large_model"] = sum(d <= LARGE_MODEL_KNOWS_UNTIL for d in outcome)
    assert max(outcome)[:7] == LARGE_MODEL_KNOWS_UNTIL[:7], "the last outcome day is not in the last month the large model knows"
    n["forecast_last_outcome_day_of_its_month"] = int(max(outcome)[8:])
    n["forecast_cost_date_alone_cents"] = 100 * n["forecast_cost_date_alone"]
    n["forecast_small_guesses_per_text"] = n["forecast_small_guesses"] / n["forecast_statements"]
    n["forecast_not_found"] = n["forecast_statements"] - n["forecast_found"]
    # The one test that the protocol names, from the result file of score.py.
    text = open(os.path.join(FORECAST, "results.txt"), encoding="utf-8").read()
    chance = float(re.search(r"Chance of this without memory: ([\d.]+)\.\n", text).group(1))
    code = open(os.path.join(FORECAST, "score.py"), encoding="utf-8").read()
    n["forecast_shuffles"] = int(re.search(r"^DAYS, DRAWS, SEED = \d+, (\d+), \d+$", code, re.M).group(1))
    n["forecast_trading_days"] = int(re.search(r"^DAYS, DRAWS, SEED = (\d+), \d+, \d+$", code, re.M).group(1))
    asking = open(os.path.join(FORECAST, "ask.py"), encoding="utf-8").read()
    n["forecast_guess_window_days"] = int(re.search(r"^WINDOW = (\d+)", asking, re.M).group(1))
    n["forecast_card_fields"] = len(re.findall(r'^    ".*?: \[.*?\]', asking[asking.index("CARD = ("):asking.index("GUESS = (")], re.M))
    n["forecast_guesses_in_a_row"] = len(re.search(r"for i in \(([\d, ]+)\):\s+# one guess can miss", asking).group(1).split(","))
    with open(os.path.join(FORECAST, "answers.csv"), newline="") as f:
        n["forecast_versions"] = len({r["version"] for r in csv.DictReader(f)} - {"strong"})
    n["forecast_shuffles_as_good"] = round(chance * (n["forecast_shuffles"] + 1)) - 1
    n["forecast_shuffled_mean"] = float(re.search(r"the mean is ([\d.]+)%", text).group(1))


def fed_day_numbers(n, table, by_second):
    days = sorted({k[0] for k in table})
    others = [d for d in days if d not in FED_DAYS]
    n["book_days"], n["book_fed_days"], n["book_other_days"] = len(days), len(FED_DAYS), len(others)
    code = open(os.path.join(ROOT, "order_book", "python", "public_tables.py"), encoding="utf-8").read()
    for name, key in (("ten_etfs", "book_funds"), ("treasury_etfs", "book_treasury_funds")):
        n[key] = len(re.search(r'"%s": \[(.*?)\]' % name, code, re.S).group(1).split(","))
    n["book_days_2025"] = sum(d.startswith("2025") for d in days)
    n["book_other_days_2025"] = sum(d.startswith("2025") for d in others)
    size = {d: table[(d, 14, "ten_etfs")]["size"] for d in days}
    cost = {d: table[(d, 14, "ten_etfs")]["cost"] for d in days}
    for d in FED_DAYS:
        k, usual = key_of(d), usual_cost(by_second, d)
        n[f"book_size_last_10s_{k}"] = size[d][-10]
        n[f"book_size_first_10s_{k}"] = size[d][0]
        n[f"book_size_1_to_5_min_{k}"] = sum(size[d][t] for t in range(60, 300, 10)) / 24
        n[f"book_size_10_min_after_{k}"] = size[d][600]
        n[f"book_size_20_min_after_{k}"] = size[d][1190]
        n[f"book_usual_cost_{k}"] = usual
        n[f"book_cost_1_min_before_times_{k}"] = by_second[d][-60][1]
        n[f"book_cost_1_s_before_{k}"] = by_second[d][-1][0]
        n[f"book_cost_1_s_before_times_{k}"] = by_second[d][-1][1]
        n[f"book_cost_1_min_after_times_{k}"] = by_second[d][60][1]
        n[f"book_cost_5_min_after_times_{k}"] = cost[d][300] / usual
        n[f"book_cost_10_min_after_times_{k}"] = cost[d][600] / usual
        top = max(by_second[d], key=lambda s: by_second[d][s][1])
        n[f"book_cost_highest_times_{k}"], n[f"book_cost_highest_second_{k}"] = by_second[d][top][1], top
    last, first = [n[f"book_size_last_10s_{key_of(d)}"] for d in FED_DAYS], [by_second[d][-1][1] for d in FED_DAYS]
    n["book_size_last_10s_low"], n["book_size_last_10s_high"] = min(last), max(last)
    n["book_cost_1_s_before_times_low"], n["book_cost_1_s_before_times_high"] = min(first), max(first)
    after = [n[f"book_cost_5_min_after_times_{key_of(d)}"] for d in FED_DAYS]
    n["book_cost_5_min_after_times_low"], n["book_cost_5_min_after_times_high"] = min(after), max(after)
    later = [n[f"book_cost_10_min_after_times_{key_of(d)}"] for d in FED_DAYS]
    n["book_cost_10_min_after_times_low"], n["book_cost_10_min_after_times_high"] = min(later), max(later)
    ten = [cost[d][600] / usual_cost(by_second, d) for d in others]
    n["book_other_days_cost_10_min_after_low"], n["book_other_days_cost_10_min_after_high"] = min(ten), max(ten)
    n["book_size_20_min_after_low"] = min(n[f"book_size_20_min_after_{key_of(d)}"] for d in FED_DAYS)
    n["book_size_20_min_after_high"] = max(n[f"book_size_20_min_after_{key_of(d)}"] for d in FED_DAYS)
    for d in FED_DAYS:      # how many seconds before or after 14:00:00 the cost is highest
        top = n[f"book_cost_highest_second_{key_of(d)}"]
        n[f"book_cost_highest_seconds_{'before' if top < 0 else 'after'}_{key_of(d)}"] = abs(top)
    n["book_other_days_last_10s_low"], n["book_other_days_last_10s_high"] = min(size[d][-10] for d in others), max(size[d][-10] for d in others)
    n["book_other_days_cost_1_s_before_low"] = min(by_second[d][-1][1] for d in others)
    n["book_other_days_cost_1_s_before_high"] = max(by_second[d][-1][1] for d in others)
    n["book_other_days_cost_highest"] = max(times for d in others for _, times in by_second[d].values())
    between = lambda d: sum(size[d][t] for t in range(60, 300, 10)) / 24
    n["book_other_days_1_to_5_min_low"], n["book_other_days_1_to_5_min_high"] = min(between(d) for d in others), max(between(d) for d in others)
    n["book_other_days_10_min_after_low"], n["book_other_days_10_min_after_high"] = min(size[d][600] for d in others), max(size[d][600] for d in others)
    n["book_other_days_cost_1_min_before_low"] = min(by_second[d][-60][1] for d in others)
    n["book_other_days_cost_1_min_before_high"] = max(by_second[d][-60][1] for d in others)
    five = [cost[d][300] / usual_cost(by_second, d) for d in others]
    n["book_other_days_cost_5_min_after_low"], n["book_other_days_cost_5_min_after_high"] = min(five), max(five)
    n["book_size_10_min_after_low"] = min(size[d][600] for d in FED_DAYS)
    n["book_size_10_min_after_high"] = max(size[d][600] for d in FED_DAYS)
    n["book_cost_1_min_before_times_low"] = min(by_second[d][-60][1] for d in FED_DAYS)
    n["book_cost_1_min_before_times_high"] = max(by_second[d][-60][1] for d in FED_DAYS)
    n["book_cost_1_min_after_times_low"] = min(by_second[d][60][1] for d in FED_DAYS)
    n["book_cost_1_min_after_times_high"] = max(by_second[d][60][1] for d in FED_DAYS)
    n["book_cost_seconds"] = len(by_second[FED_DAYS[0]])
    n["book_days_highest_after"] = sum(n[f"book_cost_highest_second_{key_of(d)}"] > 0 for d in FED_DAYS)

    # Do the two public tables agree? They share 13 seconds of each day: the cost at the start of a 10-second step.
    shared = [(d, s) for d in days for s in by_second[d] if s % 10 == 0 and s in cost[d]]
    n["book_tables_shared_values"] = len(shared)
    n["book_tables_largest_difference_bp"] = max(abs(cost[d][s] - by_second[d][s][0]) for d, s in shared)

    # 10 December 2025 against the seven other days of that month, step by step.
    fed, rest = size["2025-12-10"], [size[d] for d in others if d.startswith("2025")]
    low = {t: min(o[t] for o in rest) for t in STEPS}
    not_below = [t for t in STEPS if t < 0 and fed[t] >= low[t]]
    n["book_below_all_from_second"] = -(max(not_below) + 10) if not_below else 600
    n["book_steps_after"] = sum(t >= 0 for t in STEPS)
    n["book_steps_after_below_all"] = sum(fed[t] < low[t] for t in STEPS if t >= 0)

    # The 40 windows of December 2025: eight days, five full hours. Size of the ten funds, as the mean of the steps from
    # one to five minutes after the hour.
    hours = sorted({k[1] for k in table})
    month = [d for d in days if d.startswith("2025")]
    ranked = sorted((sum(table[(d, h, "ten_etfs")]["size"][t] for t in range(60, 300, 10)) / 24, d, h) for d in month for h in hours)
    events = {("2025-12-10", 14)} | {(d, 13) for d in AUCTIONS}
    n["book_hours"], n["book_windows"], n["book_events"] = len(hours), len(ranked), len(events)
    n["book_emptiest_are_events"] = sum((d, h) in events for _, d, h in ranked[:len(events)])
    n["book_emptiest_fed_rank"] = 1 + [(d, h) for _, d, h in ranked].index(("2025-12-10", 14))
    n["book_emptiest_events_low"], n["book_emptiest_events_high"] = ranked[0][0], ranked[len(events) - 1][0]
    n["book_first_window_without_event"] = ranked[len(events)][0]


def auction_numbers(n, table):
    """Treasury auctions of December 2025: the bids close at 13:00. Median of TLT, IEF and SHY, from 13:00 to 13:05."""
    days = sorted(d for d in {k[0] for k in table} if d.startswith("2025"))
    lowest, when, cost_high, cost_before = {}, {}, {}, {}
    for d in days:
        size, cost = table[(d, 13, "treasury_etfs")]["size"], table[(d, 13, "treasury_etfs")]["cost"]
        steps = range(0, 300, 10)
        when[d] = min(steps, key=lambda t: size[t])
        lowest[d] = size[when[d]]
        cost_high[d] = max(cost[t] for t in range(0, 310, 10))
        cost_before[d] = median([cost[t] for t in range(-300, 0, 10)])
    notes = [d for d in AUCTIONS if "TIPS" not in AUCTIONS[d]]
    tips = next(d for d in AUCTIONS if "TIPS" in AUCTIONS[d])
    quiet = [d for d in days if d not in AUCTIONS]
    n["auction_count"], n["auction_notes_and_bonds"], n["auction_days_without"] = len(AUCTIONS), len(notes), len(quiet)
    n["auction_size_low"], n["auction_size_high"] = min(lowest[d] for d in notes), max(lowest[d] for d in notes)
    n["auction_size_tips"] = lowest[tips]
    n["auction_size_without_low"] = min(lowest[d] for d in quiet)
    n["auction_low_from_second"], n["auction_low_to_second"] = min(when[d] for d in AUCTIONS), max(when[d] for d in AUCTIONS) + 10
    n["auction_cost_before"] = median([cost_before[d] for d in AUCTIONS])
    for d in AUCTIONS:
        n["auction_cost_" + AUCTIONS[d].split()[0].replace("-", "_")] = cost_high[d]
        n["auction_size_" + AUCTIONS[d].split()[0].replace("-", "_")] = lowest[d]
    n["auction_cost_without_high"] = max(cost_high[d] for d in quiet)


def engine_numbers(n):
    text = open(os.path.join(BOOK, "timing_20191030.txt")).read()
    n["engine_messages"] = int(re.search(r"\(([\d,]+) messages", text).group(1).replace(",", ""))
    n["engine_messages_millions"] = n["engine_messages"] / 1e6
    def rows(label):
        """Seconds and million messages a second of the rows of the timing table with this label."""
        return [(float(a), float(b)) for a, b in re.findall(re.escape(label) + r"\s+([\d.]+)\s+([\d.]+)", text)]
    table = {"counting": rows("Only reading and counting")[0], "plain": rows("Both containers plain (std::map, std::unordered_map)")[0],
             "plain_store": rows("Plain order store, fast book")[0], "plain_book": rows("Fast order store, plain book")[0],
             "no_loading_ahead": rows("Both fast, no loading ahead")[0], "first_run": rows("Both fast, memory is loaded ahead")[0],
             "second_run": rows("Both fast, memory is loaded ahead")[1]}
    fast = [table["first_run"][0], table["second_run"][0]]
    beside = float(re.search(r"both fast, memory is loaded ahead, 30 October 2019: ([\d.]+) seconds", text).group(1))
    n["engine_seconds_first_run"], n["engine_seconds_second_run"], n["engine_seconds_beside_another_job"] = fast[0], fast[1], beside
    n["engine_seconds_about"] = (fast[0] + fast[1] + beside) / 3
    n["engine_million_a_second"] = n["engine_messages"] / n["engine_seconds_about"] / 1e6
    n["engine_seconds_no_loading_ahead"] = float(re.search(r"Both fast, no loading ahead\s+([\d.]+)", text).group(1))
    n["engine_seconds_plain"] = float(re.search(r"Both containers plain.*?\)\s+([\d.]+)", text).group(1))
    n["engine_seconds_plain_store"] = float(re.search(r"Plain order store, fast book\s+([\d.]+)", text).group(1))
    n["engine_seconds_plain_book"] = float(re.search(r"Fast order store, plain book\s+([\d.]+)", text).group(1))
    n["engine_seconds_counting"] = float(re.search(r"Only reading and counting\s+([\d.]+)", text).group(1))
    n["engine_times_faster_than_plain"] = n["engine_seconds_plain"] / n["engine_seconds_about"]
    # The table gives the rate of each row. The seconds are rounded there, so the rate is taken from the table too.
    for key, (seconds, rate) in table.items():
        assert n["engine_seconds_" + key] == seconds, key
        assert n["engine_messages"] / (seconds + 0.05) / 1e6 - 0.01 <= rate <= n["engine_messages"] / (seconds - 0.05) / 1e6 + 0.01, key
        n["engine_rate_" + key] = rate
    n["engine_rate_beside_another_job"] = n["engine_messages"] / n["engine_seconds_beside_another_job"] / 1e6
    n["engine_machine_cores"] = {"two": 2}[re.search(r"cloud machine with (\w+) cores", text).group(1)]
    n["engine_machine_ghz"] = float(re.search(r"([\d.]+) GHz", text).group(1))
    n["engine_memory_mb"] = int(re.search(r"(\d+) MB with the fast containers", text).group(1))
    n["engine_new_levels_at_best_percent"] = int(re.search(r"(\d+) percent of the new levels", text).group(1))
    n["engine_levels_moved"] = int(re.search(r"moved (\d+) other levels", text).group(1))

    with open(os.path.join(BOOK, "reference_checks.csv"), newline="") as f:
        checks = list(csv.DictReader(f))
    n["engine_reference_days"] = len(checks)
    n["engine_reference_symbols"] = int(checks[0]["symbols"])
    n["engine_reference_all_the_same"] = sum(r["symbols_all_the_same"] == r["symbols"] for r in checks)
    for column in ("messages", "quote_rows", "executions"):
        n["engine_reference_" + column + "_millions"] = sum(int(r[column]) for r in checks) / 1e6
    n["engine_reference_snapshots"] = int(checks[0]["snapshots_per_symbol"])

    with open(os.path.join(BOOK, "full_days.csv"), newline="") as f:
        days = list(csv.DictReader(f))
    rules = ["bad_length", "time_went_back", "unknown_order", "duplicate_order", "more_than_open", "level_error", "wrong_symbol",
             "bad_side", "size_too_large_for_record", "crossed_while_trading"]
    old, new = [r for r in days if r["day"].startswith("2019")], [r for r in days if r["day"].startswith("2025")]
    n["engine_full_days"], n["engine_full_days_2019"], n["engine_full_days_2025"] = len(days), len(old), len(new)
    n["engine_rules"] = len(rules)
    n["engine_messages_all_days_billions"] = sum(int(r["messages"]) for r in days) / 1e9
    n["engine_messages_2025_low_millions"] = min(int(r["messages"]) for r in new) / 1e6
    n["engine_messages_2025_high_millions"] = max(int(r["messages"]) for r in new) / 1e6
    n["engine_symbols_2019_low"], n["engine_symbols_2019_high"] = min(int(r["symbols_in_directory"]) for r in old), max(int(r["symbols_in_directory"]) for r in old)
    n["engine_peak_live_orders_2019_millions"] = max(int(r["peak_live_orders"]) for r in old) / 1e6
    n["engine_peak_live_orders_2025_millions"] = max(int(r["peak_live_orders"]) for r in new) / 1e6
    n["engine_live_orders_at_end"] = sum(int(r["live_orders_at_end"]) for r in days)
    n["engine_study_symbols_crossed"] = sum(int(r["study_symbols_crossed_while_trading"]) for r in days)
    with open(os.path.join(BOOK, "negative_controls.csv"), newline="") as f:
        controls = list(csv.DictReader(f))
    n["engine_negative_controls"] = len(controls)
    n["engine_negative_controls_as_expected"] = sum(r["symbols_different"] == "1" and r["only_the_changed_symbol_differs"] == "1"
                                                    and r["exit_code"] == "1" for r in controls)
    n["engine_peak_live_orders_2025_over_2019_low"] = min(int(r["peak_live_orders"]) for r in new) / max(int(r["peak_live_orders"]) for r in old)
    n["engine_peak_live_orders_2025_over_2019_high"] = max(int(r["peak_live_orders"]) for r in new) / min(int(r["peak_live_orders"]) for r in old)
    store = open(os.path.join(ROOT, "order_book", "src", "order_store.hpp"), encoding="utf-8").read()
    n["engine_store_doubles_when_half_full"] = int("if ((size_ + 1) * 2 > count_) grow();" in store and "reset(log2_slots_ + 1);" in store)
    tests = open(os.path.join(ROOT, "order_book", "tests", "test_units.cpp"), encoding="utf-8").read()
    n["engine_test_small_store_slots"] = 2 ** min(int(x) for x in re.findall(r"^\s+test_engine\((\d+)\);", tests, re.M))
    n["engine_rule_breaks_2019"] = sum(int(r[k]) for r in old for k in rules)
    n["engine_other_rule_breaks_2025"] = sum(int(r[k]) for r in new for k in rules if k != "crossed_while_trading")
    n["engine_crossed_2025_low"] = min(int(r["crossed_while_trading"]) for r in new)
    n["engine_crossed_2025_high"] = max(int(r["crossed_while_trading"]) for r in new)
    n["engine_crossed_symbols_2025_high"] = max(int(r["symbols_crossed_while_trading"]) for r in new)
    n["engine_symbols_2025_low"] = min(int(r["symbols_in_directory"]) for r in new)
    n["engine_crossed_in_auction_2019"] = max(int(r["crossed_in_auction"]) for r in old)
    fields = ["messages", "symbols_in_directory", "peak_live_orders", "crossed_while_trading", "symbols_crossed_while_trading",
              "crossed_while_halted", "crossed_in_auction", "halts_and_pauses"]
    for r in old:                                    # the two full days of 2019, each one
        for field in fields:
            n[f"engine_{key_of(r['day'])}_{field}"] = int(r[field])
    for field in fields:                             # the eight days of December 2025, lowest and highest
        n[f"engine_2025_{field}_low"], n[f"engine_2025_{field}_high"] = min(int(r[field]) for r in new), max(int(r[field]) for r in new)
    n["engine_rules_with_breaks_2025"] = sum(any(int(r[k]) for r in new) for k in rules)
    for r in checks:                                 # each day of the comparison with the reference
        for field in ("messages", "quote_rows", "executions"):
            n[f"engine_reference_{key_of(r['day'])}_{field}"] = int(r[field])
    n["engine_source_lines"] = sum(len(open(os.path.join(ROOT, "order_book", "src", name), encoding="utf-8").read().splitlines())
                                   for name in sorted(os.listdir(os.path.join(ROOT, "order_book", "src"))) if name.endswith((".hpp", ".cpp")))
    n["engine_source_files"] = sum(name.endswith((".hpp", ".cpp")) for name in os.listdir(os.path.join(ROOT, "order_book", "src")))
    n["engine_halts_and_pauses_2025_low"] = min(int(r["halts_and_pauses"]) for r in new)
    n["engine_halts_and_pauses_2025_high"] = max(int(r["halts_and_pauses"]) for r in new)


def main():
    n = {}
    table, by_second = load_medians(), load_cost_by_second()
    forecast_numbers(n)
    fed_day_numbers(n, table, by_second)
    auction_numbers(n, table)
    engine_numbers(n)
    with open(os.path.join(HERE, "numbers.json"), "w") as f:
        json.dump(n, f, indent=1, sort_keys=True)
    print(f"{len(n)} numbers written to report/numbers.json")


if __name__ == "__main__":
    main()
