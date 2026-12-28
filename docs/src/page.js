// The code of the page. Texts and numbers come from the block of data that build_page.py writes into the page.
"use strict";

const DATA = JSON.parse(document.getElementById("page-data").textContent);
const $ = (id) => document.getElementById(id);
const SVG_SPACE = "http://www.w3.org/2000/svg";
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];
const CALM = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function el(tag, attributes, parent, text) {
  const node = document.createElement(tag);
  for (const key in attributes) node.setAttribute(key, attributes[key]);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.append(node);
  return node;
}

function shape(tag, attributes, parent, text) {
  const node = document.createElementNS(SVG_SPACE, tag);
  for (const key in attributes) node.setAttribute(key, attributes[key]);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.append(node);
  return node;
}

const whole = (x) => Math.round(x).toLocaleString("en-US");
const W_SMALL = () => document.body.clientWidth < 480;
const shortDate = (words) => words.replace(/^(\d+) ([A-Z][a-z]{2})[a-z]* (\d{4})$/, "$1 $2 $3");
const niceDate = (iso) => `${+iso.slice(8, 10)} ${MONTHS[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;
const dayNumber = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / 86400000;

// One small box that follows the pointer inside a chart.
function makeTip(host) {
  const box = el("div", { class: "tip", hidden: "" }, host);
  return {
    show(lines, x, y) {
      box.replaceChildren();
      lines.forEach((line, i) => el(i === 0 ? "b" : "div", {}, box, line));
      box.hidden = false;
      const width = box.offsetWidth, room = host.clientWidth;
      box.style.left = Math.max(0, Math.min(room - width, x + 12)) + "px";
      box.style.top = Math.max(0, y - box.offsetHeight - 10) + "px";
    },
    hide() { box.hidden = true; },
  };
}

// Draws again when the width of the page changes.
function onResize(draw) {
  let width = 0, waiting = 0;
  window.addEventListener("resize", () => {
    clearTimeout(waiting);
    waiting = setTimeout(() => { if (document.body.clientWidth !== width) { width = document.body.clientWidth; draw(); } }, 120);
  });
}

// ------------------------------------------------------------------ 1. the forecast: which meeting is this?
(function game() {
  const texts = DATA.texts;
  const order = texts.map((_, i) => i);
  for (let i = order.length - 1; i > 0; --i) {
    const j = Math.floor(Math.random() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  const box = $("game-text"), year = $("game-year"), shown = $("game-year-shown"), answer = $("game-answer");
  const guessButton = $("game-guess"), score = $("game-score");
  let at = 0, played = 0, rightYear = 0, found = 0, answered = false;

  function show() {
    const text = texts[order[at]];
    box.replaceChildren();
    for (const paragraph of text.text.split(/\n\s*\n/)) {
      const p = el("p", {}, box);
      for (const part of paragraph.split(/(\b[a-z]+_\d+\b)/)) {
        if (/^[a-z]+_\d+$/.test(part)) el("span", { class: "tag" }, p, part);
        else p.append(part);
      }
    }
    box.scrollTop = 0;
    answer.hidden = true;
    answer.replaceChildren();
    answered = false;
    guessButton.disabled = false;
    year.disabled = false;
  }

  function row(name, ...parts) {
    const line = el("div", {}, answer);
    el("span", {}, line, name);
    el("span", {}, line).append(...parts);
  }

  function distance(a, b) {
    const days = Math.abs(dayNumber(a) - dayNumber(b));
    return days < 60 ? `${days} days` : `${(days / 365.25).toFixed(1)} years`;
  }

  function guess() {
    if (answered) return;
    answered = true;
    guessButton.disabled = true;
    year.disabled = true;
    const text = texts[order[at]], mine = +year.value, off = Math.abs(mine - +text.date.slice(0, 4));
    played += 1;
    rightYear += off === 0;
    found += text.found;
    const link = el("a", { href: text.url, rel: "noopener" }, null, "the statement at federalreserve.gov");
    row("True date", el("b", {}, null, niceDate(text.date)), ", ", link);
    row("Your guess", `${mine}, ${off === 0 ? "the right year" : off === 1 ? "one year off" : off + " years off"}`);
    row("Claude Opus 5.6", `${niceDate(text.guess)}, ${text.guess === text.date ? "the exact day" : distance(text.guess, text.date) + " off"}. ` +
      `It said that it was ${text.sure} percent sure.`);
    const years = text.small.filter((guess) => guess.slice(0, 4) === text.date.slice(0, 4)).length;
    row("Claude Haiku 5.5", text.small.map(niceDate).join(", ") + `. None is within ${DATA.window} days of the meeting, as the loop requires.` +
      (years ? ` ${years === 1 ? "One names" : years + " name"} the right year.` : ""));
    answer.hidden = false;
    score.textContent = `${played} ${played === 1 ? "text" : "texts"} so far. Your right years: ${rightYear}. ` +
      `Meetings found by the large model: ${found}.`;
  }

  year.addEventListener("input", () => { shown.textContent = year.value; });
  guessButton.addEventListener("click", guess);
  $("game-next").addEventListener("click", () => { at = (at + 1) % order.length; show(); });
  show();
})();

// ------------------------------------------------------------------ 1. the forecast: what the model saw
(function forecastChart() {
  const host = $("forecast-chart"), rows = DATA.forecast.rows, rule = DATA.forecast.rule;

  function draw() {
    host.replaceChildren();
    const W = host.clientWidth, left = Math.min(190, Math.round(W * 0.42)), right = 14, top = 6, rowHeight = 36, bottom = 30;
    const H = top + rows.length * rowHeight + bottom;
    const x = (value) => left + (value - 40) / 60 * (W - left - right);
    const svg = shape("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": "Share of right answers for six versions of what each model saw. The numbers are in the table below." }, host);
    const tip = makeTip(host);
    for (let tick = 40; tick <= 100; tick += 10) {
      shape("line", { x1: x(tick), x2: x(tick), y1: top, y2: H - bottom, stroke: "var(--grid)" }, svg);
      if (W < 420 && tick % 20) continue;       // on a narrow screen every second label, so that none touch
      shape("text", { x: x(tick), y: H - bottom + 17, "text-anchor": "middle", "font-size": 12, fill: "var(--ink-2)",
        "font-family": "var(--sans)" }, svg, tick + (tick === 100 ? "%" : ""));
    }
    shape("line", { x1: x(rule), x2: x(rule), y1: top, y2: H - bottom, stroke: "var(--ink-2)", "stroke-width": 1.5,
      "stroke-dasharray": "5 4" }, svg);
    rows.forEach((r, i) => {
      const y = top + (i + 0.5) * rowHeight;
      shape("text", { x: left - 12, y: y + 4.5, "text-anchor": "end", "font-size": W < 420 ? 12.5 : 14, fill: "var(--ink)",
        "font-family": "var(--sans)" }, svg, W < 420 ? r.short : r.label);
      shape("line", { x1: x(r.small[1]), x2: x(r.small[2]), y1: y + 7, y2: y + 7, stroke: "var(--ink-2)", "stroke-width": 1.5 }, svg);
      shape("circle", { cx: x(r.small[0]), cy: y + 7, r: 4.5, fill: "var(--surface)", stroke: "var(--ink-2)", "stroke-width": 2 }, svg);
      shape("line", { x1: x(r.large[1]), x2: x(r.large[2]), y1: y - 5, y2: y - 5, stroke: "var(--data)", "stroke-width": 2 }, svg);
      shape("circle", { cx: x(r.large[0]), cy: y - 5, r: 5.5, fill: "var(--data)", stroke: "var(--surface)", "stroke-width": 2 }, svg);
      const hit = shape("rect", { x: 0, y: y - rowHeight / 2, width: W, height: rowHeight, fill: "transparent", tabindex: 0,
        "aria-label": `${r.label}. Claude Opus 5.6 ${r.largeWords}, Claude Haiku 5.5 ${r.smallWords}.` }, svg);
      const lines = [r.label, `Claude Opus 5.6: ${r.largeWords}`, `Claude Haiku 5.5: ${r.smallWords}`];
      hit.addEventListener("pointermove", (event) => {
        const frame = host.getBoundingClientRect();
        tip.show(lines, event.clientX - frame.left, y);
      });
      hit.addEventListener("focus", () => tip.show(lines, x(r.large[0]), y));
      hit.addEventListener("pointerleave", tip.hide);
      hit.addEventListener("blur", tip.hide);
    });
  }

  const table = el("table", {}, $("forecast-table"));
  const head = el("tr", {}, el("thead", {}, table));
  ["What the model saw", "Claude Opus 5.6", "Claude Haiku 5.5"].forEach((name) => el("th", {}, head, name));
  const body = el("tbody", {}, table);
  rows.forEach((r) => {
    const line = el("tr", {}, body);
    [W_SMALL() ? r.short : r.label, r.largeWords, r.smallWords].forEach((cell) => el("td", {}, line, cell));
  });
  draw();
  onResize(draw);
})();

// ------------------------------------------------------------------ 2. the order book around an event
(function bookChart() {
  const host = $("book-chart"), slider = $("book-time"), readout = $("book-readout"), showButton = $("book-show");
  const select = $("book-event"), legend = $("book-legend"), tableHost = $("book-table"), sliderLabel = $("book-time-label");
  const axis = $("book-axis");
  const events = DATA.book.events, seconds = DATA.book.seconds;
  const MEASURES = {
    size: { axis: "Size at the best bid and ask, percent of the usual level", unit: "%",
      says: (v) => `the book held ${v}% of its usual size` },
    cost: { axis: "Cost of a trade of one million dollars, basis points", unit: " bp",
      says: (v) => `a trade of one million dollars cost ${v} basis points` },
    spread: { axis: "Spread between the best bid and ask, basis points", unit: " bp",
      says: (v) => `the spread was ${v} basis points` },
  };
  // How many digits a measure shows for the event at hand, and the days that the event is compared with.
  const digits = () => state.event.digits[state.measure];
  const others = () => state.event.others[state.measure];
  const shown = (v) => v.toFixed(digits());
  // The lowest and the highest of the other days. One day of comparison has one value.
  const range = (low, high, unit) => others().one || shown(low) === shown(high) ? shown(low) + unit : `${shown(low)} to ${shown(high)}${unit}`;
  const state = { event: events[0], measure: "size", t: -60, shown: false, who: "" };
  events.forEach((event, i) => el("option", { value: i }, select, event.label));
  // The paths that are drawn: the median of the group, or one symbol when the page holds such paths.
  const paths = () => state.who ? state.event.by[state.who] : state.event;
  if (events[0].by) {
    const who = el("select", { id: "book-who", "aria-label": "Funds" });
    el("option", { value: "" }, who, "Median of the group");
    Object.keys(events[0].by).forEach((symbol) => el("option", { value: symbol }, who, symbol));
    select.after(who);
    who.addEventListener("change", () => { state.who = who.value; refresh(); });
  }

  const clock = (event, s) => {
    const minutes = event.hour * 60 + Math.floor(s / 60);
    return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
  };
  function span(s) {
    const minutes = Math.floor(s / 60), rest = s % 60, parts = [];
    if (minutes) parts.push(`${minutes} ${minutes === 1 ? "minute" : "minutes"}`);
    if (rest || !minutes) parts.push(`${rest} seconds`);
    return parts.join(" ");
  }
  const moment = (event, t) => t < 0 ? `${span(-t)} before ${clock(event, 0)}`
    : t === 0 ? `In the first ten seconds after ${clock(event, 0)}` : `${span(t)} after ${clock(event, 0)}`;
  const capital = (text) => text[0].toUpperCase() + text.slice(1);
  const index = (t) => Math.max(0, Math.min(seconds.length - 1, Math.round((t - seconds[0]) / 10)));

  function niceStep(top) {
    const rough = top / 5, power = Math.pow(10, Math.floor(Math.log10(rough))), unit = rough / power;
    return (unit < 1.5 ? 1 : unit < 3.5 ? 2 : unit < 7.5 ? 5 : 10) * power;
  }

  function draw() {
    host.replaceChildren();
    const event = state.event, measure = MEASURES[state.measure];
    const series = paths()[state.measure], low = paths().low[state.measure], high = paths().high[state.measure];
    const W = host.clientWidth, H = Math.round(Math.max(250, Math.min(380, W * 0.56)));
    const left = 40, right = 12, top = 26, bottom = 28;
    const all = series.concat(high).filter((v) => v !== null);
    const step = state.measure === "size" ? 25 : niceStep(Math.max(...all) * 1.05);
    const ceiling = Math.ceil(Math.max(...all) * 1.02 / step) * step;
    const x = (s) => left + (s - seconds[0]) / (seconds[seconds.length - 1] + 10 - seconds[0]) * (W - left - right);
    const y = (v) => H - bottom - v / ceiling * (H - top - bottom);
    const svg = shape("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": `${measure.axis}, around ${clock(event, 0)}. The numbers are in the table below.` }, host);
    const tip = makeTip(host);
    const text = (attributes, words) => shape("text", Object.assign({ "font-size": 12, fill: "var(--ink-2)", "font-family": "var(--sans)" },
      attributes), svg, words);

    for (let v = 0; v <= ceiling + 1e-9; v += step) {
      shape("line", { x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: "var(--grid)" }, svg);
      text({ x: left - 6, y: y(v) + 4, "text-anchor": "end" }, +v.toFixed(2) + (state.measure === "size" && v === ceiling ? "%" : ""));
    }
    for (let s = seconds[0]; s <= seconds[seconds.length - 1] + 10; s += W < 520 ? 600 : 300) {
      shape("line", { x1: x(s), x2: x(s), y1: H - bottom, y2: H - bottom + 5, stroke: "var(--rule)" }, svg);
      text({ x: x(s), y: H - bottom + 19, "text-anchor": s > seconds[seconds.length - 1] ? "end" : "middle" }, clock(event, s));
    }

    // The other days: from the lowest to the highest of them.
    let band = "", back = "";
    seconds.forEach((s, i) => {
      if (low[i] === null || high[i] === null) return;
      band += `${band ? "L" : "M"}${x(s + 5).toFixed(1)} ${y(high[i]).toFixed(1)}`;
      back = `L${x(s + 5).toFixed(1)} ${y(low[i]).toFixed(1)}` + back;
    });
    // One day of comparison has no range. It is drawn as a line in a grey that can be seen on white.
    if (others().one) shape("path", { d: band, fill: "none", stroke: "#8B94A1", "stroke-width": 2, "stroke-linejoin": "round" }, svg);
    else shape("path", { d: band + back + "Z", fill: "var(--band)" }, svg);
    shape("line", { x1: x(0), x2: x(0), y1: top, y2: H - bottom, stroke: "var(--ink)", "stroke-width": 1 }, svg);
    text({ x: x(0) + 5, y: top - 9, fill: "var(--ink)" }, `${clock(event, 0)}, ${event.what}`);

    // The day itself.
    if (state.shown) {
      let d = "", pen = false;
      seconds.forEach((s, i) => {
        if (series[i] === null) { pen = false; return; }
        d += `${pen ? "L" : "M"}${x(s + 5).toFixed(1)} ${y(series[i]).toFixed(1)}`;
        pen = true;
      });
      const line = shape("path", { d, fill: "none", stroke: "var(--data)", "stroke-width": 2, "stroke-linejoin": "round" }, svg);
      if (state.draw && !CALM) {
        const length = line.getTotalLength();
        line.style.strokeDasharray = length;
        line.style.strokeDashoffset = length;
        line.getBoundingClientRect();
        line.style.transition = "stroke-dashoffset 1.6s ease-out";
        line.style.strokeDashoffset = 0;
      }
      state.draw = false;
    }

    // The visitor's line.
    const mine = shape("g", {}, svg);
    function place() {
      mine.replaceChildren();
      const px = x(state.t + 5);
      shape("line", { x1: px, x2: px, y1: top, y2: H - bottom, stroke: "var(--you)", "stroke-width": 2.5 }, mine);
      shape("circle", { cx: px, cy: H - bottom, r: 8, fill: "var(--you)", stroke: "var(--surface)", "stroke-width": 2 }, mine);
      if (state.shown && series[index(state.t)] !== null) {
        shape("circle", { cx: px, cy: y(series[index(state.t)]), r: 5, fill: "var(--data)", stroke: "var(--surface)", "stroke-width": 2 }, mine);
      }
    }
    place();

    // Pointer: a press or a drag moves the line. Without a press, a small box shows the numbers under the pointer.
    const pad = shape("rect", { x: left, y: 0, width: W - left - right, height: H - bottom + 10, fill: "transparent", style: "cursor: ew-resize" }, svg);
    const timeAt = (event_) => {
      const frame = svg.getBoundingClientRect();
      const s = seconds[0] + (event_.clientX - frame.left - left) / (W - left - right) * (seconds[seconds.length - 1] + 10 - seconds[0]);
      return Math.max(+slider.min, Math.min(+slider.max, Math.floor(s / 10) * 10));
    };
    let held = false;
    const move = (event_) => { state.t = timeAt(event_); slider.value = state.t; place(); say(); };
    pad.addEventListener("pointerdown", (event_) => { held = true; pad.setPointerCapture(event_.pointerId); tip.hide(); move(event_); });
    pad.addEventListener("pointerup", () => { held = false; });
    pad.addEventListener("pointercancel", () => { held = false; });
    pad.addEventListener("pointerleave", tip.hide);
    pad.addEventListener("pointermove", (event_) => {
      if (held) return move(event_);
      const frame = svg.getBoundingClientRect();
      const s = seconds[0] + (event_.clientX - frame.left - left) / (W - left - right) * (seconds[seconds.length - 1] + 10 - seconds[0]);
      const i = index(Math.floor(s / 10) * 10), lines = [capital(moment(event, seconds[i]))];
      const value = (v) => v === null ? "no value" : shown(v) + measure.unit;
      if (state.shown) lines.push(`${event.day}: ${value(series[i])}`);
      lines.push(`${capital(others().label)}: ${low[i] === null ? "no value" : range(low[i], high[i], measure.unit)}`);
      tip.show(lines, event_.clientX - frame.left, event_.clientY - frame.top);
    });
  }

  function say() {
    const event = state.event, measure = MEASURES[state.measure], i = index(state.t);
    const value = paths()[state.measure][i], low = paths().low[state.measure][i], high = paths().high[state.measure][i];
    readout.replaceChildren();
    if (low === null || high === null) {
      readout.append(`${capital(moment(event, state.t))}: no value for this measure.`);
      return;
    }
    if (!state.shown) {
      readout.append(`You pull your quotes ${moment(event, state.t)}. On ${others().label}: ${range(low, high, measure.unit)}.`);
      return;
    }
    if (value === null) {
      readout.append(`${capital(moment(event, state.t))} the Nasdaq book held less than one million dollars on one side.`);
      return;
    }
    el("b", {}, readout, `${capital(moment(event, state.t))} ${measure.says(shown(value))}.`);
    readout.append(` On ${others().label}: ${range(low, high, measure.unit)}.`);
  }

  function describe() {
    const event = state.event, measure = MEASURES[state.measure];
    legend.replaceChildren();
    const item = (kind, words, color) => {
      const one = el("span", {}, legend), key = el("i", { class: "key " + kind }, one);
      if (color) key.style.background = color;
      one.append(words);
    };
    if (state.shown) item("line", event.day, "var(--data)");
    if (others().one) item("line", others().label, "#8B94A1");
    else item("box", `${others().label}, lowest to highest`);
    item("you", "your line");
    tableHost.replaceChildren();
    if (!state.shown) return;
    const table = el("table", {}, tableHost), head = el("tr", {}, el("thead", {}, table));
    ["Time", shortDate(event.day), capital(others().label)].forEach((name) => el("th", {}, head, name));
    const body = el("tbody", {}, table), value = (v) => v === null ? "" : shown(v) + measure.unit;
    [-600, -300, -180, -120, -60, -30, -10, 0, 10, 30, 60, 120, 300, 600, 1190].forEach((t) => {
      const i = index(t), line = el("tr", {}, body);
      const low = paths().low[state.measure][i], high = paths().high[state.measure][i];
      [t === 0 ? "First ten seconds after" : `${span(Math.abs(t))} ${t < 0 ? "before" : "after"}`, value(paths()[state.measure][i]),
        low === null ? "" : range(low, high, measure.unit)].forEach((cell) => el("td", {}, line, cell));
    });
  }

  function refresh() {
    slider.max = state.shown ? seconds[seconds.length - 1] : -10;
    state.t = Math.min(state.t, +slider.max);
    slider.value = state.t;
    sliderLabel.textContent = state.shown ? "Move the line along the day" : `Your moment, before ${clock(state.event, 0)}`;
    showButton.hidden = state.shown;
    axis.textContent = `${MEASURES[state.measure].axis}. ${state.who ? state.who + " alone" : capital(state.event.group)}.`;
    draw();
    say();
    describe();
  }

  slider.addEventListener("input", () => { state.t = +slider.value; draw(); say(); });
  showButton.addEventListener("click", () => {
    state.shown = true;
    state.draw = true;
    refresh();
    slider.focus();       // the button is gone now, so the keyboard goes on at the line
  });
  select.addEventListener("change", () => { state.event = events[+select.value]; state.shown = true; state.draw = true; refresh(); });
  document.querySelectorAll("input[name=book-measure]").forEach((radio) => radio.addEventListener("change", () => {
    state.measure = radio.value;
    refresh();
  }));
  refresh();
  onResize(draw);
})();

// ------------------------------------------------------------------ 2. the last minute, second by second
(function minuteChart() {
  const host = $("minute-chart"), legend = $("minute-legend"), tableHost = $("minute-table");
  const M = DATA.minute, seconds = M.seconds;
  // One look for each Fed day: colour, width of the line, dashes.
  const LOOK = [["var(--deep)", 1.5, "5 3"], ["var(--deep)", 1.5, ""], ["var(--data)", 2.5, ""]];
  const TICKS = [1, 2, 5, 10, 20];

  function draw() {
    host.replaceChildren();
    const W = host.clientWidth, H = Math.round(Math.max(230, Math.min(340, W * 0.5)));
    const left = 34, right = 12, top = 24, bottom = 28, floor = 0.7, ceiling = 40;
    const x = (s) => left + (s - seconds[0]) / (seconds[seconds.length - 1] - seconds[0]) * (W - left - right);
    const y = (v) => H - bottom - Math.log(v / floor) / Math.log(ceiling / floor) * (H - top - bottom);
    const svg = shape("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": "Cost of a trade of one million dollars for every second around 14:00, as a multiple of the usual cost, on a log scale. The numbers are in the table below." }, host);
    const tip = makeTip(host);
    const text = (attributes, words) => shape("text", Object.assign({ "font-size": 12, fill: "var(--ink-2)", "font-family": "var(--sans)" },
      attributes), svg, words);
    TICKS.forEach((v) => {
      shape("line", { x1: left, x2: W - right, y1: y(v), y2: y(v), stroke: "var(--grid)" }, svg);
      text({ x: left - 6, y: y(v) + 4, "text-anchor": "end" }, v + (v === TICKS[TICKS.length - 1] ? "×" : ""));
    });
    for (let s = -60; s <= 60; s += W < 420 ? 30 : 15) {
      shape("line", { x1: x(s), x2: x(s), y1: H - bottom, y2: H - bottom + 5, stroke: "var(--rule)" }, svg);
      text({ x: x(s), y: H - bottom + 19, "text-anchor": s === 60 ? "end" : s === -60 ? "start" : "middle" },
        s === 0 ? "14:00:00" : (s > 0 ? "+" : "\u2212") + Math.abs(s) + " s");
    }
    let band = "", back = "";
    seconds.forEach((s, i) => {
      band += `${band ? "L" : "M"}${x(s).toFixed(1)} ${y(M.high[i]).toFixed(1)}`;
      back = `L${x(s).toFixed(1)} ${y(M.low[i]).toFixed(1)}` + back;
    });
    shape("path", { d: band + back + "Z", fill: "var(--band)" }, svg);
    shape("line", { x1: x(0), x2: x(0), y1: top, y2: H - bottom, stroke: "var(--ink)", "stroke-width": 1 }, svg);
    M.days.forEach((day, k) => {
      const d = seconds.map((s, i) => `${i ? "L" : "M"}${x(s).toFixed(1)} ${y(day.times[i]).toFixed(1)}`).join("");
      const look = { d, fill: "none", stroke: LOOK[k][0], "stroke-width": LOOK[k][1], "stroke-linejoin": "round" };
      if (LOOK[k][2]) look["stroke-dasharray"] = LOOK[k][2];
      shape("path", look, svg);
    });
    const mark = shape("line", { y1: top, y2: H - bottom, stroke: "var(--ink-2)", "stroke-width": 1, visibility: "hidden" }, svg);
    const pad = shape("rect", { x: left, y: 0, width: W - left - right, height: H - bottom, fill: "transparent", tabindex: 0,
      style: "outline: none", "aria-label": "Move with the arrow keys to read the cost of each second." }, svg);
    let at = seconds.indexOf(-1);
    const show = (i, px, py) => {
      at = Math.max(0, Math.min(seconds.length - 1, i));
      const s = seconds[at];
      mark.setAttribute("x1", x(s)); mark.setAttribute("x2", x(s)); mark.setAttribute("visibility", "visible");
      const lines = [s === 0 ? "14:00:00" : `${Math.abs(s)} ${Math.abs(s) === 1 ? "second" : "seconds"} ${s < 0 ? "before" : "after"} 14:00:00`];
      M.days.forEach((day) => lines.push(`${day.day}: ${day.times[at].toFixed(1)} times`));
      lines.push(`${M.others}: ${M.low[at].toFixed(1)} to ${M.high[at].toFixed(1)} times`);
      tip.show(lines, px === undefined ? x(s) : px, py === undefined ? top + 40 : py);
    };
    const hide = () => { tip.hide(); mark.setAttribute("visibility", "hidden"); };
    pad.addEventListener("pointermove", (event) => {
      const frame = svg.getBoundingClientRect();
      const s = seconds[0] + (event.clientX - frame.left - left) / (W - left - right) * (seconds[seconds.length - 1] - seconds[0]);
      show(Math.round(s) - seconds[0], event.clientX - frame.left, event.clientY - frame.top);
    });
    pad.addEventListener("pointerleave", hide);
    pad.addEventListener("focus", () => show(at));
    pad.addEventListener("blur", hide);
    pad.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 }[event.key];
      if (!step) return;
      event.preventDefault();
      show(at + step);
    });
  }

  M.days.forEach((day, k) => {
    const one = el("span", {}, legend), key = el("i", { class: "key " + (LOOK[k][2] ? "dashes" : "line") }, one);
    if (!LOOK[k][2]) key.style.background = LOOK[k][0];
    one.append(day.day);
  });
  const others = el("span", {}, legend);
  el("i", { class: "key box" }, others);
  others.append(`${M.others}, lowest to highest`);

  const table = el("table", {}, tableHost), head = el("tr", {}, el("thead", {}, table));
  ["Second"].concat(M.days.map((day) => shortDate(day.day)), [M.others]).forEach((name) => el("th", {}, head, name));
  const body = el("tbody", {}, table);
  [-60, -30, -10, -5, -2, -1, 0, 1, 2, 5, 10, 30, 60].forEach((s) => {
    const i = seconds.indexOf(s), line = el("tr", {}, body);
    [String(s)].concat(M.days.map((day) => day.times[i].toFixed(1)), [`${M.low[i].toFixed(1)} to ${M.high[i].toFixed(1)}`]).forEach((cell) => el("td", {}, line, cell));
  });
  draw();
  onResize(draw);
})();

// ------------------------------------------------------------------ 3. the engine in the page
(function engineDemo() {
  const status = $("engine-status"), ladder = $("engine-ladder"), log = $("engine-log");
  const stepButton = $("engine-step"), playButton = $("engine-play"), runButton = $("engine-run");
  const LEVELS = 6, BUY = 66, SELL = 83;
  let loading = null;

  const timing = $("engine-timing");
  DATA.engine.timing.forEach((r) => {
    const line = el("tr", {}, timing);
    [r.label, r.seconds.toFixed(1), r.rate.toFixed(2)].forEach((cell) => el("td", {}, line, cell));
  });

  // The engine asks its host for files. The page has none, so every such call answers "no such file".
  function unavailable() {
    status.textContent = "This browser did not start the engine, so the two boxes above stay empty. The numbers of the native build are in the table below.";
    [stepButton, playButton, runButton].forEach((button) => { button.disabled = true; });
  }

  function load() {
    if (!loading) {
      loading = (async () => {
        if (typeof WebAssembly !== "object") throw new Error("no WebAssembly");
        const bytes = Uint8Array.from(atob(ENGINE_WASM), (c) => c.charCodeAt(0));
        const host = new Proxy({}, { get: (_, name) => name === "proc_exit" ? () => { throw new Error("the engine stopped"); } : () => 8 });
        const { instance } = await WebAssembly.instantiate(bytes, { wasi_snapshot_preview1: host });
        instance.exports._initialize();
        return instance.exports;
      })();
      loading.catch(unavailable);
    }
    return loading;
  }

  // ---- message by message
  const slow = { feed: null, bytes: new DataView(new ArrayBuffer(1 << 16)), queue: [], place: 0, levels: 0, before: new Map(), ready: false, timer: 0 };

  function give(engine, from, size) {
    new Uint8Array(engine.memory.buffer, slow.place, size).set(new Uint8Array(slow.bytes.buffer, from, size));
    engine.feed(slow.place, size);
  }

  async function begin() {
    const engine = await load();
    engine.start();
    slow.feed = makeFeed({ seed: 14, symbols: 1, liveOrders: 60, gapNs: 250e6 });
    if (!slow.place) {
      slow.place = engine.reserve(1 << 16);
      slow.levels = engine.reserve(8 * 3 * LEVELS);
    }
    give(engine, 0, slow.feed.open(slow.bytes, 0));
    give(engine, 0, slow.feed.write(slow.bytes, 0, 300));
    slow.queue = [];
    slow.before = new Map();
    slow.ready = true;
    log.replaceChildren();
    el("div", {}, log, "300 messages read. The book of MADEUP1 stands as shown.");
    show(engine);
  }

  function read(engine, side) {
    const n = engine.top_levels(1, side, LEVELS, slow.levels);
    const numbers = new Float64Array(engine.memory.buffer, slow.levels, 3 * n);
    return Array.from({ length: n }, (_, i) => ({ price: numbers[3 * i], shares: numbers[3 * i + 1], orders: numbers[3 * i + 2] }));
  }

  function show(engine) {
    const asks = read(engine, SELL), bids = read(engine, BUY);
    const most = Math.max(1, ...asks.concat(bids).map((level) => level.shares)), now = new Map();
    ladder.replaceChildren();
    const head = el("div", { class: "level head" }, ladder);
    ["price", "", "shares", "orders"].forEach((name) => el("span", {}, head, name));
    const line = (level, side) => {
      const key = side + level.price, same = slow.before.get(key) === level.shares;
      now.set(key, level.shares);
      const row = el("div", { class: `level ${side}${slow.before.size && !same ? " changed" : ""}` }, ladder);
      el("span", {}, row, (level.price / 10000).toFixed(2));
      el("div", { class: "bar", style: `width:${Math.max(1, level.shares / most * 100).toFixed(1)}%` }, row);
      el("span", {}, row, whole(level.shares));
      el("span", {}, row, level.orders);
    };
    asks.slice().reverse().forEach((level) => line(level, "ask"));
    const gap = asks.length && bids.length ? ((asks[0].price - bids[0].price) / 10000).toFixed(2) : "";
    el("div", { class: "gap" }, ladder, gap ? `asks above, bids below, spread ${gap}` : "one side is empty");
    bids.forEach((level) => line(level, "bid"));
    slow.before = now;
  }

  // One message in words.
  function words(view, at) {
    const m = at + 2, type = String.fromCharCode(view.getUint8(m));
    const number = (p) => view.getUint32(p) * 4294967296 + view.getUint32(p + 4);
    const price = (p) => (view.getUint32(p) / 10000).toFixed(2);
    switch (type) {
      case "A": case "F": return `${type}  new ${view.getUint8(m + 19) === BUY ? "buy" : "sell"} order ${number(m + 11)}: ${view.getUint32(m + 20)} at ${price(m + 32)}`;
      case "E": return `E  order ${number(m + 11)} executed: ${view.getUint32(m + 19)} shares`;
      case "C": return `C  order ${number(m + 11)} executed: ${view.getUint32(m + 19)} shares at ${price(m + 32)}`;
      case "X": return `X  order ${number(m + 11)} cancelled in part: ${view.getUint32(m + 19)} shares`;
      case "D": return `D  order ${number(m + 11)} deleted`;
      case "U": return `U  order ${number(m + 11)} replaced by ${number(m + 19)}: ${view.getUint32(m + 27)} at ${price(m + 31)}`;
      case "P": return `P  trade against a hidden order: ${view.getUint32(m + 20)} at ${price(m + 32)}`;
      default: return type;
    }
  }

  async function step() {
    const engine = await load();
    if (!slow.ready) await begin();
    if (!slow.queue.length) {
      const end = slow.feed.write(slow.bytes, 0, 1);
      for (let at = 0; at < end;) {
        const size = slow.bytes.getUint16(at) + 2;
        slow.queue.push([at, size]);
        at += size;
      }
    }
    const [at, size] = slow.queue.shift();
    give(engine, at, size);
    log.prepend(el("div", {}, null, words(slow.bytes, at)));
    while (log.children.length > 5) log.lastChild.remove();
    show(engine);
  }

  function play(on) {
    clearInterval(slow.timer);
    slow.timer = on ? setInterval(() => step().catch(() => { play(false); unavailable(); }), 450) : 0;
    playButton.textContent = on ? "Pause" : "Play";
    playButton.setAttribute("aria-pressed", on ? "true" : "false");
  }

  stepButton.addEventListener("click", () => { play(false); step().catch(unavailable); });
  playButton.addEventListener("click", () => play(!slow.timer));

  // ---- at full speed
  const speed = $("engine-speed"), checks = $("engine-checks"), progress = $("engine-progress");
  const pause = () => new Promise((done) => setTimeout(done, 0));
  let fastPlace = 0;

  async function run() {
    const engine = await load();
    play(false);
    slow.ready = false;
    runButton.disabled = true;
    stepButton.disabled = true;
    playButton.disabled = true;
    checks.replaceChildren();
    speed.textContent = "\u00a0";
    progress.hidden = false;
    progress.value = 0;
    await pause();
    engine.start();
    const TOTAL = 2000000, PART = 100000;
    const feed = makeFeed({ seed: 20261227, symbols: 8, liveOrders: 40000, gapNs: Math.floor(20000e9 / TOTAL) });
    const room = (PART + feed.largestBurst + 64) * feed.longestMessage;
    const local = new DataView(new ArrayBuffer(room));
    if (!fastPlace) fastPlace = engine.reserve(room);
    let seconds = 0, at = feed.open(local, 0);
    while (feed.messages() < TOTAL) {
      at = feed.write(local, at, Math.min(PART, TOTAL - feed.messages()));
      new Uint8Array(engine.memory.buffer, fastPlace, at).set(new Uint8Array(local.buffer, 0, at));
      const from = performance.now();
      engine.feed(fastPlace, at);
      seconds += (performance.now() - from) / 1000;
      at = 0;
      progress.value = feed.messages() / TOTAL;
      await pause();
    }
    const messages = engine.counter(0);
    speed.textContent = `${(messages / seconds / 1e6).toFixed(1)} million`;
    el("small", {}, speed, "messages a second, in this browser");
    const line = (good, text) => {
      const row = el("div", {}, checks);
      el("span", { class: good ? "ok" : "bad" }, row, good ? "ok  " : "NO  ");
      row.append(text);
    };
    el("div", {}, checks, `${whole(messages)} messages in ${seconds.toFixed(2)} seconds inside the engine`);
    const broken = ENGINE_CHECKS.filter((name) => engine.counter(ENGINE_COUNTERS.indexOf(name)) !== 0);
    line(broken.length === 0, broken.length === 0 ? `${ENGINE_CHECKS.length} checks of the book, each one 0` : `checks that are not 0: ${broken.join(", ")}`);
    const open = engine.counter(ENGINE_COUNTERS.indexOf("live_orders"));
    line(open === feed.liveOrders(), `open orders at the end: engine ${whole(open)}, feed ${whole(feed.liveOrders())}`);
    const levels = slow.levels || (slow.levels = engine.reserve(8 * 3 * LEVELS));
    let agree = 0;
    feed.symbols.forEach((name, k) => {
      const same = [["B", BUY], ["S", SELL]].every(([letter, side]) => {
        const own = feed.best(k, letter), n = engine.top_levels(k + 1, side, 1, levels);
        const [price, shares, orders] = new Float64Array(engine.memory.buffer, levels, 3);
        return own && n === 1 && own.price === price && own.shares === shares && own.orders === orders;
      });
      agree += same;
    });
    line(agree === feed.symbols.length, `best bid and ask: the engine and the feed's own book agree for ${agree} of ${feed.symbols.length} symbols`);
    el("div", {}, checks, "messages by type: " + ["A", "F", "E", "C", "X", "D", "U", "P"].map((type) =>
      `${type} ${whole(engine.messages_of_type(type.charCodeAt(0)))}`).join(", "));
    progress.hidden = true;
    runButton.disabled = false;
    stepButton.disabled = false;
    playButton.disabled = false;
    runButton.textContent = "Run 2 million messages again";
    await begin();
  }

  runButton.addEventListener("click", () => run().catch(() => {
    unavailable();
    status.textContent = "The engine stopped with an error in this browser. The numbers of the native build are in the table below.";
  }));

  // Start the engine when the visitor comes near this part of the page.
  if (typeof WebAssembly !== "object") {
    load().catch(() => {});
  } else if ("IntersectionObserver" in window) {
    const watch = new IntersectionObserver((seen) => {
      if (!seen.some((entry) => entry.isIntersecting)) return;
      watch.disconnect();
      begin().catch(unavailable);
    }, { rootMargin: "600px" });
    watch.observe($("engine-panel"));
  }
})();
