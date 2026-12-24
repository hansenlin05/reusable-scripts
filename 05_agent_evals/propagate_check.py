#!/usr/bin/env python3
"""Turn a hand-maintained propagation matrix into a repeatable pre-sync check.

Reads the propagation-matrix section of a project MASTER file (lines shaped like
`- **topic**: first edit point: `file`; must check: ...`), then either:
  - --topic <text>   prints that topic's declared first edit point and check list
  - --changed <file> lists every topic whose declared first edit point or check
                     text mentions that file (reverse lookup for a fact edit)
  - --anchor <term>  scans the workspace for that fact and places the hits next
                     to the declared check list, so a missed propagation path
                     is visible before sync instead of during final QA

Usage:
  python propagate_check.py --matrix MASTER.md --root . --topic 活动
  python propagate_check.py --matrix MASTER.md --root . --changed 黄刀_行程规划.md
  python propagate_check.py --matrix MASTER.md --root . --topic 活动 --anchor 11:05
  python propagate_check.py --matrix MASTER.md --root . --list
"""
import argparse
import json
import re
import sys
from pathlib import Path

TOPIC_RE = re.compile(r"^\s*-\s+\*\*(.+?)\*\*[：:]\s*(.+)$")
BACKTICK_RE = re.compile(r"`([^`]+)`")
DEFAULT_EXTS = (".md", ".py", ".html", ".txt")
DEFAULT_EXCLUDE = {".git", ".workbuddy", "附件", "照片", "__pycache__", "node_modules"}


def parse_matrix(matrix_path):
    """Return list of dicts: topic, first_edit, must_check, line_no."""
    lines = Path(matrix_path).read_text(encoding="utf-8").splitlines()
    entries = []
    for idx, line in enumerate(lines, 1):
        m = TOPIC_RE.match(line)
        if not m:
            continue
        topic, body = m.group(1).strip(), m.group(2).strip()
        if "第一修改点" not in body and "必须检查" not in body:
            continue
        first = ""
        fm = re.search(r"第一修改点[：:]\s*`([^`]+)`", body)
        if fm:
            first = fm.group(1)
        must = ""
        mm = re.search(r"必须检查[：:]\s*(.+)$", body)
        if mm:
            must = mm.group(1)
        entries.append({
            "topic": topic,
            "first_edit": first,
            "must_check": must,
            "line_no": idx,
            "raw": body,
        })
    return entries


def scan_workspace(root, anchor, exts, exclude):
    """Return list of {file, hits} for every text file containing anchor."""
    hits = []
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file():
            continue
        if any(part in exclude for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() not in exts:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        count = text.count(anchor)
        if count:
            hits.append({"file": str(path.relative_to(root)).replace("\\", "/"), "hits": count})
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", required=True, help="MASTER file holding the propagation matrix")
    parser.add_argument("--root", required=True, help="project root to scan")
    parser.add_argument("--topic", help="topic substring to select")
    parser.add_argument("--changed", help="filename to reverse-lookup affected topics")
    parser.add_argument("--anchor", help="fact string to trace across the workspace")
    parser.add_argument("--list", action="store_true", help="list all matrix topics")
    parser.add_argument("--ext", default=",".join(DEFAULT_EXTS))
    parser.add_argument("--exclude", default=",".join(sorted(DEFAULT_EXCLUDE)))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    matrix = Path(args.matrix)
    root = Path(args.root)
    if not matrix.is_file() or not root.is_dir():
        print("FAIL matrix or root does not exist")
        return 1

    entries = parse_matrix(matrix)
    if not entries:
        print("FAIL no propagation entries parsed from " + str(matrix))
        return 1

    if args.list:
        for e in entries:
            print("{}: {}".format(e["line_no"], e["topic"]))
        return 0

    selected = entries
    if args.topic:
        selected = [e for e in entries if args.topic in e["topic"]]
    if args.changed:
        needle = Path(args.changed).name
        selected = [
            e for e in selected
            if needle in e["raw"] or needle in BACKTICK_RE.findall(e["raw"])
        ]

    if not selected:
        print("SKIP no matching matrix topic")
        return 2

    errors = []
    report = []
    for e in selected:
        item = {
            "topic": e["topic"],
            "first_edit": e["first_edit"],
            "must_check": e["must_check"],
            "line_no": e["line_no"],
        }
        if e["first_edit"]:
            exists = (root / e["first_edit"]).is_file()
            item["first_edit_exists"] = exists
            if not exists:
                errors.append("first edit point missing: " + e["first_edit"])
        if args.anchor:
            hits = scan_workspace(
                root, args.anchor,
                tuple(x.strip() for x in args.ext.split(",") if x.strip()),
                set(x.strip() for x in args.exclude.split(",") if x.strip()),
            )
            item["anchor"] = args.anchor
            item["anchor_hits"] = hits
            if not hits:
                errors.append("anchor not found in workspace: " + args.anchor)
        report.append(item)

    if args.json:
        print(json.dumps({"entries": report, "errors": errors}, ensure_ascii=False, indent=2))
    else:
        for item in report:
            print("[" + item["topic"] + "] line " + str(item["line_no"]))
            print("  first edit: " + (item["first_edit"] or "(unparsed)"))
            print("  must check: " + (item["must_check"] or "(unparsed)"))
            if "anchor_hits" in item:
                for h in item["anchor_hits"]:
                    print("  anchor {} x{}: {}".format(item["anchor"], h["hits"], h["file"]))
        for err in errors:
            print("FAIL " + err)
        if not errors:
            print("PASS {} matrix entries checked".format(len(report)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
