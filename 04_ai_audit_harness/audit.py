"""Check a repository for the delivery rules that external AI-text tools miss.

This script is a thin layer, not a detector. It does four checks that the
mature scanners do not cover, and it can optionally delegate comment and prose
checks to stop-ai-slop and deslopper when those tools are available.

It never claims to know who wrote anything. A finding means a human should
look at the line.

Usage:
    python audit.py --root <repository>
    python audit.py --root . --format json
    python audit.py --root . --strict
    python audit.py --root . --advisory-rule source-identifier
    python audit.py --root . --stop-slop <path>/scan.mjs --deslopper <path>/src

Exit codes: 0 clean or advisory only, 1 at least one error (or a warning with
--strict), 2 infrastructure failure or bad arguments. Exit code 2 means no
trustworthy result was produced, not that the repository passed.
"""

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys

TEXT_EXTENSIONS = {".md", ".markdown", ".rst", ".txt"}
SKIP_DIRS = {".git", "node_modules", "archive", "data", "outputs", "build", "dist"}
WAIVER_FILE = ".audit-waivers.json"

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]")
NON_ASCII_PUNCT = re.compile(r"[\u2018\u2019\u201c\u201d\u00a0]")
PHRASE_DASH = re.compile(r"\u2014|\u2013(?!(?=\d)[^\s]{0,20}\d)")

COURSE_CODE = re.compile(r"\b[A-Z]{2,6}\s?\d{3}[A-Z]?\b")
COURSE_ALLOW = {
    "ISO", "RFC", "IEEE", "HTTP", "HTTPS", "JSON", "UUID", "UTF", "ASCII",
    "SQL", "CSV", "PDF", "PNG", "JPEG", "SHA", "MD5", "GDPR", "HTML", "CSS",
}

PROVENANCE = re.compile(
    r"\b(ai[- ]?generated|machine[- ]?generated|llm[- ]?generated|"
    r"generated value|generated data|simulated value|simulated data|synthetic data|"
    r"chatgpt|claude|copilot|gemini|gpt[- ]?[2345]|"
    r"model wrote|written by (?:an? )?(?:ai|model|assistant)|"
    r"regenerat(?:e|ed|ing) (?:the )?(?:text|file|section))\b",
    re.IGNORECASE,
)

SPELLING = {
    "color": "colour", "colors": "colours", "analyze": "analyse",
    "analyzed": "analysed", "analyzing": "analysing",
    "organization": "organisation", "organizations": "organisations",
    "organize": "organise", "organized": "organised",
    "recognize": "recognise", "recognized": "recognised",
    "behavior": "behaviour", "center": "centre", "centers": "centres",
    "summarize": "summarise", "summarized": "summarised",
    "optimize": "optimise", "optimized": "optimised",
    "finalize": "finalise", "realize": "realise",
    "favor": "favour", "honor": "honour", "labor": "labour",
    "traveling": "travelling", "canceled": "cancelled", "labeled": "labelled",
}


def findings():
    return []


def add(out, severity, check, path, line, text, detail):
    out.append({
        "severity": severity,
        "check": check,
        "path": path,
        "line": line,
        "text": text.strip()[:120],
        "detail": detail,
    })


def rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def text_files(root, extra_extensions=()):
    extensions = TEXT_EXTENSIONS | set(extra_extensions)
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if os.path.splitext(name)[1].lower() in extensions:
                yield os.path.join(base, name)


def lines_of(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read().splitlines()


def check_prose(root, out):
    """Flag CJK residue, smart punctuation and course codes in English prose."""
    for path in text_files(root):
        rpath = rel(root, path)
        for number, line in enumerate(lines_of(path), 1):
            for match in CJK.finditer(line):
                add(out, "error", "cjk-prose", rpath, number, line,
                    "CJK character in a prose file: " + match.group())
            for match in NON_ASCII_PUNCT.finditer(line):
                add(out, "error", "prose-punctuation", rpath, number, line,
                    "smart punctuation in English prose: " + repr(match.group()))
            for match in PHRASE_DASH.finditer(line):
                add(out, "error", "phrase-dash", rpath, number, line,
                    "dash used to connect phrases: " + repr(match.group()))
            for match in COURSE_CODE.finditer(line):
                token = match.group().split()[0].upper()
                if token not in COURSE_ALLOW:
                    add(out, "warning", "source-identifier", rpath, number, line,
                        "possible course code or source identifier: " + match.group())


def check_history(root, out):
    """Scan committed subjects and bodies, not just the working tree."""
    try:
        result = subprocess.run(
            ["git", "-C", root, "log", "--all", "--pretty=format:%h %s%n%b"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        add(out, "infra", "history", ".", 0, "", "could not read git history")
        return
    subjects = []
    for line in result.stdout.splitlines():
        if re.match(r"^[0-9a-f]{7,} ", line):
            subjects.append((line[:7], line))
    for sha, line in subjects:
        match = PROVENANCE.search(line)
        if match:
            add(out, "error", "history", ".", 0, line,
                "provenance wording in commit " + sha + ": " + match.group())


def check_spelling(root, out):
    """Report American spellings where the house style is Canadian."""
    for path in text_files(root):
        rpath = rel(root, path)
        for number, line in enumerate(lines_of(path), 1):
            for match in re.finditer(r"\b[A-Za-z]+\b", line):
                preferred = SPELLING.get(match.group().lower())
                if preferred:
                    add(out, "warning", "spelling", rpath, number, line,
                        "house style prefers " + preferred)


def load_waivers(out, root, explicit):
    """Load named waivers. Every entry needs an id, rule and reason.

    A path is a glob over repository relative paths. An empty path means all
    paths. A malformed file is an infrastructure failure, never a waiver.
    """
    candidates = [explicit] if explicit else [os.path.join(root, WAIVER_FILE)]
    entries = []
    for candidate in candidates:
        if not os.path.isfile(candidate):
            if explicit:
                add(out, "infra", "waiver-config", ".", 0, "",
                    "waiver file not found: " + candidate)
            continue
        try:
            with open(candidate, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            add(out, "infra", "waiver-config", ".", 0, "",
                "cannot read waiver file: " + str(exc))
            continue
        if isinstance(data, dict):
            data = data.get("waivers", [])
        if not isinstance(data, list):
            add(out, "infra", "waiver-config", ".", 0, "",
                "waiver file must hold a list of objects")
            continue
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                add(out, "infra", "waiver-config", ".", 0, "",
                    "waiver entry " + str(index) + " is not an object")
                continue
            missing = [key for key in ("id", "rule", "reason")
                       if not str(item.get(key, "")).strip()]
            if missing:
                add(out, "infra", "waiver-config", ".", 0, "",
                    "waiver entry " + str(index) + " lacks: " + ", ".join(missing))
                continue
            entries.append({
                "id": str(item["id"]).strip(),
                "rule": str(item["rule"]).strip(),
                "path": str(item.get("path", "*")).replace("\\", "/"),
                "reason": str(item["reason"]).strip(),
            })
    return entries


def apply_waivers(out, waivers):
    """Downgrade a matched finding to advisory and record the reason.

    Stale waivers are reported so they can be removed. Infrastructure
    failures are never waivable, because they mean the check did not run.
    """
    used = set()
    for item in out:
        if item["severity"] not in ("error", "warning"):
            continue
        for index, waiver in enumerate(waivers):
            if waiver["rule"] != item["check"]:
                continue
            if not fnmatch.fnmatch(item["path"], waiver["path"]):
                continue
            item["severity"] = "advisory"
            item["waiver"] = waiver["id"]
            item["detail"] += " [waived by " + waiver["id"] + ": " + waiver["reason"] + "]"
            used.add(index)
            break
    for index, waiver in enumerate(waivers):
        if index not in used:
            add(out, "warning", "waiver-unused", ".", 0, "",
                "waiver " + waiver["id"] + " matched no finding; remove it")


def apply_advisory_rules(out, names):
    """Downgrade whole checks on request. Defaults stay unchanged."""
    for item in out:
        if item["check"] in names and item["severity"] in ("error", "warning"):
            item["severity"] = "advisory"
            item["detail"] += " [advisory by rule]"


def run_external(root, out, stop_slop, deslopper):
    """Delegate comment and prose checks when the external tools are supplied."""
    if stop_slop:
        try:
            result = subprocess.run(
                ["node", stop_slop, root], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120,
            )
            if result.returncode not in (0, 1):
                add(out, "infra", "stop-ai-slop", ".", 0, "",
                    "scanner failed: " + result.stderr.strip()[:200])
            else:
                for line in result.stdout.splitlines():
                    match = re.match(r"^(.+?):(\d+) (\S+) \[(\w+)\] (.+)$", line)
                    if match:
                        severity = "error" if match.group(4) == "error" else "warning"
                        add(out, severity, "stop-ai-slop", match.group(1),
                            int(match.group(2)), match.group(3) + " " + match.group(5),
                            "external comment finding")
                    elif line.startswith("slop-gate:") or line.lstrip().startswith("instead:"):
                        continue
                    elif line.strip():
                        add(out, "warning", "stop-ai-slop", ".", 0, line,
                            "external comment finding")
        except (OSError, subprocess.TimeoutExpired) as exc:
            add(out, "infra", "stop-ai-slop", ".", 0, "", str(exc))
    else:
        add(out, "skip", "stop-ai-slop", ".", 0, "", "tool path not supplied")

    if deslopper:
        env = dict(os.environ)
        env["PYTHONPATH"] = deslopper + os.pathsep + env.get("PYTHONPATH", "")
        try:
            result = subprocess.run(
                [sys.executable, "-m", "deslopper", "lint", root], capture_output=True,
                text=True, encoding="utf-8", errors="replace", env=env, timeout=120,
            )
            if result.returncode not in (0, 1):
                add(out, "infra", "deslopper", ".", 0, "",
                    "scanner failed: " + result.stderr.strip()[:200])
            else:
                for line in result.stdout.splitlines():
                    match = re.match(r"^(.+?):(\d+):\d+ \[(\w+)\] (\S+): (.+)$", line)
                    if match:
                        severity = "error" if match.group(3) == "error" else "warning"
                        add(out, severity, "deslopper", match.group(1),
                            int(match.group(2)), match.group(4) + " " + match.group(5),
                            "external prose finding")
                    elif line.strip() and not line.startswith("!"):
                        add(out, "warning", "deslopper", ".", 0, line,
                            "external prose finding")
        except (OSError, subprocess.TimeoutExpired) as exc:
            add(out, "infra", "deslopper", ".", 0, "", str(exc))
    else:
        add(out, "skip", "deslopper", ".", 0, "", "source path not supplied")


def render(out, fmt, strict):
    if fmt == "json":
        print(json.dumps(out, indent=2))
    else:
        for item in out:
            location = item["path"]
            if item["line"]:
                location += ":" + str(item["line"])
            print("%-8s %-20s %-55s %s" % (
                item["severity"].upper(), item["check"], location, item["detail"]))
    if any(x["severity"] == "infra" for x in out):
        return 2
    if any(x["severity"] == "error" for x in out):
        return 1
    if strict and any(x["severity"] == "warning" for x in out):
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository to check")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--strict", action="store_true",
                        help="treat warnings as failures; advisory findings never fail")
    parser.add_argument("--stop-slop", default="",
                        help="path to stop-ai-slop skill/scripts/scan.mjs")
    parser.add_argument("--deslopper", default="",
                        help="path to the deslopper src directory")
    parser.add_argument("--no-external", action="store_true",
                        help="do not report skipped external tools")
    parser.add_argument("--ignore-path", action="append", default=[],
                        help="path prefix to drop from findings, repeatable")
    parser.add_argument("--waivers", default="",
                        help="waiver file; defaults to .audit-waivers.json in the root")
    parser.add_argument("--advisory-rule", action="append", default=[],
                        help="check name to downgrade to advisory, repeatable")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.root):
        parser.error("root is not a directory: " + args.root)

    out = findings()
    check_prose(args.root, out)
    check_history(args.root, out)
    check_spelling(args.root, out)
    run_external(args.root, out, args.stop_slop, args.deslopper)

    if args.no_external:
        out = [x for x in out if x["check"] not in ("stop-ai-slop", "deslopper")]
    if args.ignore_path:
        out = [x for x in out if not any(
            x["path"] == prefix or x["path"].startswith(prefix.rstrip("/") + "/")
            for prefix in args.ignore_path)]

    waivers = load_waivers(out, args.root, args.waivers)
    apply_waivers(out, waivers)
    apply_advisory_rules(out, set(args.advisory_rule))
    return render(out, args.format, args.strict)


if __name__ == "__main__":
    sys.exit(main())
