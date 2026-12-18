"""Run all agent-eval checks against a target and aggregate the results.

Each child check implements the same contract as check_sync: exit 0 = pass,
1 = findings, 2 = nothing to check (recorded as SKIP, not FAIL). The runner
exits 1 only when a check actually reported findings.

Usage:
    python run_evals.py --target <dir or file> [--skip render snapshot table]
"""
import argparse
import os
import subprocess
import sys

CHECKS = [
    ("render", "render_risk_scan.py"),
    ("snapshot", "snapshot_guard.py"),
    ("table", "table_structure_check.py"),
    ("anchor", "rule_anchor_check.py"),
    ("credential", "credential_scan.py"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, help="file or directory the checks run against")
    parser.add_argument("--skip", nargs="*", default=[], help="check names to skip")
    args = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    if not os.path.exists(args.target):
        print("FAIL runner: target does not exist: " + args.target)
        return 1

    results = []
    for name, script in CHECKS:
        if name in args.skip:
            results.append(("SKIP", name, "skipped by flag"))
            continue
        proc = subprocess.run(
            [sys.executable, os.path.join(here, script), args.target],
            capture_output=True,
            text=True,
        )
        code = proc.returncode
        if code == 0:
            results.append(("PASS", name, proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""))
        elif code == 2:
            results.append(("SKIP", name, proc.stdout.strip() or "nothing to check"))
        else:
            detail = proc.stdout.strip().splitlines() or [proc.stderr.strip()]
            results.append(("FAIL", name, detail[-1][:80] if detail else "exit {}".format(code)))

    for status, name, detail in results:
        print("{:6} {:9} {}".format(status, name, detail))
    failed = sum(1 for status, _, _ in results if status == "FAIL")
    print()
    print("{} checks, {} failed, {} skipped".format(len(results), failed, sum(1 for s, _, _ in results if s == "SKIP")))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

