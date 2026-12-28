"""Draws the two pictures of the page folder from the result files.

  python3 report/pictures.py        writes docs/preview.png and docs/book.gif

preview.png is the picture that a shared link shows. book.gif is the moving picture in the README: the size at the
best bid and ask on 10 December 2025, step by step. Both are drawn from report/numbers.json and from the public
table of medians. It needs matplotlib and Pillow.
"""
import json
import os
import re
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from collect_numbers import FED_DAYS, STEPS, load_medians  # noqa: E402

PAPER, WHITE, INK, MUTED, BLUE, NAVY, BAND, GRID, RULE = "#F3F4F6", "#FFFFFF", "#16202E", "#5B6472", "#257DE0", "#0E3D7E", "#D5DAE1", "#E7E9ED", "#8B94A1"
DAY = "2025-12-10"


def other_days(table):
    return [table[(d, 14, "ten_etfs")]["size"] for d in sorted({k[0] for k in table}) if d not in FED_DAYS]


def preview(n, table):
    """1200 by 630 pixels: the headline and one small picture for each half."""
    fig = plt.figure(figsize=(12, 6.3), dpi=100, facecolor=PAPER)
    fig.text(0.05, 0.86, "Too good to trade", fontsize=46, fontweight="bold", color=NAVY, family="DejaVu Serif", va="center")
    fig.text(0.05, 0.745, "What a backtest on Fed statements hides: the model's memory and a thin order book", fontsize=17.5, color=INK,
             family="DejaVu Serif", va="center")
    left = fig.add_axes([0.05, 0.13, 0.42, 0.5], facecolor=WHITE)
    right = fig.add_axes([0.53, 0.13, 0.42, 0.5], facecolor=WHITE)
    for ax in (left, right):
        for side in ("top", "right", "left", "bottom"):
            ax.spines[side].set_color(BAND)
    rows = [("Text and date", n["forecast_right_opus_full"], BLUE), ("Date alone", n["forecast_right_opus_date"], BLUE),
            ("Hidden text", n["forecast_right_opus_neutered"], BLUE), ("Best simple rule", n["forecast_rule_best"], RULE)]
    for i, (name, value, colour) in enumerate(rows):
        y = len(rows) - 1 - i
        left.barh(y, value, height=0.56, left=0, color=colour)
        left.text(-2, y, name, ha="right", va="center", fontsize=14, color=INK)
        left.text(value + 1.5, y, f"{value:.0f}%", ha="left", va="center", fontsize=14, fontweight="bold", color=INK)
    left.set_xlim(-52, 112)
    left.set_ylim(-0.7, len(rows) - 0.3)
    left.set_xticks([])
    left.set_yticks([])
    left.set_title("1. The forecast is memory: right direction", fontsize=14.5, color=MUTED, loc="left", pad=10)
    minutes = [(t + 5) / 60 for t in STEPS]
    others = other_days(table)
    right.fill_between(minutes, [min(o[t] for o in others) for t in STEPS], [max(o[t] for o in others) for t in STEPS], color=BAND, lw=0)
    for d, colour, width in (("2019-01-30", NAVY, 1.1), ("2019-10-30", NAVY, 1.1), (DAY, BLUE, 2.2)):
        right.plot(minutes, [table[(d, 14, "ten_etfs")]["size"][t] for t in STEPS], color=colour, lw=width)
    right.axvline(0, color=INK, lw=1)
    right.set_xlim(-10, 20)
    right.set_ylim(0, 135)
    right.set_xticks([-10, 0, 10, 20])
    right.set_xticklabels(["13:50", "14:00", "14:10", "14:20"], fontsize=12, color=MUTED)
    right.set_yticks([0, 50, 100])
    right.set_yticklabels(["0", "50", "100%"], fontsize=12, color=MUTED)
    right.tick_params(length=0)
    right.set_title("2. The book is thin at the release: size on three Fed days", fontsize=14.5, color=MUTED, loc="left", pad=10)
    fig.text(0.05, 0.05, "Mehmet Tugsuz", fontsize=13, color=MUTED, va="center")
    fig.text(0.95, 0.05, "With a C++ order book engine that runs in the page", fontsize=13, color=MUTED, va="center", ha="right")
    fig.savefig(os.path.join(ROOT, "docs", "preview.png"), dpi=100, facecolor=PAPER)
    plt.close(fig)


def book_gif(table):
    """The book of 10 December 2025 in 10-second steps: the size falls before 14:00 and comes back slowly."""
    size, others = table[(DAY, 14, "ten_etfs")]["size"], other_days(table)
    minutes = [(t + 5) / 60 for t in STEPS]
    values = [size[t] for t in STEPS]
    fig = plt.figure(figsize=(7.2, 4.05), dpi=100, facecolor=WHITE)
    ax = fig.add_axes([0.085, 0.13, 0.885, 0.66])
    fig.text(0.02, 0.94, "Orders leave the book before a Fed statement", fontsize=14, fontweight="bold", color=NAVY, va="center")
    funds = len(re.search(r'"ten_etfs": \[(.*?)\]', open(os.path.join(ROOT, "order_book", "python", "public_tables.py")).read(), re.S).group(1).split(","))
    fig.text(0.02, 0.865, f"Size at the best bid and ask, in percent of its usual level. Median of {funds} large ETFs on Nasdaq, "
             f"{int(DAY[8:])} December {DAY[:4]}.", fontsize=10,
             color=MUTED, va="center")
    ax.fill_between(minutes, [min(o[t] for o in others) for t in STEPS], [max(o[t] for o in others) for t in STEPS], color=BAND, lw=0)
    ax.text(19.8, 134, f"{len(others)} other days, lowest to highest", ha="right", va="center", fontsize=9.5, color=MUTED)
    ax.axvline(0, color=INK, lw=0.8)
    ax.text(0.3, 133, "14:00, statement", ha="left", va="center", fontsize=9.5, color=INK)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
    ax.set_xlim(-10, 20)
    ax.set_ylim(0, 140)
    ax.set_xticks([-10, -5, 0, 5, 10, 15, 20])
    ax.set_xticklabels(["13:50", "13:55", "14:00", "14:05", "14:10", "14:15", "14:20"], fontsize=9.5, color=MUTED)
    ax.set_yticks([0, 25, 50, 75, 100, 125])
    ax.set_yticklabels(["0", "25", "50", "75", "100", "125%"], fontsize=9.5, color=MUTED)
    ax.tick_params(length=3, color=RULE)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    line, = ax.plot([], [], color=BLUE, lw=2)
    dot, = ax.plot([], [], "o", color=BLUE, ms=7, mec=WHITE, mew=1.5)
    label = ax.text(0, 0, "", fontsize=12, fontweight="bold", color=NAVY, va="center")

    frames = []
    for k in range(len(STEPS)):
        line.set_data(minutes[:k + 1], values[:k + 1])
        dot.set_data([minutes[k]], [values[k]])
        label.set_text(f"{values[k]:.0f}%")
        near_edge = minutes[k] > 17.5
        label.set_position((minutes[k] - 0.2 if near_edge else minutes[k] + 0.5, values[k] + (16 if near_edge else 9)))
        label.set_ha("right" if near_edge else "left")
        fig.canvas.draw()
        frames.append(np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy())
    plt.close(fig)
    # One palette for all frames, taken from the last one, which shows every colour of the picture.
    palette = Image.fromarray(frames[-1]).quantize(colors=48, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    images = [Image.fromarray(f).quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    wait = [60] * len(images)
    wait[-1] = 3000
    images[0].save(os.path.join(ROOT, "docs", "book.gif"), save_all=True, append_images=images[1:], duration=wait, loop=0, optimize=False)


def main():
    n = json.load(open(os.path.join(HERE, "numbers.json")))
    table = load_medians()
    preview(n, table)
    print("written: docs/preview.png")
    book_gif(table)
    print(f"written: docs/book.gif, {os.path.getsize(os.path.join(ROOT, 'docs', 'book.gif')):,} bytes")


if __name__ == "__main__":
    main()
