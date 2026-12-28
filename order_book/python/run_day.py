"""Runs the engine on one day with the standard options, then writes the report of that day.

Usage:  python3 python/run_day.py DAY_FILE OUT_PREFIX "label" REPORT.txt

DAY_FILE is one day of the feed as downloaded (.gz) or unpacked. OUT_PREFIX is where the engine
writes its files, for example out/20191030. Keep that folder outside the repository: the files
hold rows of market data. REPORT.txt and REPORT_summary.csv hold only computed numbers.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fed_day_report  # noqa: E402
import streams  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    day_file, prefix, label, report = sys.argv[1:]
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print(streams.run_engine(day_file, prefix, engine=os.path.join(here, "build", "itch_engine")))
    fed_day_report.main(prefix, label, report)
    print("wrote", report)
