"""Collect execution-evidence counts from the daily work logs.

Three log formats are machine-checkable: hook lines ("钩子：<symptom>→命中/
未命中→读了 <topic>" or the internal-stock check "查重：<topic>→命中/
未命中→读了 <repo>"), independent review lines ("独立回顾：<item>→<evidence>→
<fix or not executed>"), and eval result lines (a line mentioning evals with
a PASS/FAIL/SKIP verdict). A month with zero hook lines means the pre-action
hook rule shows no execution evidence, whatever the rules say. This script
turns that audit into one command for the weekly report.

Usage:
    python telemetry_collect.py --logs <memory-dir> [--month YYYY-MM]

This is a collector, not a checker: it reports counts and warnings and always
exits 0 when the directory exists.
"""
import argparse
import datetime
import os
import re
import sys

HOOK = re.compile(r"钩子：|查重：")
HOOK_HIT = re.compile(r"(?:钩子：|查重：).*→命中")
HOOK_MISS = re.compile(r"(?:钩子：|查重：).*→未命中")
REVIEW = re.compile(r"独立回顾：")
EVAL = re.compile(r"evals", re.IGNORECASE)
EVAL_VERDICT = re.compile(r"\bPASS\b|\bFAIL\b|\bSKIP\b", re.IGNORECASE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--logs", required=True, help="directory holding daily log files named YYYY-MM-DD.md"
    )
    parser.add_argument(
        "--month",
        default=datetime.date.today().strftime("%Y-%m"),
        help="month to scan, defaults to the current month",
    )
    args = parser.parse_args()

    if not os.path.isdir(args.logs):
        print("FAIL logs directory not found: " + args.logs)
        return 1

    hooks = hits = misses = reviews = evals = files = 0
    for name in sorted(os.listdir(args.logs)):
        if not (name.startswith(args.month) and name.endswith(".md")):
            continue
        files += 1
        with open(os.path.join(args.logs, name), "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if HOOK.search(line):
                    hooks += 1
                    if HOOK_HIT.search(line):
                        hits += 1
                    elif HOOK_MISS.search(line):
                        misses += 1
                if REVIEW.search(line):
                    reviews += 1
                if EVAL.search(line) and EVAL_VERDICT.search(line):
                    evals += 1

    print(
        "month {} files {} hook_lines {} hook_hit {} hook_miss {} review_lines {} eval_lines {}".format(
            args.month, files, hooks, hits, misses, reviews, evals
        )
    )
    if files == 0:
        print("WARN no log files found for " + args.month)
    if hooks == 0:
        print("WARN zero hook lines: pre-action hook rule shows no execution evidence")
    if reviews == 0:
        print("WARN zero review lines: independent review rule shows no execution evidence")
    return 0


if __name__ == "__main__":
    sys.exit(main())
