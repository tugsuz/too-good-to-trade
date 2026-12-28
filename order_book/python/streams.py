"""Readers for the output files of the engine, and the standard way to run it for one day.

The engine writes its files as PREFIX.quotes.bin, PREFIX.executions.bin, PREFIX.activity.bin,
PREFIX.trace.bin, PREFIX.snapshots.csv and PREFIX.summary.txt. The layouts below must match
the records in src/engine.hpp. Times are in nanoseconds since midnight, prices in 1/10000 of a dollar.
"""
import csv
import os
import subprocess

import numpy as np

import slow_reference as ref

QUOTE = np.dtype({"names": ["time", "bid", "ask", "bid_size", "ask_size", "locate"],
                  "formats": ["<u8", "<u4", "<u4", "<u4", "<u4", "<u2"],
                  "offsets": [0, 8, 12, 16, 20, 24], "itemsize": 32})
EXECUTION = np.dtype({"names": ["time", "age", "price", "shares", "locate", "side", "printable", "type"],
                      "formats": ["<u8", "<u8", "<u4", "<u4", "<u2", "u1", "u1", "u1"],
                      "offsets": [0, 8, 16, 20, 24, 26, 27, 28], "itemsize": 32})
ACTIVITY = np.dtype({"names": ["second", "locate", "adds", "cancels", "replaces", "executions", "shares_shown", "shares_hidden"],
                     "formats": ["<u4", "<u2", "<u4", "<u4", "<u4", "<u4", "<u8", "<u8"],
                     "offsets": [0, 4, 8, 12, 16, 20, 24, 32], "itemsize": 40})
TRACE = np.dtype({"names": ["time", "locate", "type"], "formats": ["<u8", "<u2", "u1"], "offsets": [0, 8, 10], "itemsize": 16})

TRACE_FROM = ref.B0                  # 13:59:58
TRACE_TO = ref.B0 + 7 * ref.NS       # 14:00:05


def clock_text(ns):
    """Nanoseconds since midnight as HH:MM:SS.fffffffff."""
    return f"{ns // (3600 * ref.NS):02d}:{ns // (60 * ref.NS) % 60:02d}:{ns // ref.NS % 60:02d}.{ns % ref.NS:09d}"


def engine_arguments(symbols=ref.SYMBOLS):
    """The options that make the engine write everything the measures need."""
    return ["--symbols", ",".join(symbols),
            "--snapshots", ",".join(clock_text(t) for t in ref.SNAPS),
            "--trace", clock_text(TRACE_FROM) + "-" + clock_text(TRACE_TO)]


def run_engine(day_file, prefix, engine="build/itch_engine", symbols=ref.SYMBOLS, extra=()):
    """Runs the engine on one day. A file that ends in .gz is unpacked on the way."""
    os.makedirs(os.path.dirname(os.path.abspath(prefix)), exist_ok=True)
    options = ["--out", prefix] + engine_arguments(symbols) + list(extra)
    if day_file.endswith(".gz"):
        unpack = subprocess.Popen(["gzip", "-dc", day_file], stdout=subprocess.PIPE)
        done = subprocess.run([engine, "-"] + options, stdin=unpack.stdout, stdout=subprocess.PIPE, text=True)
        unpack.stdout.close()
        if unpack.wait() != 0:
            raise RuntimeError("gzip could not unpack " + day_file)
    else:
        done = subprocess.run([engine, day_file] + options, stdout=subprocess.PIPE, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"the engine stopped with code {done.returncode}")
    return done.stdout


def read_summary(prefix):
    """PREFIX.summary.txt as a dictionary with the parts values, types, events, symbols and crosses."""
    out = {"values": {}, "types": {}, "events": [], "symbols": {}, "crosses": [], "crossed": {}}
    part = "values"
    heads = {"messages by type": "types", "system events": "events", "chosen symbols": "symbols", "cross trades": "crosses",
             "checks": "values", "not an error": "values", "symbols with a crossed book": "crossed"}
    for line in open(prefix + ".summary.txt"):
        line = line.rstrip("\n")
        if not line.strip():
            continue
        head = [name for start, name in heads.items() if line.startswith(start)]
        if head:
            part = head[0]
            continue
        words = line.split()
        if part == "values":
            key, value = line.split(":", 1)
            out["values"][key.strip()] = value.strip()
        elif part == "types":
            out["types"][words[0]] = int(words[-3])
        elif part == "events":
            out["events"].append((words[0], int(words[1])))
        elif part == "crossed":
            out["crossed"][words[0]] = int(words[1])
        elif part == "symbols":
            if words[1] == "not_in_directory":
                out["symbols"][words[0]] = None
            else:
                names = ("locate", "messages", "quotes", "executions", "unknown_orders")
                out["symbols"][words[0]] = dict(zip(names, map(int, words[1:])))
        elif part == "crosses":
            out["crosses"].append((words[0], int(words[1]), words[2], int(words[3]), int(words[4])))
    return out


class Day:
    """All output files of the engine for one day."""

    def __init__(self, prefix):
        self.prefix = prefix
        self.summary = read_summary(prefix)
        self.quotes = np.fromfile(prefix + ".quotes.bin", dtype=QUOTE)
        self.executions = np.fromfile(prefix + ".executions.bin", dtype=EXECUTION)
        self.activity = np.fromfile(prefix + ".activity.bin", dtype=ACTIVITY)
        self.trace = np.fromfile(prefix + ".trace.bin", dtype=TRACE) if os.path.exists(prefix + ".trace.bin") else np.zeros(0, TRACE)
        self.snapshots = {}      # (time, locate) -> [levels of the bid side, levels of the ask side], best price first
        if os.path.exists(prefix + ".snapshots.csv"):
            with open(prefix + ".snapshots.csv", newline="") as fh:
                for row in csv.DictReader(fh):
                    sides = self.snapshots.setdefault((int(row["time_ns"]), int(row["locate"])), [[], []])
                    sides[0 if row["side"] == "B" else 1].append((int(row["price"]), int(row["shares"])))

    def symbols(self):
        """The chosen symbols that were in the stock directory of the day, with their numbers."""
        return {symbol: info["locate"] for symbol, info in self.summary["symbols"].items() if info is not None}


class SymbolStreams:
    """The streams of one symbol, in the form that slow_reference.report() reads."""


def books_from_engine(prefix):
    """Turns the output files of the engine into the objects that the measures read."""
    day = Day(prefix)
    books = {}
    for symbol, locate in day.symbols().items():
        info = day.summary["symbols"][symbol]
        b = SymbolStreams()
        b.sym, b.n, b.err = symbol, info["messages"], info["unknown_orders"]
        q = day.quotes[day.quotes["locate"] == locate]
        b.q = [np.ascontiguousarray(q[name].astype(np.int64)) for name in ("time", "bid", "ask", "bid_size", "ask_size")]
        x = day.executions[day.executions["locate"] == locate]
        b.f = [np.ascontiguousarray(x[name].astype(np.int64)) for name in ("time", "side", "price", "shares", "age", "printable")]
        a = day.activity[day.activity["locate"] == locate]
        b.cnt = np.zeros((4, 86400), np.int32)
        for row, name in enumerate(("adds", "cancels", "replaces", "executions")):
            b.cnt[row, a["second"]] = a[name]
        b.vol, b.hid = np.zeros(86400, np.int64), np.zeros(86400, np.int64)
        b.vol[a["second"]], b.hid[a["second"]] = a["shares_shown"], a["shares_hidden"]
        t = day.trace[day.trace["locate"] == locate]["time"].astype(np.int64)
        b.bt = np.ascontiguousarray(t[(t >= TRACE_FROM) & (t < TRACE_TO)])
        b.burst = np.bincount((b.bt - TRACE_FROM) // 10_000_000, minlength=700).astype(np.int32)
        b.snap = {time: sides for (time, loc), sides in day.snapshots.items() if loc == locate}
        b.cross = [(time, shares, price, kind) for sym, time, kind, shares, price in day.summary["crosses"] if sym == symbol]
        books[locate] = b
    return books
