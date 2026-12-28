// A made-up order feed in the layout of Nasdaq TotalView-ITCH 5.0.
//
// Every symbol, order and trade here is invented. No market data goes in.
//
// The page and the test in node both use this file, so both get the same bytes for the same seed.
// The feed keeps a small book of its own. So its messages fit together: an execution names the
// oldest order at the best price, a cancel never takes more shares than an order has, and every
// bid stays below every ask.
"use strict";

// options: seed (a whole number), symbols (1 to 8), liveOrders (the feed keeps about this many
// orders open), gapNs (the mean time between two messages, in nanoseconds).
function makeFeed(options) {
  const SYMBOLS = ["MADEUP1", "MADEUP2", "MADEUP3", "MADEUP4", "MADEUP5", "MADEUP6", "MADEUP7", "MADEUP8"]
    .slice(0, options.symbols);
  const TICK = 100;                    // one cent, in 1/10000 of a dollar
  const CAPACITY = 1 << 18;            // the most orders that can be open at the same time
  const BUY = 66, SELL = 83;           // the letters B and S
  const START = 34200e9;               // 09:30:00 in nanoseconds since midnight

  // A small random number generator (mulberry32). It gives the same numbers in every browser.
  let state = options.seed >>> 0;
  function random() {
    state = (state + 0x6D2B79F5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  const below = (n) => Math.floor(random() * n);

  // The open orders. An order sits in a slot. A slot is used again after its order has left.
  const ref = new Float64Array(CAPACITY), shares = new Int32Array(CAPACITY), price = new Int32Array(CAPACITY);
  const symbol = new Uint8Array(CAPACITY), side = new Uint8Array(CAPACITY), place = new Int32Array(CAPACITY);
  const age = new Int32Array(CAPACITY);          // counts how often a slot was given back
  const live = new Int32Array(CAPACITY);         // the slots of all open orders, in no order
  const free = [];
  for (let s = CAPACITY - 1; s >= 0; --s) free.push(s);
  let liveCount = 0, nextRef = 1, nextMatch = 1, time = START, written = 0;

  // One book for each symbol. A bid may stand at `floor` or below, an ask at `floor` + 1 or above.
  // Prices are counted in cents. Each price level is a queue: the oldest order is first.
  const books = SYMBOLS.map((name, k) => ({ floor: 5000 + 2500 * k, bids: new Map(), asks: new Map() }));

  function levelOf(book, s, p, create) {
    const levels = s === BUY ? book.bids : book.asks;
    let level = levels.get(p);
    if (!level && create) {
      level = { slots: [], ages: [], head: 0, count: 0 };
      levels.set(p, level);
    }
    return level;
  }

  function open(k, s, p, n, r) {
    const slot = free.pop();
    ref[slot] = r; shares[slot] = n; price[slot] = p; symbol[slot] = k; side[slot] = s;
    place[slot] = liveCount;
    live[liveCount++] = slot;
    const level = levelOf(books[k], s, p, true);
    level.slots.push(slot);
    level.ages.push(age[slot]);
    level.count += 1;
    return slot;
  }

  function close(slot) {
    const book = books[symbol[slot]];
    const level = levelOf(book, side[slot], price[slot], false);
    level.count -= 1;
    if (level.count === 0) (side[slot] === BUY ? book.bids : book.asks).delete(price[slot]);
    const last = live[--liveCount];
    live[place[slot]] = last;
    place[last] = place[slot];
    age[slot] += 1;
    free.push(slot);
  }

  // The oldest open order of a level. Slots of orders that have left are skipped.
  function oldest(level) {
    while (level.ages[level.head] !== age[level.slots[level.head]]) level.head += 1;
    return level.slots[level.head];
  }

  // The best price of one side, in cents, or -1 if the side is empty.
  function bestPrice(book, s) {
    if (s === BUY) {
      for (let p = book.floor, n = 0; n < 4000; --p, ++n) if (book.bids.has(p)) return p;
    } else {
      for (let p = book.floor + 1, n = 0; n < 4000; ++p, ++n) if (book.asks.has(p)) return p;
    }
    return -1;
  }

  // A price for a new order: at the best allowed price or a few cents away from it.
  function newPrice(book, s) {
    let away = 0;
    while (away < 60 && random() < 0.8) away += 1;
    return s === BUY ? book.floor - away : book.floor + 1 + away;
  }

  function newShares() {
    return random() < 0.85 ? 100 * (1 + below(9)) : 1 + below(99);
  }

  // ---- writing messages. All numbers are big-endian, as in the feed.
  function head(view, at, length, type, locate) {
    view.setUint16(at, length);
    view.setUint8(at + 2, type.charCodeAt(0));
    view.setUint16(at + 3, locate);
    view.setUint16(at + 5, 0);
    view.setUint16(at + 7, Math.floor(time / 4294967296));
    view.setUint32(at + 9, time >>> 0);
    written += 1;
    return at + 2;                     // where the message itself starts
  }
  function put64(view, at, value) {
    view.setUint32(at, Math.floor(value / 4294967296));
    view.setUint32(at + 4, value >>> 0);
  }
  function putText(view, at, text, length) {
    for (let i = 0; i < length; ++i) view.setUint8(at + i, i < text.length ? text.charCodeAt(i) : 32);
  }

  function writeAdd(view, at, slot) {
    const named = random() < 0.12;     // some orders carry the name of a market participant
    const m = head(view, at, named ? 40 : 36, named ? "F" : "A", symbol[slot] + 1);
    put64(view, m + 11, ref[slot]);
    view.setUint8(m + 19, side[slot]);
    view.setUint32(m + 20, shares[slot]);
    putText(view, m + 24, SYMBOLS[symbol[slot]], 8);
    view.setUint32(m + 32, price[slot] * TICK);
    if (named) putText(view, m + 36, "MADE", 4);
    return m + (named ? 40 : 36);
  }

  function writeExecution(view, at, slot, n) {
    const withPrice = random() < 0.08;
    const m = head(view, at, withPrice ? 36 : 31, withPrice ? "C" : "E", symbol[slot] + 1);
    put64(view, m + 11, ref[slot]);
    view.setUint32(m + 19, n);
    put64(view, m + 23, nextMatch++);
    if (withPrice) {
      view.setUint8(m + 31, 89);       // Y: the trade is printable
      view.setUint32(m + 32, price[slot] * TICK);
    }
    return m + (withPrice ? 36 : 31);
  }

  // ---- the events
  function add(view, at, k) {
    const book = books[k], s = random() < 0.5 ? BUY : SELL;
    const slot = open(k, s, newPrice(book, s), newShares(), nextRef++);
    return writeAdd(view, at, slot);
  }

  function remove(view, at, slot) {
    const m = head(view, at, 19, "D", symbol[slot] + 1);
    put64(view, m + 11, ref[slot]);
    close(slot);
    return m + 19;
  }

  function cancelPart(view, at, slot) {
    if (shares[slot] < 200) return remove(view, at, slot);
    const m = head(view, at, 23, "X", symbol[slot] + 1);
    put64(view, m + 11, ref[slot]);
    view.setUint32(m + 19, 100);
    shares[slot] -= 100;
    return m + 23;
  }

  function replace(view, at, slot) {
    const k = symbol[slot], s = side[slot], oldRef = ref[slot];
    close(slot);
    const fresh = open(k, s, newPrice(books[k], s), newShares(), nextRef++);
    const m = head(view, at, 35, "U", k + 1);
    put64(view, m + 11, oldRef);
    put64(view, m + 19, ref[fresh]);
    view.setUint32(m + 27, shares[fresh]);
    view.setUint32(m + 31, price[fresh] * TICK);
    return m + 35;
  }

  function execute(view, at, k) {
    const book = books[k], s = random() < 0.5 ? BUY : SELL;
    const p = bestPrice(book, s);
    if (p < 0) return add(view, at, k);
    const slot = oldest(levelOf(book, s, p, false));
    const n = shares[slot] > 100 && random() < 0.35 ? 100 : shares[slot];
    at = writeExecution(view, at, slot, n);
    if (n === shares[slot]) close(slot);
    else shares[slot] -= n;
    return at;
  }

  // A trade against an order that the feed never showed. It changes no book.
  function hiddenTrade(view, at, k) {
    const m = head(view, at, 44, "P", k + 1);
    put64(view, m + 11, 0);
    view.setUint8(m + 19, BUY);
    view.setUint32(m + 20, 100 * (1 + below(5)));
    putText(view, m + 24, SYMBOLS[k], 8);
    view.setUint32(m + 32, books[k].floor * TICK);
    put64(view, m + 36, nextMatch++);
    return m + 44;
  }

  // The price moves by one cent. First all orders at the price that gets in the way are executed.
  function move(view, at, k) {
    const book = books[k], up = book.floor < 500 || random() < 0.5;
    const level = up ? book.asks.get(book.floor + 1) : book.bids.get(book.floor);
    if (level) {
      for (let left = level.count; left > 0; --left) {
        const slot = oldest(level);
        at = writeExecution(view, at, slot, shares[slot]);
        close(slot);
      }
    }
    book.floor += up ? 1 : -1;
    return at;
  }

  return {
    symbols: SYMBOLS,
    longestMessage: 46,                // bytes, with the two length bytes
    largestBurst: 4096,                // a call of write() can pass its count by fewer messages than this

    // Writes the first messages of the day: the start of the day, then the directory entry and the
    // trading state of each symbol. Returns the place behind the last byte.
    open(view, at) {
      let m = head(view, at, 12, "S", 0);
      view.setUint8(m + 11, 81);       // Q: start of market hours
      at = m + 12;
      SYMBOLS.forEach((name, k) => {
        m = head(view, at, 39, "R", k + 1);
        putText(view, m + 11, name, 8);
        putText(view, m + 19, "QN", 2);
        view.setUint32(m + 21, 100);   // round lot
        putText(view, m + 25, "NCZ TN  N", 9);   // the T marks a test symbol
        view.setUint32(m + 34, 0);
        view.setUint8(m + 38, 78);
        at = m + 39;
        m = head(view, at, 25, "H", k + 1);
        putText(view, m + 11, name, 8);
        putText(view, m + 19, "T     ", 6);      // T: the symbol trades
        at = m + 25;
      });
      return at;
    },

    // Writes messages until at least `count` more are written. Returns the place behind the last byte.
    write(view, at, count) {
      const stop = written + count;
      while (written < stop) {
        time += 1 + below(2 * options.gapNs);
        const k = below(SYMBOLS.length), r = random();
        const crowded = liveCount > options.liveOrders;
        if (liveCount === 0 || r < (crowded ? 0.30 : 0.50)) at = add(view, at, k);
        else if (r < (crowded ? 0.72 : 0.70)) at = remove(view, at, live[below(liveCount)]);
        else if (r < 0.78) at = cancelPart(view, at, live[below(liveCount)]);
        else if (r < 0.88) at = replace(view, at, live[below(liveCount)]);
        else if (r < 0.985) at = execute(view, at, k);
        else if (r < 0.995) at = hiddenTrade(view, at, k);
        else at = move(view, at, k);
      }
      return at;
    },

    messages: () => written,
    liveOrders: () => liveCount,

    // The best price of one side in the feed's own book, with its shares and its number of orders.
    // side is "B" or "S". The price is in 1/10000 of a dollar. Returns null if the side is empty.
    best(k, sideLetter) {
      const s = sideLetter === "B" ? BUY : SELL, p = bestPrice(books[k], s);
      if (p < 0) return null;
      const level = levelOf(books[k], s, p, false);
      let total = 0, orders = 0;
      for (let i = level.head; i < level.slots.length; ++i) {
        if (level.ages[i] !== age[level.slots[i]]) continue;
        total += shares[level.slots[i]];
        orders += 1;
      }
      return { price: p * TICK, shares: total, orders };
    },
  };
}

if (typeof module !== "undefined") module.exports = { makeFeed };
