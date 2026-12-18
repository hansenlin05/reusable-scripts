"""Snapshot guard for files about to be edited.

Automates the "backup/snapshot" pitfall family (second-highest frequency):
editing a shared or cloud-synced file without a snapshot, then having no
rollback when the edit goes wrong. The rule in PREFERENCES is "snapshot before
editing, verify by hash". This tool makes the rule executable:

- `snapshot <file>`  — copy the current content to .snapshots/ and record its
  sha256. Run this before the edit.
- `check <file>`     — compare the current content hash against the recorded
  one. PASS unchanged / first-seen. FAIL when the content changed but no
  snapshot copy exists: snapshot first, then edit.

Exit codes: 0 = safe, 1 = missing snapshot, 2 = nothing to do.
"""
import argparse
import hashlib
import os
import shutil
import sys

SNAP_DIR = ".snapshots"


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snap_paths(path):
    base = os.path.basename(path)
    record = os.path.join(SNAP_DIR, base + ".sha256")
    copy = os.path.join(SNAP_DIR, base + ".bak")
    return record, copy


def read_record(record):
    if not os.path.isfile(record):
        return None
    with open(record, "r", encoding="utf-8") as handle:
        return handle.read().strip()


def do_snapshot(path):
    if not os.path.isfile(path):
        print("FAIL snapshot {}: file not found".format(path))
        return 1
    os.makedirs(SNAP_DIR, exist_ok=True)
    record, copy = snap_paths(path)
    shutil.copy2(path, copy)
    with open(record, "w", encoding="utf-8") as handle:
        handle.write(sha256_of(path))
    print("PASS snapshot {}: copy + hash recorded in {}".format(path, SNAP_DIR))
    return 0


def do_check(path):
    if not os.path.isfile(path):
        print("FAIL check {}: file not found".format(path))
        return 1
    record, copy = snap_paths(path)
    recorded = read_record(record)
    current = sha256_of(path)
    if recorded is None:
        os.makedirs(SNAP_DIR, exist_ok=True)
        with open(record, "w", encoding="utf-8") as handle:
            handle.write(current)
        print("PASS check {}: first-seen, hash recorded ({}..)".format(path, current[:8]))
        return 0
    if recorded == current:
        print("PASS check {}: unchanged since last snapshot".format(path))
        return 0
    if os.path.isfile(copy):
        print(
            "PASS check {}: changed since record ({}.. -> {}..), snapshot copy exists".format(
                path, recorded[:8], current[:8]
            )
        )
        return 0
    print(
        "FAIL check {}: changed since record ({}.. -> {}..) with NO snapshot copy; "
        "run snapshot before editing".format(path, recorded[:8], current[:8])
    )
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "check"))
    parser.add_argument("files", nargs="+")
    args = parser.parse_args()
    worst = 0
    for path in args.files:
        worst = max(worst, do_snapshot(path) if args.action == "snapshot" else do_check(path))
    return worst


if __name__ == "__main__":
    sys.exit(main())
