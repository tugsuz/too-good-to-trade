"""Builds the report: fills the numbers into the text and runs LaTeX.

  python3 report/build_report.py        writes docs/report.pdf

report.tex holds the text. A number of a result is written there as <<key|format>> (see filling.py). The script also
builds a second file, build/marked.pdf, in which every filled number is replaced by the letter X. check_numbers.py
reads it: a digit that is still there was typed in and not filled in. It needs pdflatex.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from filling import PLACE, fill, load_numbers  # noqa: E402

BUILD = os.path.join(HERE, "build")


def latex(name, text):
    open(os.path.join(BUILD, name + ".tex"), "w", encoding="utf-8").write(text)
    for _ in range(2):
        run = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", name + ".tex"], cwd=BUILD,
                             capture_output=True, text=True)
        if run.returncode != 0:
            sys.exit(run.stdout[-3000:])


def main():
    os.makedirs(BUILD, exist_ok=True)
    source = open(os.path.join(HERE, "report.tex"), encoding="utf-8").read()
    n = load_numbers()
    n["report_numbers_filled"] = len(PLACE.findall(source))
    text, used = fill(source, n)
    with open(os.path.join(BUILD, "numbers_used.json"), "w") as f:
        json.dump(used, f, indent=1)
    if os.path.isdir(os.path.join(BUILD, "figures")):
        shutil.rmtree(os.path.join(BUILD, "figures"))
    shutil.copytree(os.path.join(HERE, "figures"), os.path.join(BUILD, "figures"))
    latex("report", text)
    latex("marked", PLACE.sub("X", source).replace("\\pagestyle{plain}", "\\pagestyle{empty}"))
    shutil.copyfile(os.path.join(BUILD, "report.pdf"), os.path.join(ROOT, "docs", "report.pdf"))
    pages = subprocess.run(["pdfinfo", os.path.join(ROOT, "docs", "report.pdf")], capture_output=True, text=True).stdout
    pages = [line.split()[-1] for line in pages.splitlines() if line.startswith("Pages:")]
    print(f"{len(used)} numbers filled in from numbers.json, {len({key for key, _, _ in used})} different ones. "
          f"Written: docs/report.pdf{', ' + pages[0] + ' pages' if pages else ''}")


if __name__ == "__main__":
    main()
