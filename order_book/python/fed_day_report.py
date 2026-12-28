"""The measures around a clock time, computed from the output files of the engine.

Usage:  python3 python/fed_day_report.py ENGINE_PREFIX "label" out.txt

ENGINE_PREFIX is the --out value of an engine run with the standard options (see streams.engine_arguments).
The script writes out.txt, the full report, and out_summary.csv, one row for each symbol and clock time.
The measures are the ones in slow_reference.report(). So a report from the engine's files and a report
from the slow reference can only differ if the two books differ.
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slow_reference as ref  # noqa: E402
import streams  # noqa: E402


def main(prefix, label, out):
    text, summary = ref.report(streams.books_from_engine(prefix), label)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    with open(os.path.splitext(out)[0] + "_summary.csv", "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3])
