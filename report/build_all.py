"""Makes everything again from the result files, in order, and then checks the numbers.

  python3 report/build_all.py

1. collect_numbers.py   the numbers, from the result files of forecast/ and order_book/
2. figures.py           the figures of the report
3. pictures.py          the preview picture and the moving picture of the page folder
4. build_report.py      the report
5. build_readmes.py     the three README files
6. docs/build_page.py   the page
7. check_numbers.py     the check that every number has a source

It makes no result. The results come from forecast/score.py and forecast/checks.py, and from the scripts in
order_book/python/. It needs matplotlib, Pillow, pdflatex and pdftotext.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STEPS = ["report/collect_numbers.py", "report/figures.py", "report/pictures.py", "report/build_report.py", "report/build_readmes.py",
         "docs/build_page.py", "report/check_numbers.py"]


def main():
    for step in STEPS:
        print(f"== {step}", flush=True)
        if subprocess.run([sys.executable, os.path.join(ROOT, step)], cwd=ROOT).returncode != 0:
            sys.exit(f"{step} failed")


if __name__ == "__main__":
    main()
