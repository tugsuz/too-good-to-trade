"""Fills numbers into a text. The report, the README files and the page all use it.

A text holds a number as <<key|format>>. The key names a number in numbers.json (see collect_numbers.py), and the
format says how it is written: .0f for no decimal place, .1f for one, d for a whole number, and a comma in front
(as in ,d) for groups of three digits. So no number of a result is typed into a text.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PLACE = re.compile(r"<<([a-z0-9_]+)\|([^<>|]+)>>")


def load_numbers():
    with open(os.path.join(HERE, "numbers.json")) as f:
        return json.load(f)


def write(value, form):
    return format(int(round(value)) if form.endswith("d") else value, form)


def fill(text, n):
    """Replaces every <<key|format>>. Returns the new text and the list of (key, format, written number)."""
    used = []

    def one(match):
        key, form = match.group(1), match.group(2)
        written = write(n[key], form)
        used.append((key, form, written))
        return written
    return PLACE.sub(one, text), used
