"""Draws the figures of the report from the result files.

  python3 report/figures.py        writes four files into report/figures/

It needs matplotlib. Run report/collect_numbers.py first: the numbers come from report/numbers.json and from the two
public tables in order_book/results/ (the medians of the 10-second steps, and the cost of every second).
"""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from collect_numbers import AUCTIONS, FED_DAYS, STEPS, load_cost_by_second, load_medians  # noqa: E402

BLUE, NAVY, GREY, BAND, INK, GRID = "#257DE0", "#0E3D7E", "#666666", "#D5DAE1", "#191919", "#E6E8EC"
VERSIONS = [("full", "Text and date"), ("date", "Only the date"), ("no_date", "Text without the date"),
            ("neutered", "Hidden text"), ("told", "Told to forget"), ("card", "Card with twelve fields")]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# One look for each Fed day, the same in every figure: (colour, line width, dashes).
LOOK = {"2025-12-10": (BLUE, 1.5, "-"), "2019-10-30": (NAVY, 0.9, "-"), "2019-01-30": (NAVY, 0.9, (0, (3, 1.6)))}


def short(day):
    return f"{int(day[8:])} {MONTHS[int(day[5:7]) - 1]} {day[:4]}"


def style():
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.titlelocation": "left", "axes.titleweight": "regular",
        "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6, "xtick.direction": "out",
        "ytick.direction": "out", "xtick.major.width": 0.6, "ytick.major.width": 0.6, "text.color": INK,
        "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "axes.edgecolor": INK, "legend.frameon": False,
        "savefig.dpi": 400, "savefig.bbox": "tight", "savefig.pad_inches": 0.03, "figure.dpi": 100})


def fed_day_handles():
    return [Line2D([], [], color=LOOK[d][0], lw=LOOK[d][1], ls=LOOK[d][2], label=short(d)) for d in FED_DAYS]


def forecast_figure(n):
    """What each model saw, against how often it named the right direction."""
    fig, ax = plt.subplots(figsize=(3.2, 2.3), layout="constrained")
    for row, (key, _) in enumerate(VERSIONS):
        y = len(VERSIONS) - 1 - row
        for who, shift, face in (("haiku", -0.17, "white"), ("opus", 0.17, BLUE)):
            value, low, high = (n[f"forecast_right_{who}_{key}{end}"] for end in ("", "_low", "_high"))
            colour = BLUE if who == "opus" else GREY
            ax.plot([low, high], [y + shift, y + shift], color=colour, lw=1.2, solid_capstyle="butt", zorder=2)
            ax.plot(value, y + shift, "o", color=colour, mfc=face, mew=1.1, ms=4.3, zorder=3)
    rule = n["forecast_rule_best"]
    ax.axvline(rule, color=GREY, lw=0.9, ls=(0, (4, 3)), zorder=1)
    ax.set_yticks(range(len(VERSIONS)))
    ax.set_yticklabels([name for _, name in VERSIONS][::-1], fontsize=8)
    ax.set_ylim(-0.6, len(VERSIONS) - 0.4)
    ax.set_xlim(38, 101)
    ax.set_xticks([40, 50, 60, 70, 80, 90, 100])
    ax.grid(axis="x", color=GRID, lw=0.6, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Right direction, percent")
    fig.suptitle("The date alone is as good as the text", x=0.01, ha="left", fontsize=9)
    fig.legend(handles=[Line2D([], [], color=BLUE, marker="o", mfc=BLUE, ms=4.3, lw=1.2, label="large model"),
                        Line2D([], [], color=GREY, marker="o", mfc="white", mew=1.1, ms=4.3, lw=1.2, label="small model"),
                        Line2D([], [], color=GREY, lw=0.9, ls=(0, (4, 3)), label=f"best simple rule, {rule:.0f}")],
               loc="outside lower center", ncols=2, handlelength=1.6, columnspacing=1.2, handletextpad=0.5, borderaxespad=0.2)
    return fig


def order_book_figure(table):
    """Size at the best bid and ask around 14:00: the three Fed days against the range of the other days."""
    days = sorted({k[0] for k in table})
    others = [table[(d, 14, "ten_etfs")]["size"] for d in days if d not in FED_DAYS]
    minutes = [(t + 5) / 60 for t in STEPS]                    # the middle of each 10-second step
    fig, ax = plt.subplots(figsize=(3.2, 2.3), layout="constrained")
    ax.fill_between(minutes, [min(o[t] for o in others) for t in STEPS], [max(o[t] for o in others) for t in STEPS],
                    color=BAND, lw=0, zorder=1)
    for d in ("2019-01-30", "2019-10-30", "2025-12-10"):
        colour, width, dashes = LOOK[d]
        ax.plot(minutes, [table[(d, 14, "ten_etfs")]["size"][t] for t in STEPS], color=colour, lw=width, ls=dashes, zorder=3)
    ax.axvline(0, color=INK, lw=0.6, zorder=2)
    ax.set_xlim(-10.2, 20.2)
    ax.set_ylim(0, 140)
    ax.set_xticks([-10, -5, 0, 5, 10, 15, 20])
    ax.set_yticks([0, 25, 50, 75, 100, 125])
    ax.set_xlabel("Minutes from the statement at 14:00")
    ax.set_ylabel("Size, % of usual level")
    fig.suptitle("Orders leave the book before the statement", x=0.01, ha="left", fontsize=9)
    fig.legend(handles=fed_day_handles() + [Patch(color=BAND, label=f"{len(others)} other days, range")],
               loc="outside lower center", ncols=2, handlelength=1.6, columnspacing=1.2, handletextpad=0.5, borderaxespad=0.2)
    return fig


def last_minute_figure(by_second):
    """The cost of one million dollars for every second around 14:00, as a multiple of the usual cost of the day."""
    seconds = list(range(-60, 61))
    others = [by_second[d] for d in sorted(by_second) if d not in FED_DAYS]
    fig, ax = plt.subplots(figsize=(3.2, 2.3), layout="constrained")
    ax.fill_between(seconds, [min(o[s][1] for o in others) for s in seconds], [max(o[s][1] for o in others) for s in seconds],
                    color=BAND, lw=0, zorder=1)
    for d in ("2019-01-30", "2019-10-30", "2025-12-10"):
        colour, width, dashes = LOOK[d]
        ax.plot(seconds, [by_second[d][s][1] for s in seconds], color=colour, lw=width, ls=dashes, zorder=3)
    ax.axvline(0, color=INK, lw=0.6, zorder=2)
    ax.set_yscale("log")
    ax.set_ylim(0.7, 40)
    ax.set_yticks([1, 2, 5, 10, 20])
    ax.set_yticklabels(["1", "2", "5", "10", "20"])
    ax.minorticks_off()
    ax.grid(axis="y", color=GRID, lw=0.6, zorder=0)
    ax.set_axisbelow(True)
    ax.set_xlim(-61, 61)
    ax.set_xticks([-60, -30, 0, 30, 60])
    ax.set_xlabel("Seconds from 14:00:00")
    ax.set_ylabel("Times the usual cost")
    before = [by_second[d][-1][1] for d in FED_DAYS]        # the title takes its two numbers from the table, like every text
    fig.suptitle(f"One second before: {min(before):.0f} to {max(before):.0f} times the cost", x=0.01, ha="left", fontsize=9)
    fig.legend(handles=fed_day_handles() + [Patch(color=BAND, label=f"{len(others)} other days, range")],
               loc="outside lower center", ncols=2, handlelength=1.6, columnspacing=1.2, handletextpad=0.5, borderaxespad=0.2)
    return fig


def auctions_figure(table):
    """Size in three Treasury funds around 13:00, when the bids of a Treasury auction close."""
    days = sorted(d for d in {k[0] for k in table} if d.startswith("2025"))
    quiet = [table[(d, 13, "treasury_etfs")]["size"] for d in days if d not in AUCTIONS]
    steps = [t for t in STEPS if -300 <= t < 600]
    minutes = [(t + 5) / 60 for t in steps]
    fig, ax = plt.subplots(figsize=(3.2, 2.3), layout="constrained")
    ax.fill_between(minutes, [min(o[t] for o in quiet) for t in steps], [max(o[t] for o in quiet) for t in steps], color=BAND, lw=0, zorder=1)
    for d, name in AUCTIONS.items():
        tips = "TIPS" in name
        ax.plot(minutes, [table[(d, 13, "treasury_etfs")]["size"][t] for t in steps], color=NAVY if tips else BLUE,
                lw=0.9 if tips else 1.1, ls=(0, (3, 1.6)) if tips else "-", zorder=3)
    ax.axvline(0, color=INK, lw=0.6, zorder=2)
    ax.set_xlim(-5.1, 10.1)
    ax.set_ylim(0, 140)
    ax.set_xticks([-5, 0, 5, 10])
    ax.set_yticks([0, 25, 50, 75, 100, 125])
    ax.set_xlabel("Minutes from the close of the bids at 13:00")
    ax.set_ylabel("Size, % of usual level")
    fig.suptitle("The book also thins after Treasury auctions", x=0.01, ha="left", fontsize=9)
    notes = sum("TIPS" not in name for name in AUCTIONS.values())
    fig.legend(handles=[Line2D([], [], color=BLUE, lw=1.1, label=f"{notes} notes and bonds"),
                        Line2D([], [], color=NAVY, lw=0.9, ls=(0, (3, 1.6)), label="5-year TIPS"),
                        Patch(color=BAND, label=f"{len(quiet)} days, no auction")],
               loc="outside lower center", ncols=2, handlelength=1.6, columnspacing=1.2, handletextpad=0.5, borderaxespad=0.2)
    return fig


def all_figures():
    n = json.load(open(os.path.join(HERE, "numbers.json")))
    table, by_second = load_medians(), load_cost_by_second()
    return {"forecast": forecast_figure(n), "order_book": order_book_figure(table),
            "last_minute": last_minute_figure(by_second), "auctions": auctions_figure(table)}


def main():
    style()
    os.makedirs(os.path.join(HERE, "figures"), exist_ok=True)
    for name, fig in all_figures().items():
        fig.savefig(os.path.join(HERE, "figures", name + ".png"))
        plt.close(fig)
        print("written: report/figures/" + name + ".png")


if __name__ == "__main__":
    main()
