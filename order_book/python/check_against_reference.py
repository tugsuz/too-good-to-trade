"""Checks that the engine and the slow Python reference agree on one day.

Usage:  python3 python/check_against_reference.py DAY_FILE ENGINE_PREFIX

DAY_FILE is the unpacked feed of one day, or a file with only the messages of the chosen symbols.
ENGINE_PREFIX is the --out value of an engine run on the same day with the standard options
(see streams.engine_arguments). For every chosen symbol the script compares, row by row:
  - the quote stream, the execution stream and the times of all messages in the trace window
  - the counts for every second of the day
  - the price levels of every snapshot, the cross trades and the number of messages
The exit code is 0 only if everything is the same.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slow_reference as ref  # noqa: E402
import streams  # noqa: E402


def same(a, b):
    a, b = np.asarray(a, dtype=np.int64), np.asarray(b, dtype=np.int64)
    return a.shape == b.shape and bool((a == b).all())


def first_difference(a, b):
    a, b = np.asarray(a, dtype=np.int64), np.asarray(b, dtype=np.int64)
    n = min(len(a), len(b))
    where = np.flatnonzero(a[:n] != b[:n])
    return f"lengths {len(a)} and {len(b)}, first difference at row {int(where[0]) if len(where) else n}"


def main(day_file, prefix):
    books = {b.sym: b for b in ref.build(day_file).values()}
    engine = {b.sym: b for b in streams.books_from_engine(prefix).values()}
    failures = 0
    print(f"{'symbol':7s}{'messages':>10s}{'quote rows':>12s}{'executions':>12s}{'trace':>7s}{'snapshots':>11s}  result")
    for symbol in ref.SYMBOLS:
        r, e = books.get(symbol), engine.get(symbol)
        if r is None or e is None:
            print(f"{symbol:7s} missing in {'the reference' if r is None else 'the engine output'}")
            failures += 1
            continue
        problems = []
        for i, name in enumerate(("time", "bid", "ask", "bid size", "ask size")):
            if not same(r.q[i], e.q[i]):
                problems.append(f"quotes, {name}: {first_difference(r.q[i], e.q[i])}")
        for i, name in enumerate(("time", "side", "price", "shares", "age", "printable")):
            if not same(r.f[i], e.f[i]):
                problems.append(f"executions, {name}: {first_difference(r.f[i], e.f[i])}")
        if not same(r.bt, e.bt):
            problems.append(f"trace: {first_difference(r.bt, e.bt)}")
        if not same(r.burst, e.burst):
            problems.append("trace counts")
        if not (same(r.cnt, e.cnt) and same(r.vol, e.vol) and same(r.hid, e.hid)):
            problems.append("counts by second")
        # The reference takes a snapshot when the next message of the symbol arrives. The engine also
        # writes the ones after the symbol's last message. So every snapshot of the reference must be there.
        for time, sides in r.snap.items():
            if e.snap.get(time) != [list(map(tuple, sides[0])), list(map(tuple, sides[1]))]:
                problems.append(f"snapshot at {streams.clock_text(time)}")
        if sorted(r.cross) != sorted(e.cross):
            problems.append("cross trades")
        if r.n != e.n or r.err != e.err:
            problems.append(f"messages {r.n} and {e.n}, unknown orders {r.err} and {e.err}")
        failures += bool(problems)
        print(f"{symbol:7s}{e.n:10d}{len(e.q[0]):12d}{len(e.f[0]):12d}{len(e.bt):7d}{len(r.snap):11d}  " + ("same" if not problems else "DIFFERENT: " + "; ".join(problems[:4])))
    print("all streams are the same" if failures == 0 else f"{failures} symbols differ")
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
