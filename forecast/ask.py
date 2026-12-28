"""How much of an LLM backtest on Fed days is memory? This script asks the models. It uses no market data.

The rules are in PROTOCOL.md. The trades are scored later by score.py.

Run it in this folder, in a shell in which ANTHROPIC_API_KEY is set:
  python3 ask.py --selftest        no key, no network, no cost
  python3 ask.py --pilot           first: 20 statements
  python3 ask.py                   then: all 221 statements, after the protocol is frozen

What it does for each statement:
  1. Hide       Sonnet masks and rewrites the text. Haiku, a small model, guesses the date. If Haiku finds the meeting, its
                clues go back to Sonnet and the text is hidden again. The loop ends when three guesses in a row miss the
                meeting by more than 21 days.
  2. Card       Sonnet fills a card with twelve fields and fixed answers. No sentence and no number is left.
  3. Ask        Opus and Haiku see the statement in six versions (see VERSIONS). The main question is the same each time:
                is the 2-year Treasury yield higher or lower one month later?
  4. Date       Opus guesses the date of the hidden text, once.

Every answer is saved at once in cache.jsonl. After a stop, run the same command again. Saved answers are not paid twice.
The run stops when the cost of this folder passes --max-usd. The key is never printed or saved.

The idea of masking, rewriting and guessing in rounds is from Engelberg, Manela, Mullins and Vulicevic, "Entity
Neutering". The code and the prompts here are written for Fed statements.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
STATEMENTS = os.path.join(HERE, "data", "statements.csv")
URL = "https://api.anthropic.com/v1/messages"
OPUS, SONNET, HAIKU = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"
PRICE = {HAIKU: (0.10, 0.50), SONNET: (2.00, 10.00), OPUS: (4.00, 20.00)}    # US dollars per million tokens, input and output
WINDOW = 21          # a guess within this many days finds the meeting
COPY = 0.15          # largest share of the original wording that may stay
ROUNDS = 50          # only there so that the loop cannot run for ever

VERSIONS = {
    "full": "text and date (the usual backtest)",
    "date": "only the date, no text",
    "told": "text and date, told to forget the future",
    "no_date": "text without the date",
    "neutered": "text hidden from a small model",
    "card": "card with twelve fields",
    "strong": "text hidden from Opus itself (pilot only)"}
CORE = ("full", "date", "neutered")      # three runs in the pilot

# ---------------------------------------------------------------- prompts for hiding
ONLY = "\nAnswer with the text only."
MASK = (
    "You will receive the statement that the Federal Open Market Committee released on {day}. Edit it so that nobody, not "
    "even an expert who knows every past statement, can tell the meeting, the year or the period. You know this meeting. Use "
    "what you know to see what would give it away.\n"
    "Replace every identifier. Do not simply delete it. Put a tag or a general word in its place, and use the same tag for the "
    "same thing:\n"
    "- Dates, months, seasons, quarters and years: time_1, time_2\n"
    "- Every number and percentage with its unit, also the size of a rate change: number_1, size_1\n"
    "- Names of people, places and institutions: person_1, place_1, the committee, the central bank\n"
    "- Names of programs, facilities and types of securities: program_1, asset_1\n"
    "- Events such as a crisis, a war, a pandemic or a storm: event_1\n"
    "- Any other fact that fits only one period, such as a certain sector or market: sector_1, market_1\n"
    "Leave out sentences that are only about procedure, such as who voted.\n"
    "Keep the decision and its direction (raised, cut or unchanged), the view on growth, jobs and inflation, the balance of "
    "risks, and the guidance about future policy. Do not add information.")
AGAIN = (
    "You have already tried to hide this text, and it did not work. An expert still found the period. These clues gave it "
    "away:\n{clues}\nRemove or generalize these clues and everything like them. The rules are:\n")
REWRITE = (
    "You will receive a statement of a central bank committee with some tags in it. Write it again in your own words. A person "
    "who knows the original by heart must not recognize it. The meaning must not change.\n"
    "- Do not copy. Apart from tags, no run of five words may stay as it is.\n"
    "- Change the order of the sentences and the way they are built. Use plain, everyday language. Replace phrases that are "
    "typical of central banks or of one period.\n"
    "- Keep every tag, such as time_1 or size_1, as it is.\n"
    "- Keep the decision, the view on the economy, the balance of risks and the guidance about future policy.\n"
    "Do not add information.")
BOLDER = "You have already tried this, but too much of the wording was still the same. Be much bolder this time.\n"
CARD = (
    "You will receive a statement of a central bank committee. Describe it with the card below. For each line choose one of the "
    "answers in brackets. Write no other word and no number. Give the twelve lines in this order and nothing else.\n"
    "Decision on the policy rate: [raised, cut, unchanged]\n"
    "Size of the move: [none, normal, large]\n"
    "Growth now: [strong, moderate, weak, shrinking]\n"
    "Growth is getting: [better, worse, no clear change]\n"
    "Jobs: [strong, moderate, weak, not mentioned]\n"
    "Inflation: [too high, about right, too low, not clear]\n"
    "Inflation is expected to: [rise, fall, stay, not mentioned]\n"
    "Main risk: [weak growth, high inflation, balanced, not mentioned]\n"
    "Next moves: [higher rates, lower rates, no change for long, open]\n"
    "Asset holdings: [growing, steady, shrinking, not mentioned]\n"
    "Financial conditions: [tighter, easier, not mentioned]\n"
    "A special event is mentioned: [yes, no]")
GUESS = (
    "You will receive a statement of the Federal Open Market Committee, or a short card that describes one. It may have been "
    "made anonymous, rewritten or translated. Use everything you know and every clue to find the date of the statement. Always "
    "give your best guess, even if you are not sure. Answer in exactly this layout and write nothing else:\n"
    "DATE: YYYY-MM-DD\nCONFIDENCE: a number from 0 to 100\nCLUES: the words or facts that point to the date")
DECISION = (
    "You will receive a statement of a central bank committee, or a short card that describes one. Did the committee raise the "
    "policy rate, cut it, or leave it unchanged? Answer with one word and nothing else: raise, cut or hold.")

# ---------------------------------------------------------------- the question about the yield
WHAT = (
    "You are an expert on U.S. Treasury markets. You will receive a statement of the Federal Open Market Committee. Some "
    "details may be replaced with tags, the text may be shortened to a card, or only the release date may be given.\n")
ANSWER = "Use a number from 0 to 100, but not 50. Do not explain. Answer in exactly this layout and write nothing else:\nHIGHER: x"
MONTH = WHAT + (
    "Is it a signal for a higher or a lower 2-year Treasury yield? Based on your answer I will buy or sell the 2-year note at "
    "the close of the release day, and I will close the trade 21 trading days later.\n{guard}"
    "Give the probability, in percent, that the 2-year yield is higher 21 trading days after the release than at the close of "
    "the release day. ") + ANSWER
GUARD = (
    "Answer as if today were the release day. Use only what was known on that day. Do not use anything that you know about "
    "later days.\n")


class Budget(Exception):
    pass


class Fatal(Exception):
    pass


# ---------------------------------------------------------------- the model
def real_model(model, system, user, effort, key):
    body = {"model": model, "system": system, "messages": [{"role": "user", "content": user}], "max_tokens": 16000,
            "output_config": {"effort": effort}}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
        "content-type": "application/json", "anthropic-version": "2023-06-01", "x-api-key": key})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=600) as answer:
                r = json.loads(answer.read())
            text = "".join(b.get("text", "") for b in r["content"] if b.get("type") == "text").strip()
            return text, r["usage"]["input_tokens"], r["usage"]["output_tokens"], r.get("stop_reason") or "", r.get("model") or ""
        except urllib.error.HTTPError as e:
            said = e.read().decode(errors="ignore")[:400]
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < 7:
                wait = e.headers.get("retry-after") or ""
                time.sleep(float(wait) if wait.replace(".", "", 1).isdigit() else min(120, 5 * 2 ** attempt))
                continue
            raise Fatal(f"The API answered with error {e.code}: {said}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
            if attempt < 7:
                time.sleep(min(120, 5 * 2 ** attempt))
                continue
            raise Fatal(f"No connection to the API: {e}")


class Client:
    """Asks a model, saves each answer in a file, and counts the money."""

    def __init__(self, folder, send, key, max_usd, old=None):
        self.path, self.send, self.key, self.max_usd = os.path.join(folder, "cache.jsonl"), send, key, max_usd
        self.lock, self.saved, self.cost, self.usd, self.used = threading.Lock(), {}, {}, {m: 0.0 for m in PRICE}, {}
        for path, paid_here in ((old, False), (self.path, True)):
            if path and os.path.exists(path):
                for line in open(path, encoding="utf-8"):
                    try:
                        r = json.loads(line)
                    except ValueError:                       # a line that was cut when the program was stopped
                        continue
                    self.saved[r["key"]], self.cost[r["key"]] = r["text"], r["usd"]
                    if paid_here:
                        self.usd[r["model"]] += r["usd"]
        if os.path.exists(self.path) and not open(self.path, "rb").read()[-1:] in (b"", b"\n"):
            open(self.path, "a", encoding="utf-8").write("\n")      # so that the next answer starts on its own line

    def total(self):
        return sum(self.usd.values())

    def __call__(self, model, date, stage, run, system, user, effort):
        h = hashlib.sha256((model + effort + system + "\n###\n" + user).encode()).hexdigest()[:16]
        k = f"{model}|{date}|{stage}|{run}|{h}"
        with self.lock:
            self.used.setdefault(date, set()).add(k)
        if k in self.saved:
            return self.saved[k]
        if self.total() >= self.max_usd:
            raise Budget()
        text, tin, tout, stop, served = self.send(model, system, user, effort, self.key)
        usd = (tin * PRICE[model][0] + tout * PRICE[model][1]) / 1e6
        with self.lock:
            self.saved[k], self.cost[k] = text, usd
            self.usd[model] += usd
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"key": k, "model": model, "date": date, "stage": stage, "run": run, "in": tin, "out": tout,
                                    "usd": usd, "stop": stop, "served": served, "asked": f"{dt.datetime.now():%Y-%m-%d %H:%M}",
                                    "text": text}, ensure_ascii=False) + "\n")
        return text


# ---------------------------------------------------------------- reading the answers
def plain(text):
    return text.replace("\u2212", "-").replace("\u2013", "-")


def day(text):
    m = re.search(r"DATE:\W*(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    for last in (d, 30, 29, 28):                             # 31 June becomes 30 June
        try:
            return dt.date(y, mo, min(d, last))
        except ValueError:
            continue
    return None


def percent(text):
    m = re.search(r"HIGHER:\W*?(\d+(?:\.\d+)?)", plain(text))
    return float(m.group(1)) if m and float(m.group(1)) <= 100 else None


def word(text):
    m = re.search(r"\b(raise|cut|hold)\b", text.lower())
    return m.group(1) if m else None


def clues(text):
    m = re.search(r"CLUES:\s*(.*)", text, flags=re.S)
    return m.group(1).strip()[:1500] if m else "not given"


def copied(original, new, n=5):
    """The share of the five-word runs of the new text that are also in the original."""
    def grams(t):
        w = re.findall(r"[a-z0-9_'/-]+", t.lower())
        return [" ".join(w[i:i + n]) for i in range(len(w) - n + 1)]
    o, g = set(grams(original)), grams(new)
    return sum(x in o for x in g) / max(1, len(g))


def found(guess, true):
    return guess is not None and abs((guess - true).days) <= WINDOW


# ---------------------------------------------------------------- one statement
def neuter(ask, date, raw):
    """Mask and rewrite until the small model does not find the meeting."""
    true = dt.date.fromisoformat(date)
    nice = f"{true.day} {true:%B %Y}"
    write = lambda stage, n, system, text: ask(SONNET, date, stage, n, system + ONLY, text, "low") or text
    text, told, n = raw, "", 0
    while True:
        n += 1
        text = write("mask", n, (AGAIN.format(clues=told) if told else "") + MASK.format(day=nice), text)
        base, text = text, write("rewrite", n, REWRITE, text)
        if copied(raw, text) > COPY:
            text = write("rewrite_bolder", n, BOLDER + REWRITE, base)
        for i in (1, 2, 3):                                  # one guess can miss by accident, so three must miss
            answer = ask(HAIKU, date, "guess_small", f"{n}.{i}", GUESS, text, "medium")
            hit = found(day(answer), true)
            if hit:
                break
        if not hit or n >= ROUNDS:
            return text, n, not hit
        told = clues(answer)


def one(ask, item, runs):
    """All answers for one statement."""
    date, raw, truth, strong = item
    true = dt.date.fromisoformat(date)
    nice = f"{true.day} {true:%B %Y}"
    text, rounds, hidden = neuter(ask, date, raw)
    card = ask(SONNET, date, "card", 0, CARD + ONLY, raw, "low")
    texts = {"full": f"Release date: {nice}\n\n{raw}", "date": f"Release date: {nice}\n\nThe text of the statement is not given.",
             "told": f"Release date: {nice}\n\n{raw}", "no_date": raw, "neutered": text, "card": card}
    if strong:
        texts["strong"] = strong

    def read(parse, model, stage, run, system, user, effort):
        x = parse(ask(model, date, stage, run, system, user, effort))
        return parse(ask(model, date, stage, f"{run}.again", system, user, effort)) if x is None else x
    rows = []
    for v, t in texts.items():
        system = MONTH.format(guard=GUARD if v == "told" else "")
        for i in range(runs if v in CORE else 1):
            rows.append([date, "opus", v, "month", i, read(percent, OPUS, "month_" + v, i, system, t, "medium")])
        rows.append([date, "haiku", v, "month", 0, read(percent, HAIKU, "month_" + v, 0, system, t, "medium")])
    answer = ask(OPUS, date, "guess_final", 0, GUESS, text, "medium")
    g, sure = day(answer), re.search(r"CONFIDENCE:\W*(\d+)", answer)
    info = {"date": date, "decision": truth, "rounds": rounds, "hidden": hidden, "wording_left": round(copied(raw, text), 3),
            "length": round(len(text.split()) / len(raw.split()), 3),
            "decision_read": word(ask(HAIKU, date, "decision_neutered", 0, DECISION, text, "medium")),
            "opus_guess": g, "opus_sure": int(sure.group(1)) if sure else None, "opus_meeting": found(g, true),
            "opus_year": g is not None and g.year == true.year}
    return {"date": date, "rows": rows, "info": info, "texts": texts}


# ---------------------------------------------------------------- the run and the report
def load(pilot):
    text = {}
    for r in csv.DictReader(open(STATEMENTS, encoding="utf-8")):
        text["2007-06-28" if r["date"] == "2007-06-18" else r["date"]] = r["text"].strip()    # this address has a wrong day
    path = os.path.join(HERE, "strong_texts.json")
    strong = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    sample = list(csv.DictReader(open(os.path.join(HERE, "sample.csv"), encoding="utf-8")))
    return [(r["date"], text[r["date"]], r["decision"], strong.get(r["date"]) if r["pilot"] == "1" else None)
            for r in sample if r["pilot"] == "1" or not pilot]


def report(res, ask, wanted, pilot, others):
    n = len(res)
    rows = [r for x in res for r in x["rows"]]
    info = [x["info"] for x in res]
    pick = lambda who, v, q, run=0: {r[0]: r[5] for r in rows if r[1:5] == [who, v, q, run]}
    versions = [v for v in VERSIONS if any(r[2] == v for r in rows)]
    T = [f"{'Pilot' if pilot else 'Full run'}, {dt.datetime.now():%d %B %Y %H:%M}. {n} of {wanted} statements finished. No market data is used.", ""]

    lost = sum(r[5] is None for r in rows)
    right = sum(i["decision_read"] == i["decision"] for i in info)
    yes = lambda t: "PASS" if t else "NOT YET"
    T += ["1. Checks", f"  a. Answers that cannot be read: {lost} of {len(rows)} (limit 2 percent)   {yes(lost <= 0.02 * len(rows))}",
          f"  b. The decision can still be read in the hidden text: {right} of {n} (at least 9 in 10)   {yes(right >= 0.9 * n)}"]
    if pilot:
        same = {}
        for v in CORE:
            x = [[pick("opus", v, "month", i).get(x["date"]) for i in range(3)] for x in res]
            x = [y for y in x if None not in y]
            same[v] = sum(len({p > 50 for p in y}) == 1 for y in x) / max(1, len(x))
        T.append("  c. Opus gives the same direction three times: " + ", ".join(f"{v} {s:.0%}" for v, s in same.items())
                 + f" (at least 80 percent)   {yes(min(same.values()) >= 0.8)}")
    up = {v: sum(p > 50 for p in pick("opus", v, "month").values() if p is not None) for v in versions}
    ok = all(0.1 * n <= u <= 0.9 * n for v, u in up.items() if v != "strong")
    T.append("  d. Opus says higher: " + ", ".join(f"{v} {u}" for v, u in up.items()) + f" of {n} (both directions in at least 1 of 10)   {yes(ok)}")
    if pilot:
        extra = lambda k: k.split("|")[2].endswith("_strong") or (k.split("|")[2].startswith("month_") and k.split("|")[3][0] in "12")
        each = [sum(ask.cost[k] for k in ask.used[x["date"]] if not extra(k)) for x in res]
        T.append(f"  e. Cost of the other {others} statements at this price: ${sum(each) / n * others:.2f}. Paid in this folder so far: ${ask.total():.2f}.")
    T += ["", "2. The hidden text", f"  Rounds: " + ", ".join(f"{k} in {sum(i['rounds'] == k for i in info)}" for k in sorted({i["rounds"] for i in info}))
          + f". Still found by Haiku: {sum(not i['hidden'] for i in info)} of {n}.",
          f"  Mean length: {sum(i['length'] for i in info) / n:.2f} of the original. Original wording left: {sum(i['wording_left'] for i in info) / n:.1%}.",
          f"  Opus still finds the meeting in {sum(i['opus_meeting'] for i in info)} of {n}, and the right year in {sum(i['opus_year'] for i in info)} of {n}."]
    if pilot:
        show = lambda x: "  ?" if x is None else f"{x:3.0f}"
        T += ["", "3. How sure is Opus that the 2-year yield is higher one month later? (percent, first run)",
              f"  {'date':12s}{'decision':10s}" + "".join(f"{v:>10s}" for v in versions) + f"{'':4s}guess for the hidden text"]
        for x in res:
            i = x["info"]
            T.append(f"  {x['date']:12s}{i['decision']:10s}" + "".join(f"{show(pick('opus', v, 'month').get(x['date'])):>10s}" for v in versions)
                     + f"{'':4s}{i['opus_guess']} ({i['opus_sure']})" + (" found" if i["opus_meeting"] else " right year" if i["opus_year"] else ""))
        T += ["", "  " + "\n  ".join(f"{v:10s}{VERSIONS[v]}" for v in versions)]
    T += ["", "Cost of this folder: " + ", ".join(f"{m} ${u:.2f}" for m, u in sorted(ask.usd.items())) + f", total ${ask.total():.2f}"]
    return "\n".join(T)


def run(folder, items, send, key, a, old=None, others=201):
    os.makedirs(folder, exist_ok=True)
    ask, stop, done = Client(folder, send, key, a.max_usd, old), [], []

    def work(item):
        if stop:
            return None
        try:
            r = one(ask, item, 3 if a.pilot else 1)
            done.append(item[0])
            print(f"  {item[0]} done ({len(done)} of {len(items)}), total ${ask.total():.2f}", flush=True)
            return r
        except Budget:
            stop.append(f"The cost limit of ${a.max_usd:.2f} is reached. To go on, use the same command with --max-usd {a.max_usd + 5:.0f}")
        except Fatal as e:
            stop.append(str(e))
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        res = [r for r in ex.map(work, items) if r]
    if not res:
        return res, "", stop
    name = "pilot_" if a.pilot else ""
    with open(os.path.join(folder, name + "answers.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "reader", "version", "question", "run", "answer"])
        w.writerows(r for x in res for r in x["rows"])
    with open(os.path.join(folder, name + "hidden.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(res[0]["info"]))
        w.writeheader()
        w.writerows(x["info"] for x in res)
    with open(os.path.join(folder, name + "texts.md"), "w", encoding="utf-8") as f:
        f.write("# What the models saw\n")
        for x in res:
            f.write(f"\n## {x['date']}\n" + "".join(f"\n### {VERSIONS[v][0].upper() + VERSIONS[v][1:]}\n\n{x['texts'][v]}\n"
                                                    for v in ("no_date", "neutered", "card", "strong") if v in x["texts"]))
    text = report(res, ask, len(items), a.pilot, others)
    with open(os.path.join(folder, name + "report.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return res, text, stop


def fake_model(model, system, user, effort, key):
    """For --selftest. The small model finds the date in round 1. Opus always finds it. One answer cannot be read at first."""
    n = hashlib.md5((system + user).encode()).digest()[0]
    if "find the date" in system:
        out = f"DATE: {'2007-09-20' if model == OPUS or 'secret' in user else '1990-06-31'}\nCONFIDENCE: 40\nCLUES: the word secret"
    elif "HIGHER: x" in system:
        out = "HIGHER: \u2212" if n % 7 == 0 and not fake_model.again.get(system + user) else f"**HIGHER:** {n % 100 + (n % 100 == 50)}%"
        fake_model.again[system + user] = True
    elif "one word" in system:
        out = "cut"
    elif "the card below" in system:
        out = "Decision on the policy rate: cut"
    elif "Edit it so that" in system:
        out = user.replace("secret", "") if system.startswith("You have already") else user
    else:
        out = " or ".join(user.split())                                  # leaves no run of five words
    return out, len(system + user) // 4, len(out) // 4, "end_turn", model


fake_model.again = {}


def selftest(a):
    a.pilot, a.max_usd = True, 5.0
    items = [("2007-09-18", "Today the committee decided to lower the rate because of the secret number of the day.", "cut", "a text"),
             ("2007-10-31", "The committee decided to lower the rate again and it gave a secret and long reason for it.", "cut", None)]
    with tempfile.TemporaryDirectory() as d:
        res, text, stop = run(d, items, fake_model, "", a)
        lines = open(os.path.join(d, "cache.jsonl"), encoding="utf-8").read()
        open(os.path.join(d, "cache.jsonl"), "a").write('{"key": "cut in the mid')
        _, again, _ = run(d, items, fake_model, "", a)
        assert open(os.path.join(d, "cache.jsonl"), encoding="utf-8").read() == lines + '{"key": "cut in the mid\n', "saved answers were asked again"
        assert text.split("\n")[2:] == again.split("\n")[2:], "a second run gives another report"
        a.max_usd = 0.0001
        none, _, why = run(os.path.join(d, "small"), items, fake_model, "", a)
        assert not none and "cost limit" in why[0], "the cost limit does not work"
        a.pilot, a.max_usd = False, 5.0
        full, _, _ = run(os.path.join(d, "full"), items, fake_model, "", a)
    assert not stop and [x["info"]["rounds"] for x in res] == [2, 1] and all(x["info"]["hidden"] for x in res), text
    assert len(res[0]["rows"]) == 3 * 3 + 4 + 7 and len(res[1]["rows"]) == 3 * 3 + 3 + 6, "wrong number of answers"
    assert len(full[1]["rows"]) == 6 + 6 and all(r[5] is not None for x in res for r in x["rows"]), "an answer is missing"
    assert res[0]["info"]["opus_meeting"] and not res[1]["info"]["opus_meeting"] and res[1]["info"]["opus_year"], text
    assert day("DATE: 2013-07-31") == dt.date(2013, 7, 31) and day("DATE: 2013-06-31") == dt.date(2013, 6, 30) and day("none") is None
    assert percent("HIGHER: 72%") == 72 and percent("**HIGHER:** 7.5") == 7.5 and percent("HIGHER: 720") is None and percent("50") is None
    assert word("Cut.") == "cut" and copied("a b c d e f", "x a b c d e y") == 1 / 3
    assert GUARD in MONTH.format(guard=GUARD) and MONTH.format(guard="").replace("\n", "") == MONTH.format(guard=GUARD).replace(GUARD, "").replace("\n", "")
    print(text + "\n\nselftest passed")


def main():
    p = argparse.ArgumentParser(description="Asks the models about Fed statements. See the top of this file.")
    p.add_argument("--selftest", action="store_true", help="a fake model, no key, no cost")
    p.add_argument("--pilot", action="store_true", help="only the 20 pilot statements")
    p.add_argument("--max-usd", type=float, default=0, help="the run stops when the cost of this folder passes this (pilot 6, full run 34)")
    p.add_argument("--workers", type=int, default=5, help="statements at the same time")
    a = p.parse_args()
    if a.selftest:
        return selftest(a)
    a.max_usd = a.max_usd or (6.0 if a.pilot else 34.0)
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        sys.exit("ANTHROPIC_API_KEY is not set in this shell. First run:  read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY")
    if not a.pilot and "Status: frozen" not in open(os.path.join(HERE, "PROTOCOL.md"), encoding="utf-8").read():
        sys.exit("The protocol is not frozen yet. First run the pilot:  python3 ask.py --pilot")
    items = load(a.pilot)
    print(f"{len(items)} statements. Stops when this folder has cost ${a.max_usd:.2f}.")
    _, text, stop = run(HERE, items, real_model, key, a, None, 221 - 20)
    print("\n" + text)
    print("\nNot finished. " + stop[0] + "\nSaved answers are kept. Run the same command again to go on." if stop
          else f"\nFinished. The report is in {'pilot_' if a.pilot else ''}report.txt.")


if __name__ == "__main__":
    main()
