"""Writes the three README files from their texts in report/readme/, with the numbers filled in.

  python3 report/build_readmes.py

A number of a result is written in those texts as <<key|format>> (see filling.py). Change a README there, not in
the written file.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from filling import fill, load_numbers  # noqa: E402

FILES = {"README.md": "README.md", "forecast.md": os.path.join("forecast", "README.md"),
         "order_book.md": os.path.join("order_book", "README.md")}


def main():
    n = load_numbers()
    for source, target in FILES.items():
        text, used = fill(open(os.path.join(HERE, "readme", source), encoding="utf-8").read(), n)
        open(os.path.join(ROOT, target), "w", encoding="utf-8").write(text)
        print(f"{target} written, {len(used)} numbers filled in")


if __name__ == "__main__":
    main()
