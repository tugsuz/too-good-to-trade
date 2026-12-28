// Checks that the browser build of the engine and the normal build give the same output.
//
//   node check_same_output.js [messages]        (from this folder, after `make` one folder up)
//
// It writes a made-up feed to a file, runs ../build/itch_engine on the file, runs engine.wasm on the
// same bytes, and compares the output files byte for byte. It also compares the counts and the
// checks, and the best prices of the engine with the feed's own book. Then the normal build reads
// the same feed once more through a pipe, and its files must be the same again.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");
const { makeFeed } = require("./made_up_feed.js");
const { ENGINE_COUNTERS, ENGINE_CHECKS } = require("./engine_names.js");

const MESSAGES = Number(process.argv[2] || 1000000);
const OUT = path.join(__dirname, "..", "build", "same_output");
const SNAPSHOT_FIRST = (9 * 3600 + 45 * 60) * 1e9, SNAPSHOT_STEP = 1800e9, SNAPSHOTS = 10;
const TRACE_FROM = (12 * 3600) * 1e9, TRACE_TO = (12 * 3600 + 60) * 1e9;   // every message of one minute
const FILES = [".quotes.bin", ".executions.bin", ".activity.bin", ".trace.bin", ".snapshots.csv"];

// The few functions that the browser build asks from its host. In a page they only answer "no such
// file", because the page writes no files. Here they write real files into one folder, which the
// program sees as /out. The memory of the program can move when it grows, so it is looked up again
// in every call.
function host(folder, memory) {
  const OK = 0, BAD_FILE = 8;
  const files = new Map();             // file number of the program -> file number of node, bytes written
  let next = 4;
  const view = () => new DataView(memory().buffer);
  return {
    fd_prestat_get(fd, to) {           // the program asks which folders it may use: number 3 is /out
      if (fd !== 3) return BAD_FILE;
      view().setUint8(to, 0);
      view().setUint32(to + 4, 4, true);
      return OK;
    },
    fd_prestat_dir_name(fd, to, length) {
      new Uint8Array(memory().buffer, to, length).set(Buffer.from("/out").subarray(0, length));
      return OK;
    },
    fd_fdstat_get(fd, to) {
      const v = view();
      v.setUint8(to, fd === 3 ? 3 : 4);               // 3 is a folder, 4 is a regular file
      v.setUint16(to + 2, 0, true);
      v.setBigUint64(to + 8, 0xFFFFFFFFFFFFFFFFn, true);
      v.setBigUint64(to + 16, 0xFFFFFFFFFFFFFFFFn, true);
      return OK;
    },
    fd_fdstat_set_flags: () => OK,
    path_open(folderNumber, flags, name, length, how, rights, inherited, fileFlags, to) {
      const file = Buffer.from(memory().buffer, name, length).toString();
      files.set(next, { number: fs.openSync(path.join(folder, file), "w"), bytes: 0 });
      view().setUint32(to, next++, true);
      return OK;
    },
    fd_write(fd, parts, count, to) {
      const v = view();
      let total = 0;
      for (let i = 0; i < count; ++i) {
        const from = v.getUint32(parts + 8 * i, true), n = v.getUint32(parts + 8 * i + 4, true);
        const part = Buffer.from(memory().buffer, from, n);
        if (files.has(fd)) fs.writeSync(files.get(fd).number, part);
        else process.stderr.write(part);
        total += n;
      }
      if (files.has(fd)) files.get(fd).bytes += total;
      v.setUint32(to, total, true);
      return OK;
    },
    fd_seek(fd, offset, whence, to) {  // the program only asks where it is
      view().setBigUint64(to, BigInt(files.has(fd) ? files.get(fd).bytes : 0), true);
      return OK;
    },
    fd_read: () => BAD_FILE,
    fd_close(fd) {
      if (files.has(fd)) fs.closeSync(files.get(fd).number);
      files.delete(fd);
      return OK;
    },
    proc_exit(code) { throw new Error("the program stopped with code " + code); },
  };
}

function clock(ns) {
  const s = Math.round(ns / 1e9), two = (x) => String(x).padStart(2, "0");
  return `${two(Math.floor(s / 3600))}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
}

async function main() {
  fs.rmSync(OUT, { recursive: true, force: true });
  fs.mkdirSync(OUT, { recursive: true });

  // 1. The made-up feed. The whole day lies between 09:30 and 16:00.
  const feed = makeFeed({ seed: 20261227, symbols: 8, liveOrders: 40000, gapNs: Math.floor(20000e9 / MESSAGES) });
  const bytes = new Uint8Array((MESSAGES + feed.largestBurst + 64) * feed.longestMessage);
  const view = new DataView(bytes.buffer);
  const size = feed.write(view, feed.open(view, 0), MESSAGES);
  const feedFile = path.join(OUT, "made_up_feed.bin");
  fs.writeFileSync(feedFile, bytes.subarray(0, size));
  console.log(`made-up feed: ${feed.messages()} messages, ${size} bytes, ${feed.liveOrders()} orders open at the end`);

  // 2. The normal build.
  const times = Array.from({ length: SNAPSHOTS }, (_, i) => clock(SNAPSHOT_FIRST + i * SNAPSHOT_STEP)).join(",");
  const program = path.join(__dirname, "..", "build", "itch_engine");
  const options = (prefix) => ["--out", path.join(OUT, prefix), "--symbols", feed.symbols.join(","), "--snapshots", times,
    "--trace", `${clock(TRACE_FROM)}-${clock(TRACE_TO)}`];
  const summary = execFileSync(program, [feedFile, ...options("native")], { encoding: "utf8" });
  const native = {};
  for (const line of summary.split("\n")) {
    const m = line.match(/^([a-z_]+): (\d+)$/);
    if (m) native[m[1]] = Number(m[2]);
  }
  native.live_orders = native.live_orders_at_end;

  // 3. The browser build, on the same bytes.
  let engine = null;
  const { instance } = await WebAssembly.instantiate(fs.readFileSync(path.join(__dirname, "engine.wasm")),
    { wasi_snapshot_preview1: host(OUT, () => engine.memory) });
  engine = instance.exports;
  engine._initialize();
  const text = (s) => {
    const p = engine.reserve(s.length + 1);
    const memory = new Uint8Array(engine.memory.buffer, p, s.length + 1);
    for (let i = 0; i < s.length; ++i) memory[i] = s.charCodeAt(i);
    memory[s.length] = 0;
    return p;
  };
  engine.start_with_files(text("/out/browser"), text(feed.symbols.join(",")), SNAPSHOT_FIRST, SNAPSHOT_STEP, SNAPSHOTS, TRACE_FROM, TRACE_TO);
  const place = engine.reserve(size);
  new Uint8Array(engine.memory.buffer, place, size).set(bytes.subarray(0, size));
  const from = performance.now();
  const taken = engine.feed(place, size);
  const seconds = (performance.now() - from) / 1000;
  console.log(`browser build: ${taken} messages in ${seconds.toFixed(2)} seconds, ${(taken / seconds / 1e6).toFixed(1)} million a second`);

  // 4. Compare.
  let bad = 0;
  const say = (ok, line) => { console.log((ok ? "same      " : "DIFFERENT ") + line); if (!ok) bad += 1; };
  ENGINE_COUNTERS.forEach((name, k) => say(native[name] === engine.counter(k), `${name}: ${native[name]} and ${engine.counter(k)}`));
  const levels = engine.reserve(3 * 8);
  feed.symbols.forEach((name, k) => {
    for (const side of ["B", "S"]) {
      const own = feed.best(k, side), n = engine.top_levels(k + 1, side.charCodeAt(0), 1, levels);
      const [price, shares, orders] = new Float64Array(engine.memory.buffer, levels, 3);
      say(own && n === 1 && own.price === price && own.shares === shares && own.orders === orders,
        `${name} best ${side === "B" ? "bid" : "ask"}: the feed's own book and the engine`);
    }
  });
  say(feed.liveOrders() === engine.counter(ENGINE_COUNTERS.indexOf("live_orders")), "open orders: the feed's own book and the engine");
  engine.finish();
  for (const ending of FILES) {
    const a = fs.readFileSync(path.join(OUT, "native" + ending)), b = fs.readFileSync(path.join(OUT, "browser" + ending));
    say(a.equals(b) && a.length > 0, `${ending}: ${a.length} bytes, sha256 ${crypto.createHash("sha256").update(a).digest("hex").slice(0, 12)}`);
  }
  // 5. The normal build once more, with the feed coming through a pipe and not from a file.
  execFileSync(program, ["-", ...options("pipe")], { input: bytes.subarray(0, size), stdio: ["pipe", "ignore", "inherit"] });
  for (const ending of FILES) {
    const a = fs.readFileSync(path.join(OUT, "native" + ending)), b = fs.readFileSync(path.join(OUT, "pipe" + ending));
    say(a.equals(b), `${ending}: the same when the feed comes through a pipe`);
  }
  const broken = ENGINE_CHECKS.filter((name) => native[name] !== 0);
  say(broken.length === 0, `checks of the engine on the made-up feed: ${broken.length === 0 ? "all 0" : broken.join(", ")}`);
  console.log(bad === 0 ? "\nThe two builds give the same output." : `\n${bad} differences.`);
  process.exit(bad === 0 ? 0 : 1);
}

main();
