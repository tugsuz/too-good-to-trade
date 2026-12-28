"""Builds the page: one file, docs/index.html, with its data and its program inside.

  python3 docs/build_page.py

It reads the result files of forecast/ and order_book/, the numbers in report/numbers.json, the parts of the page
in docs/src/, and the engine as built for the browser (order_book/browser/engine.wasm). It computes no result.

  python3 docs/build_page.py --private PATHS.csv [PATHS.csv ...] --out FILE.html

writes a second page for one's own screen. It reads the tables with one row for each symbol (see
order_book/python/export_paths.py) and adds a choice of symbols to the chart of the book. Those tables are not in
this repository, and that page is not for the web.
"""
import base64
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "report"))
from collect_numbers import AUCTIONS, FED_DAYS, STEPS, load_cost_by_second, load_medians  # noqa: E402
from filling import PLACE, fill, load_numbers  # noqa: E402

FORECAST = os.path.join(ROOT, "forecast")
BOOK = os.path.join(ROOT, "order_book")
VERSIONS = [("full", "Text and date", "Text and date"), ("date", "Only the date", "Date alone"),
            ("no_date", "Text without the date", "Text, no date"), ("neutered", "Hidden text", "Hidden text"),
            ("told", "Told to forget", "Told to forget"), ("card", "Card with twelve fields", "Card")]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
MEASURES = (("size", 2), ("cost", 3), ("spread", 3))      # the digits of the public table, so that nothing is rounded twice
# How many digits the page shows. The spread of the group of three funds has one digit in the public table.
SHOWN = {"ten_etfs": {"size": 0, "cost": 1, "spread": 2}, "treasury_etfs": {"size": 0, "cost": 1, "spread": 1}}
GROUPS = {"ten_etfs": "median of ten large ETFs", "treasury_etfs": "median of TLT, IEF and SHY"}
BLUE, NAVY, BAND, INK, MUTED = "#257DE0", "#0E3D7E", "#D5DAE1", "#16202E", "#5B6472"


def nice(day):
    return f"{int(day[8:])} {MONTHS[int(day[5:7]) - 1]} {day[:4]}"


def texts():
    """The rewritten statements of the test, each with its date, the guesses of the two models and its source."""
    rows = list(csv.DictReader(open(os.path.join(FORECAST, "sample.csv"), newline="")))
    hidden = {r["date"]: r for r in csv.DictReader(open(os.path.join(FORECAST, "hidden.csv"), newline=""))}
    guesses = {}
    for r in csv.DictReader(open(os.path.join(FORECAST, "guesses.csv"), newline="")):
        guesses.setdefault(r["date"], []).append(r["guess"])
    urls = {r["date"]: r["url"] for r in csv.DictReader(open(os.path.join(FORECAST, "data", "statements.csv"), newline=""))}
    urls["2007-06-28"] = urls["2007-06-18"]            # this address has a wrong day
    parts = re.split(r"\n## (\d{4}-\d{2}-\d{2})\n", open(os.path.join(FORECAST, "texts.md"), encoding="utf-8").read())[1:]
    saw = {}
    for day, body in zip(parts[::2], parts[1::2]):
        saw[day] = re.search(r"\n### Text hidden from a small model\n\n(.*?)(?=\n### |\Z)", body, re.S).group(1).strip()
    out = []
    for r in rows:
        if r["pilot"] != "0":
            continue
        h = hidden[r["date"]]
        assert h["hidden"] == "True" and len(guesses[r["date"]]) == 3
        out.append({"date": r["date"], "text": saw[r["date"]], "guess": h["opus_guess"], "sure": int(h["opus_sure"]),
                    "found": h["opus_meeting"] == "True", "small": guesses[r["date"]], "url": urls[r["date"]]})
    return out


def forecast(n):
    """The rows of the forecast chart. The words are written here, with the same rounding as in the report."""
    get = lambda who, key: [n[f"forecast_right_{who}_{key}{end}"] for end in ("", "_low", "_high")]
    words = lambda v: f"{v[0]:.0f}% ({v[1]:.0f} to {v[2]:.0f})"
    return {"rule": n["forecast_rule_best"],
            "rows": [{"label": label, "short": short, "large": get("opus", key), "small": get("haiku", key),
                      "largeWords": words(get("opus", key)), "smallWords": words(get("haiku", key))} for key, label, short in VERSIONS]}


def private_table(paths):
    """The tables with one row for each symbol, in the shape of the public table: each symbol is its own group."""
    table = {}
    for path in paths:
        for r in csv.DictReader(open(path, newline="")):
            one = table.setdefault((r["day"], int(r["hour"]), r["symbol"]), {"size": {}, "spread": {}, "cost": {}})
            for name, column in (("size", "size_pct"), ("spread", "spread_bp"), ("cost", "cost_bp")):
                if r[column] != "":
                    one[name][int(r["second"])] = float(r[column])
    return table


def book(table, extra=None):
    """The paths around each event, and the lowest and the highest of the days without that event."""
    days = sorted({k[0] for k in table})
    plain = [d for d in days if d not in FED_DAYS]
    december = [d for d in days if d.startswith("2025")]
    quiet = [d for d in december if d not in AUCTIONS]
    calm = "2025-12-12"
    rest = [d for d in plain if d != calm]
    plan = [(d, 14, "ten_etfs", f"Fed statement, {nice(d)}", "statement", plain, "other days") for d in reversed(FED_DAYS)]
    plan += [(d, 13, "treasury_etfs", f"{name} auction, {nice(d)}", "bids close", quiet, "days without an auction")
             for d, name in AUCTIONS.items()]
    plan.append((calm, 14, "ten_etfs", f"No Fed statement and no auction, {nice(calm)}", "no statement", rest, "other days"))

    def lines(source, day, hour, group):
        one = source[(day, hour, group)]
        return {name: [round(one[name][t], digits) if t in one[name] else None for t in STEPS] for name, digits in MEASURES}

    def compared(day, others, what):
        """The days that an event is compared with, for each measure, and how the page names them. Size is a percent of the
        day's own level, so all days can stand together. Cost and spread are in basis points, and their level differs
        between 2019 and 2025. So they are compared with days of the same year only."""
        same_year = [d for d in others if d[:4] == day[:4]]
        name = lambda days: nice(days[0]) if len(days) == 1 else \
            f"the {len(days)} {what}" + (f" of December {day[:4]}" if what == "other days" and len(days) < len(others) else "")
        return {measure: {"days": others if measure == "size" else same_year, "label": name(others if measure == "size" else same_year)}
                for measure, _ in MEASURES}

    def paths(source, day, hour, group, others):
        one = lines(source, day, hour, group)
        low, high = {}, {}
        for measure, _ in MEASURES:
            rest_ = [lines(source, d, hour, group)[measure] for d in others[measure]["days"]]
            edge = lambda pick: [pick(v) if (v := [r[i] for r in rest_ if r[i] is not None]) else None for i in range(len(STEPS))]
            low[measure], high[measure] = edge(min), edge(max)
        return dict(one, low=low, high=high)

    events = []
    for day, hour, group, label, what, others, kind in plan:
        with_ = compared(day, others, kind)
        event = dict(paths(table, day, hour, group, with_), label=label, hour=hour, what=what, day=nice(day), group=GROUPS[group],
                     others={measure: {"label": with_[measure]["label"], "one": len(with_[measure]["days"]) == 1} for measure, _ in MEASURES},
                     digits=SHOWN[group])
        if extra:
            event["by"] = {symbol: paths(extra, day, hour, symbol, with_) for symbol in sorted({k[2] for k in extra})}
        events.append(event)
    return {"seconds": STEPS, "events": events}


def last_minute(by_second):
    """The cost of every second around 14:00, as a multiple of the usual cost of the day."""
    seconds = sorted(by_second[FED_DAYS[0]])
    others = [d for d in sorted(by_second) if d not in FED_DAYS]
    return {"seconds": seconds, "days": [{"day": nice(d), "times": [by_second[d][s][1] for s in seconds]} for d in FED_DAYS],
            "low": [min(by_second[d][s][1] for d in others) for s in seconds],
            "high": [max(by_second[d][s][1] for d in others) for s in seconds], "others": f"{len(others)} other days"}


def engine():
    rows, seen = [], {}
    for line in open(os.path.join(BOOK, "results", "timing_20191030.txt")):
        m = re.match(r"^(\S.*?)\s{2,}([\d.]+)\s+([\d.]+)\s{2,}", line)
        if m:
            rows.append({"label": m.group(1), "seconds": float(m.group(2)), "rate": float(m.group(3))})
            seen[m.group(1)] = seen.get(m.group(1), 0) + 1
    count = {}
    for r in rows:
        if seen[r["label"]] > 1:
            count[r["label"]] = count.get(r["label"], 0) + 1
            r["label"] += ", first run" if count[r["label"]] == 1 else ", second run"
    return {"timing": rows}


def forecast_picture(n):
    """A small picture for the top of the page: four bars."""
    rows = [("Text and date", n["forecast_right_opus_full"], BLUE), ("Date alone", n["forecast_right_opus_date"], BLUE),
            ("Hidden text", n["forecast_right_opus_neutered"], BLUE), ("Best simple rule", n["forecast_rule_best"], "#8B94A1")]
    width, left, bar, gap = 320, 118, 15, 9
    height = len(rows) * (bar + gap) + 4
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Share of right answers of the large model: '
           + ", ".join(f"{name} {value:.0f} percent" for name, value, _ in rows) + '.">']
    for i, (name, value, colour) in enumerate(rows):
        y = 2 + i * (bar + gap)
        long = (width - left - 42) * value / 100
        out.append(f'<text x="{left - 8}" y="{y + bar - 3.5}" text-anchor="end" font-size="12.5" fill="{INK}">{name}</text>')
        out.append(f'<rect x="{left}" y="{y}" width="{long:.1f}" height="{bar}" rx="2" fill="{colour}"/>')
        out.append(f'<text x="{left + long + 6:.1f}" y="{y + bar - 3.5}" font-size="12.5" font-weight="600" fill="{INK}">{value:.0f}%</text>')
    return "".join(out) + "</svg>"


def book_picture(table):
    """A small picture for the top of the page: the size on the three Fed days against the range of the other days."""
    days = sorted({k[0] for k in table})
    others = [table[(d, 14, "ten_etfs")]["size"] for d in days if d not in FED_DAYS]
    width, height, left, bottom, top = 320, 100, 38, 16, 4
    x = lambda t: left + (t + 5 - STEPS[0]) / (STEPS[-1] + 10 - STEPS[0]) * (width - left - 4)
    y = lambda v: height - bottom - v / 130 * (height - bottom - top)
    band = " ".join(f"{x(t):.1f},{y(max(o[t] for o in others)):.1f}" for t in STEPS)
    band += " " + " ".join(f"{x(t):.1f},{y(min(o[t] for o in others)):.1f}" for t in reversed(STEPS))
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Size at the best bid and ask around 14:00 on the three '
           f'Fed days, against the range of the {len(others)} other days. The numbers are in the chart further down.">',
           f'<polygon points="{band}" fill="{BAND}"/>']
    for value in (0, 50, 100):
        out.append(f'<text x="{left - 5}" y="{y(value) + 4:.1f}" text-anchor="end" font-size="11" fill="{MUTED}">{value}{"%" if value == 100 else ""}</text>')
    out.append(f'<line x1="{left}" x2="{width - 4}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="{BAND}"/>')
    for d, colour, stroke in (("2019-01-30", NAVY, 1), ("2019-10-30", NAVY, 1), ("2025-12-10", BLUE, 1.8)):
        size = table[(d, 14, "ten_etfs")]["size"]
        out.append(f'<polyline points="{" ".join(f"{x(t):.1f},{y(size[t]):.1f}" for t in STEPS)}" fill="none" stroke="{colour}" '
                   f'stroke-width="{stroke}" stroke-linejoin="round"/>')
    out.append(f'<line x1="{x(-5):.1f}" x2="{x(-5):.1f}" y1="{top}" y2="{height - bottom}" stroke="{INK}" stroke-width="1"/>')
    for t, name, anchor in ((-600, "13:50", "start"), (-5, "14:00", "middle"), (1190, "14:20", "end")):
        out.append(f'<text x="{x(t if t != -5 else -5):.1f}" y="{height - 3}" text-anchor="{anchor}" font-size="11" fill="{MUTED}">{name}</text>')
    return "".join(out) + "</svg>"


def check(n):
    """Sentences of the page that hold a number as a word. Each must still be true."""
    assert n["book_fed_days"] == 3 and n["book_other_days"] == 8 and n["book_other_days_2025"] == 7 and n["book_funds"] == 10
    assert n["book_emptiest_are_events"] == n["book_events"] == 6, "the six windows with the least size"
    assert n["auction_count"] == 5 and n["auction_days_without"] == 3 and n["auction_notes_and_bonds"] == 4
    assert n["forecast_small_guesses_found"] == 0 and n["forecast_small_guesses_per_text"] == 3, "the small model misses three times"
    assert n["engine_reference_days"] == 5 and n["engine_rule_breaks_2019"] == 0 and n["engine_other_rule_breaks_2025"] == 0
    assert n["forecast_after_large_model"] == 0


def build(private=None):
    n = load_numbers()
    check(n)
    source = open(os.path.join(HERE, "src", "page.html"), encoding="utf-8").read()
    n["page_numbers_filled"] = len(PLACE.findall(source))
    page, used = fill(source, n)
    table = load_medians()
    data = {"texts": texts(), "window": n["forecast_guess_window_days"], "forecast": forecast(n),
            "book": book(table, private_table(private) if private else None), "minute": last_minute(load_cost_by_second()),
            "engine": engine()}
    assert len(data["texts"]) == n["forecast_statements"]
    block = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    wasm = base64.b64encode(open(os.path.join(BOOK, "browser", "engine.wasm"), "rb").read()).decode()
    scripts = [f'const ENGINE_WASM = "{wasm}";']
    for name in (os.path.join(BOOK, "browser", "made_up_feed.js"), os.path.join(BOOK, "browser", "engine_names.js"),
                 os.path.join(HERE, "src", "page.js")):
        code = open(name, encoding="utf-8").read()
        assert "</script" not in code
        scripts.append(code)
    page = page.replace("<!--FORECAST_PICTURE-->", forecast_picture(n)).replace("<!--BOOK_PICTURE-->", book_picture(table))
    page = page.replace("<!--PAGE_DATA-->", f'<script type="application/json" id="page-data">{block}</script>')
    page = page.replace("<!--PAGE_SCRIPTS-->", "\n".join(f"<script>\n{code}</script>" for code in scripts))
    for outside in ('src="http', "<link ", "url(", "@import", "fetch(", "XMLHttpRequest", "<iframe"):
        assert outside not in page, f"the page would ask another site for something: {outside}"
    return page, used, data


def main():
    arguments = sys.argv[1:]
    if arguments and arguments[0] == "--private":
        out = arguments[arguments.index("--out") + 1]
        page, _, data = build([a for a in arguments[1:arguments.index("--out")]])
        note = ('<body data-private="yes"><p style="margin:0;padding:8px 16px;background:#16202E;color:#FFFFFF;'
                'font:600 14px system-ui,sans-serif">Private version. It holds the paths of single symbols. '
                'Do not put it on the web.</p>')
        assert os.path.abspath(out) != os.path.join(HERE, "index.html"), "the private page must not replace docs/index.html"
        open(out, "w", encoding="utf-8").write(page.replace("<body>", note, 1))
        print(f"{out} written, with the choice of symbols: {len(page.encode('utf-8')):,} bytes. It is not for the web.")
        return
    page, used, data = build()
    size = len(page.encode("utf-8"))
    assert size < 2_000_000, f"the page has {size} bytes"
    open(os.path.join(HERE, "index.html"), "w", encoding="utf-8").write(page)
    print(f"docs/index.html written: {size:,} bytes, {len(used)} numbers filled in, {len(data['texts'])} texts, "
          f"{len(data['book']['events'])} events.")


if __name__ == "__main__":
    main()
