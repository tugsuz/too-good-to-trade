"""Checks that every number in the report, the page and the README files comes from a result file.

  python3 report/check_numbers.py        after build_report.py, build_readmes.py and docs/build_page.py

A number of a result is written in a text as <<key|format>> and filled in from numbers.json (see filling.py). This
script does four things.

1. It makes numbers.json again from the result files and compares it with the file that is there.
2. It reads each text with every filled number replaced by the letter X. A digit that is still there was typed by
   hand. It must fit the short list FIXED below: dates, names and definitions. Any other digit is an error.
3. It looks for numbers that are written as words, such as "three Fed days". Each must fit a line of WORDS below,
   and where that line has a test, the test must hold for the numbers of the results.
4. It checks that the written files are the ones that the build scripts write now.

It prints how many numbers it found. It needs pdftotext for the report.
"""
import html
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "docs"))
import collect_numbers  # noqa: E402
from filling import PLACE, fill, load_numbers  # noqa: E402

MONTH = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
SHORT = "(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
# Digits that are no result: (pattern, what it is).
FIXED = [
    (r"https?://\S+|\b[\w.-]+\.(?:com|gov|org|io)\b(?:/[^\s)]*)?", "a web address"),
    (rf"\b\d{{1,2}} {MONTH} (?:19|20)\d{{2}}\b", "a date"),
    (rf"\b\d{{1,2}} {SHORT} (?:19|20)\d{{2}}\b", "a date"),
    (rf"\b{MONTH} (?:19|20)\d{{2}}\b", "a month"),
    (r"\b1[0-9]:\d{2}(?::\d{2})?\b", "a time of day"),
    (r"\b(?:1|2|3|5|10|20|30)-year\b", "the name of a bond or of a yield"),
    (r"\b20-day\b|about 90 percent of the cases", "a number quoted from a source"),
    (r"C\+\+17", "the name of a language standard"),
    (r"TotalView-ITCH 5\.0", "the name of the feed"),
    (r"(?:Opus|Sonnet|Haiku)\s+5\.[56]", "the name of a model"),
    (r"\b10-second\b", "the length of a step, a definition"),
    (r"from 30 to 5 minutes before", "the window that defines the usual size"),
    (r"90 percent intervals?", "the level of the intervals, a definition"),
    (r"gives 50\b|More than 50 means higher|and not at 50\b", "the value of a coin, a definition"),
    (r"\[\d+(?:, \d+)*\]", "the number of a source"),
    (r"Staff Report 1188|Journal of Finance 54|Journal of Banking (?:\\?&|and) Finance 38|Discussion Paper 12-121/III", "part of a reference"),
    (r"S\\?&P 500", "the name of an index"),
    (r"\bmd5\b", "the name of a checksum"),
    (r"\bQuestions? [23]\b", "the number of a question of the protocol"),
    (r"\b[123]\.? (?=The (?:X percent|book is thin|forecast|order book|trade|engine|C\+\+ engine)|A C\+\+ engine)", "the number of a part"),
    (r"\bPython 3\b", "the name of a language"),
    (r"Run 2 million messages", "the size of the demo run, a label of a button"),
    (r"\b(?:19|20)\d{2}\b", "a year"),
]
# Numbers written as words: (pattern, test on the numbers or None, what it is when there is no test).
WORDS = [
    (r"[Tt]hree(?:\s+of\s+these)? (?:Fed )?days(?: with a\s+scheduled Fed statement| have a scheduled\s+Fed statement)?|[Tt]hree Fed\s+days|"
     r"The three are|The three days are|three\s+Fed days", lambda n: n["book_fed_days"] == 3, ""),
    (r"[Tt]en (?:large )?ETFs", lambda n: n["book_funds"] == 10, ""),
    (r"three Treasury (?:ETFs|funds)", lambda n: n["book_treasury_funds"] == 3, ""),
    (r"[Ee]ight\s+other\s+days", lambda n: n["book_other_days"] == 8, ""),
    (r"seven (?:other December )?days(?: of December 2025)?|seven\s+other December days", lambda n: n["book_other_days_2025"] == 7, ""),
    (r"[Oo]n five of the(?:m| eight days of December 2025)", lambda n: n["auction_count"] == 5 and n["book_days_2025"] == 8, ""),
    (r"five (?:Treasury )?auctions|all five(?: days| auctions)?", lambda n: n["auction_count"] == 5, ""),
    (r"four note\s+and bond auctions", lambda n: n["auction_notes_and_bonds"] == 4, ""),
    (r"three days without an auction", lambda n: n["auction_days_without"] == 3, ""),
    (r"the six with the least size", lambda n: n["book_events"] == 6 and n["book_emptiest_are_events"] == 6, ""),
    (r"[Oo]n five\s+(?:full|whole) days|five full days", lambda n: n["engine_reference_days"] == 5 and n["engine_reference_all_the_same"] == 5, ""),
    (r"ten rules", lambda n: n["engine_rules"] == 10, ""),
    (r"[Bb]reaks of nine of the ten rules", lambda n: n["engine_rules"] == 10, ""),
    (r"the tenth rule", lambda n: n["engine_rules"] == 10, ""),
    (r"two (?:full )?days of 2019", lambda n: n["engine_full_days_2019"] == 2 and n["engine_rule_breaks_2019"] == 0, ""),
    (r"[Ee]ight days of December 2025", lambda n: n["engine_full_days_2025"] == 8 and n["engine_other_rule_breaks_2025"] == 0, ""),
    (r"[Aa]ll ten days|ten full days", lambda n: n["engine_full_days"] == 10 and n["engine_live_orders_at_end"] == 0, ""),
    (r"three times in a row", lambda n: n["forecast_guesses_in_a_row"] == 3, ""),
    (r"its three guesses", lambda n: n["forecast_small_guesses_per_text"] == 3 and n["forecast_small_guesses_found"] == 0, ""),
    (r"six versions", lambda n: n["forecast_versions"] == 6, ""),
    (r"twelve (?:fixed answers|fields)", lambda n: n["forecast_card_fields"] == 12, ""),
    (r"two cores", lambda n: n["engine_machine_cores"] == 2, ""),
    (r"about eight meetings a year", lambda n: 7 <= n["forecast_all_statements"] / (n["forecast_last_year"] - n["forecast_first_year"] + 1) <= 9, ""),
    (r"an order store of four slots", lambda n: n["engine_test_small_store_slots"] == 4, ""),
    (r"[Tt]he tenth counter", lambda n: n["engine_rules"] == 10, ""),
    (r"median of three funds", lambda n: n["book_treasury_funds"] == 3, ""),
    (r"about three minutes before|from about three\s+minutes before", None, "quoted from a source"),
    (r"[Tt]he protocol has three questions|these two questions|[Tt]wo separate checks|[Tt]hese two numbers", None, "a count of things that the text itself lists"),
    (r"[Tt]en\s+minutes\s+later|[Tt]wenty minutes after", None, "the name of a window of time"),
    (r"doubles when it is half full", lambda n: n["engine_store_doubles_when_half_full"] == 1, ""),
    (r"about three times as many live orders", lambda n: 2.5 <= n["engine_peak_live_orders_2025_over_2019_low"]
     and n["engine_peak_live_orders_2025_over_2019_high"] <= 3.5, ""),
    (r"on two of\s+the days", lambda n: n["book_days_highest_after"] == 2, ""),
    (r"five pages", lambda n: n["report_pages"] == 5, ""),
    (r"two (?:other )?small models|two models name", None, "quoted from a source"),
    (r"[Mm]illion|billion", None, "a unit behind a number"),
    (r"median of the three", lambda n: n["book_treasury_funds"] == 3, ""),
    (r"last three date guesses", lambda n: n["forecast_small_guesses_per_text"] == 3, ""),
    (r"for one, two and ten years", None, "the names of three yields"),
    (r"the same way twice", None, "a figure of speech"),
    (r"last ten seconds|[Tt]en minutes after|ten\s+minutes (?:for|until)|twenty minutes|[Ff]ive minutes after|one to five minutes|"
     r"steps of ten seconds|first ten seconds|ten minutes before", None, "the name of a window of time"),
    (r"four other full\s+hours", None, "the definition of the usual cost"),
    (r"[Tt]wo choices|[Tt]wo runs|two short days|[Tt]he two (?:checks|halves|inputs|builds|tables)|[Tt]wo things|two places|"
     r"two sides|two bytes|two more questions|[Tt]wo phrases|[Tt]wo versions|both halves|[Tt]hree parts are known|two main containers|"
     r"[Tt]hese four commands|five files|[Tt]wo checks|two versions|the two were compared|the two agree|The two tables of medians|"
     r"one half of|trade half|forecast half|five full hours|two\s+halves", None, "a count of things that the text itself lists"),
]
NUMBER_WORD = (r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|sixteen|twenty|forty|half|halves|fifth|quarter|"
               r"twice|dozen|hundred|thousand|million|billion|tenth|nine)\b")
problems = []


def problem(text):
    problems.append(text)
    print("PROBLEM:", text)


def texts():
    """Each text twice: with every filled number as X, and as it was written. Plain words only."""
    out = {}
    marked = os.path.join(HERE, "build", "marked.pdf")
    run = subprocess.run(["pdftotext", marked, "-"], capture_output=True, text=True, check=True)
    out["report/report.tex"] = re.sub(r"\s+", " ", run.stdout.replace("-\n", "-").replace("\f", " "))
    page = PLACE.sub("X", open(os.path.join(ROOT, "docs", "src", "page.html"), encoding="utf-8").read())
    page = re.sub(r"<style.*?</style>|<script.*?</script>|<!--.*?-->", " ", page, flags=re.S)
    out["docs/src/page.html"] = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))
    for name in ("README.md", "forecast.md", "order_book.md"):
        text = PLACE.sub("X", open(os.path.join(HERE, "readme", name), encoding="utf-8").read())
        text = re.sub(r"```.*?```|`[^`\n]*`", " ", text, flags=re.S)
        text = re.sub(r"\]\([^)]*\)", "] ", text)
        out["report/readme/" + name] = re.sub(r"[ \t]+", " ", text)
    return out


def check_text(name, text, n, count):
    rest = text
    for pattern, what in FIXED:
        found = re.findall(pattern, rest)
        if found:
            count["fixed"][what] = count["fixed"].get(what, 0) + len(found)
            rest = re.sub(pattern, lambda m: " " * len(m.group(0)), rest)
    for m in re.finditer(r"\d[\d.,:]*", rest):
        problem(f"{name}: the digit '{m.group(0)}' is typed in and not filled in: ...{text[max(0, m.start() - 60):m.end() + 40]}...")
    covered = []
    for pattern, test, what in WORDS:
        for m in re.finditer(pattern, text):
            covered.append((m.start(), m.end()))
            if test is None:
                count["words_plain"] += 1
            else:
                count["words_tested"] += 1
                if not test(n):
                    problem(f"{name}: '{m.group(0)}' does not fit the results")
    for m in re.finditer(NUMBER_WORD, text, flags=re.I):
        if not any(a <= m.start() and m.end() <= b for a, b in covered):
            problem(f"{name}: the number word '{m.group(0)}' is on no list: ...{text[max(0, m.start() - 60):m.end() + 50]}...")


def main():
    # 1. numbers.json against the result files
    stored, fresh = load_numbers(), {}
    table, by_second = collect_numbers.load_medians(), collect_numbers.load_cost_by_second()
    collect_numbers.forecast_numbers(fresh)
    collect_numbers.fed_day_numbers(fresh, table, by_second)
    collect_numbers.auction_numbers(fresh, table)
    collect_numbers.engine_numbers(fresh)
    if json.loads(json.dumps(fresh)) != stored:
        problem("report/numbers.json is not what collect_numbers.py makes from the result files now")
    n = dict(stored)
    pages = subprocess.run(["pdfinfo", os.path.join(ROOT, "docs", "report.pdf")], capture_output=True, text=True).stdout
    n["report_pages"] = int(re.search(r"Pages:\s+(\d+)", pages).group(1))
    if n["report_pages"] > 5:
        problem(f"the report has {n['report_pages']} pages")

    # The checksum of the frozen protocol, as the README of the forecast gives it.
    import hashlib
    given = re.search(r"md5 `([0-9a-f]{32})`", open(os.path.join(HERE, "readme", "forecast.md"), encoding="utf-8").read())
    actual = hashlib.md5(open(os.path.join(ROOT, "forecast", "PROTOCOL.md"), "rb").read()).hexdigest()
    if not given or given.group(1) != actual:
        problem(f"forecast/PROTOCOL.md has the md5 {actual}, and the README of the forecast gives another one")

    # 2. and 3. the texts
    count = {"fixed": {}, "words_plain": 0, "words_tested": 0}
    filled, keys = 0, set()
    sources = {"report/report.tex": os.path.join(HERE, "report.tex"), "docs/src/page.html": os.path.join(ROOT, "docs", "src", "page.html")}
    sources.update({"report/readme/" + name: os.path.join(HERE, "readme", name) for name in ("README.md", "forecast.md", "order_book.md")})
    for name, text in texts().items():
        places = PLACE.findall(open(sources[name], encoding="utf-8").read())
        missing = sorted({key for key, _ in places if key not in n and key not in ("report_numbers_filled", "page_numbers_filled")})
        if missing:
            problem(f"{name}: no such number: {missing}")
        filled += len(places)
        keys.update(key for key, _ in places)
        check_text(name, text, n, count)
        print(f"{name}: {len(places)} numbers filled in")

    # 4. the written files
    import build_page
    import build_readmes
    for source, target in build_readmes.FILES.items():
        text, _ = fill(open(os.path.join(HERE, "readme", source), encoding="utf-8").read(), n)
        if text != open(os.path.join(ROOT, target), encoding="utf-8").read():
            problem(f"{target} is not what build_readmes.py writes now")
    page, _, _ = build_page.build()
    if page != open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8").read():
        problem("docs/index.html is not what docs/build_page.py writes now")
    if open(os.path.join(HERE, "build", "report.pdf"), "rb").read() != open(os.path.join(ROOT, "docs", "report.pdf"), "rb").read():
        problem("docs/report.pdf is not the report that build_report.py built last")

    fixed = sum(count["fixed"].values())
    print(f"\n{filled} numbers in the five texts are filled in from result files ({len(keys)} different numbers of {len(stored)} in numbers.json).")
    print(f"{fixed} more digits are no results: " + ", ".join(f"{v} times {k}" for k, v in sorted(count['fixed'].items(), key=lambda x: -x[1])) + ".")
    print(f"{count['words_tested']} numbers written as words were tested against the results, {count['words_plain']} more only name a unit, a window or a list.")
    print("\n" + ("Every number has a source." if not problems else f"{len(problems)} problems."))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
