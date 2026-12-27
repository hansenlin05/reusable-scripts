#!/usr/bin/env python3
"""Evidence-layer audit for local research logs. Standard library only.

Subcommands:
  urls       extract URLs and optionally verify HTTP liveness
  fields     report source lines missing date / grade / label markers
  conflicts  list lines carrying conflict markers, with optional context
  anchors    check where fact anchors appear across target files

All commands are report-only by default (exit 0). Pass --strict on a command
to turn detected anomalies into a non-zero exit code.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL_RE = re.compile(r"https?://[^\s\)\]}>\"'，。；、]+")
PLACEHOLDER_RE = re.compile(r"(\.\.\.|…|\.\s*\.\s*\.|<|>)")
MARKER_RE = re.compile(
    r"(?:\b20\d\d[-/]\d\d[-/]\d\d\b|\b[ABC]\s*级|一手|官方|权威|聚合|二手|"
    r"〔事实|〔推断|〔不确定|需官方确认|需自行确认|用户转述|客户口径)"
)
CONFLICT_RE = re.compile(
    r"(?:冲突|矛盾|不一致|两版相反|口径分歧|相反|vs\.?|反转|推翻|笔误)"
)
DEFAULT_UA = "Mozilla/5.0 (compatible; research_audit/1.0)"
EXCLUDE_DIRS = {".git", "backup", "tmp"}


def clean_url(raw: str) -> str:
    # Markdown backticks, CJK prose and trailing punctuation are not part of the URL.
    head = re.split(r"[`\s\u4e00-\u9fff（）【】]", raw)[0]
    return head.rstrip(".,;:!?)]}'\"*")


def iter_text_files(path: Path, glob: str = "*.md"):
    if path.is_file():
        yield path
        return
    for p in sorted(path.rglob(glob)):
        if any(part in EXCLUDE_DIRS for part in p.parts):
            continue
        yield p


def extract_urls(path: Path):
    out = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        for raw in URL_RE.findall(line):
            url = clean_url(raw)
            if PLACEHOLDER_RE.search(url):
                out.append({"line": lineno, "url": url, "status": "skipped_placeholder"})
            else:
                out.append({"line": lineno, "url": url, "status": "unchecked"})
    return out


def check_one(url: str, timeout: float) -> dict:
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(
            url,
            method=method,
            headers={"User-Agent": DEFAULT_UA, "Range": "bytes=0-0"} if method == "GET" else {"User-Agent": DEFAULT_UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return {"status": "ok", "http": resp.status, "method": method}
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in (403, 405, 501):
                continue
            return {"status": "http_error", "http": exc.code, "method": method}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            return {"status": "network_error", "error": str(reason)[:160], "method": method}
    return {"status": "network_error", "error": "HEAD fallback exhausted", "method": "HEAD"}


def cmd_urls(args) -> dict:
    records = extract_urls(args.target)
    unique = sorted({r["url"] for r in records})
    checked = {}
    if not args.offline:
        todo = [u for u in unique if not u.startswith("mailto:")]
        if args.limit:
            todo = todo[: args.limit]
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(check_one, u, args.timeout): u for u in todo}
            for fut in concurrent.futures.as_completed(futures):
                checked[futures[fut]] = fut.result()
    rows = []
    for rec in records:
        info = checked.get(rec["url"], {"status": rec["status"]})
        rows.append({"line": rec["line"], "url": rec["url"], **info})
    bad = [r for r in rows if r["status"] in ("http_error", "network_error")]
    return {
        "command": "urls",
        "target": str(args.target),
        "offline": args.offline,
        "occurrences": len(rows),
        "unique_urls": len(unique),
        "checked": len(checked),
        "bad": len(bad),
        "rows": rows[: args.max_rows] if args.max_rows else rows,
        "bad_rows": bad,
        "failed": bool(bad) if args.strict else False,
    }


def cmd_fields(args) -> dict:
    lines = args.target.read_text(encoding="utf-8", errors="replace").splitlines()
    missing = []
    total = 0
    for idx, line in enumerate(lines):
        if not URL_RE.search(line):
            continue
        total += 1
        window = "\n".join(lines[max(0, idx - args.window) : min(len(lines), idx + args.window + 1)])
        if not MARKER_RE.search(window):
            missing.append({"line": idx + 1, "text": line.strip()[: args.snippet]})
    return {
        "command": "fields",
        "target": str(args.target),
        "url_lines": total,
        "missing_markers": len(missing),
        "rows": missing[: args.max_rows] if args.max_rows else missing,
        "failed": bool(missing) if args.strict else False,
    }


def cmd_conflicts(args) -> dict:
    rows = []
    for path in iter_text_files(args.target, args.glob):
        for idx, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if CONFLICT_RE.search(line):
                rows.append({"file": str(path), "line": idx, "text": line.strip()[: args.snippet]})
    return {
        "command": "conflicts",
        "target": str(args.target),
        "hits": len(rows),
        "rows": rows[: args.max_rows] if args.max_rows else rows,
        "failed": False,
    }


def cmd_anchors(args) -> dict:
    anchors = list(args.anchor or [])
    if args.anchors_file:
        anchors += [x.strip() for x in Path(args.anchors_file).read_text(encoding="utf-8").splitlines() if x.strip()]
    anchors = list(dict.fromkeys(anchors))
    files = list(iter_text_files(args.root, args.glob))
    result = {}
    for a in anchors:
        hits = []
        for p in files:
            n = p.read_text(encoding="utf-8", errors="replace").count(a)
            if n:
                hits.append({"file": str(p), "count": n})
        result[a] = {"hits": len(hits), "files": hits}
    zero = [a for a, v in result.items() if v["hits"] == 0]
    return {
        "command": "anchors",
        "root": str(args.root),
        "files_scanned": len(files),
        "anchors": result,
        "zero_hit_anchors": zero,
        "failed": bool(zero) if args.strict else False,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--format", choices=("text", "json"), default="text")
    sub = p.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("urls")
    u.add_argument("target", type=Path)
    u.add_argument("--offline", action="store_true", help="extract only, no network calls")
    u.add_argument("--limit", type=int, default=0, help="max unique URLs to check online")
    u.add_argument("--timeout", type=float, default=10.0)
    u.add_argument("--workers", type=int, default=6)
    u.add_argument("--max-rows", type=int, default=0)
    u.add_argument("--strict", action="store_true")

    f = sub.add_parser("fields")
    f.add_argument("target", type=Path)
    f.add_argument("--window", type=int, default=2, help="lines before/after each URL line to inspect")
    f.add_argument("--snippet", type=int, default=140)
    f.add_argument("--max-rows", type=int, default=0)
    f.add_argument("--strict", action="store_true")

    c = sub.add_parser("conflicts")
    c.add_argument("target", type=Path)
    c.add_argument("--glob", default="*.md")
    c.add_argument("--snippet", type=int, default=140)
    c.add_argument("--max-rows", type=int, default=0)

    a = sub.add_parser("anchors")
    a.add_argument("--root", type=Path, required=True)
    a.add_argument("--anchor", action="append", default=[], help="repeatable fact anchor string")
    a.add_argument("--anchors-file", type=Path)
    a.add_argument("--glob", default="*.md")
    a.add_argument("--strict", action="store_true")
    for subparser in sub.choices.values():
        subparser.add_argument("--format", choices=("text", "json"), default=argparse.SUPPRESS)
    return p


def render_text(res: dict) -> str:
    cmd = res["command"]
    if cmd == "urls":
        lines = [
            f"URLs: {res['occurrences']} occurrences, {res['unique_urls']} unique, "
            f"{res['checked']} checked, {res['bad']} bad",
        ]
        for r in res["rows"]:
            lines.append(f"  L{r['line']:>4} [{r['status']}] {r['url']}")
        for r in res["bad_rows"]:
            lines.append(f"  BAD L{r['line']:>4} [{r['status']}] {r.get('http', r.get('error', ''))} {r['url']}")
        return "\n".join(lines)
    if cmd == "fields":
        lines = [f"URL lines: {res['url_lines']}, missing markers: {res['missing_markers']}"]
        for r in res["rows"]:
            lines.append(f"  L{r['line']:>4} {r['text']}")
        return "\n".join(lines)
    if cmd == "conflicts":
        lines = [f"Conflict marker hits: {res['hits']}"]
        for r in res["rows"]:
            lines.append(f"  {r['file']}:{r['line']} {r['text']}")
        return "\n".join(lines)
    lines = [f"Files scanned: {res['files_scanned']}, zero-hit anchors: {len(res['zero_hit_anchors'])}"]
    for a, v in res["anchors"].items():
        lines.append(f"  [{v['hits']:>2}] {a}")
        for h in v["files"]:
            lines.append(f"       {h['file']} x{h['count']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    handler = {"urls": cmd_urls, "fields": cmd_fields, "conflicts": cmd_conflicts, "anchors": cmd_anchors}[args.cmd]
    res = handler(args)
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.format == "json" else render_text(res))
    return 1 if res.get("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
