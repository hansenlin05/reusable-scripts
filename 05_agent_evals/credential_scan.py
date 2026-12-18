"""Scan a target file or directory tree for plaintext GitHub tokens.

Golden regression for the credential-boundary rule, using the same surfaces
and the same pattern set as 03_agent_kb_sync/check_sync.py: working-tree
files are searched for PAT shapes only, and a .git/config found under a
directory target is additionally checked for an embedded-credential remote
URL literal. Template lines that reference a token through a shell variable
(for example $TOK) do not match and are not findings, matching check_sync.

Usage:
    python credential_scan.py <file-or-directory>

Exit codes follow the shared contract: 0 = clean, 1 = findings, 2 = target
does not exist.
"""
import os
import re
import sys

TOKEN_PATTERN = re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")
CONFIG_EMBED = "://hansenlin05:"


def scan_file(path, patterns):
    hits = 0
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line_no, line in enumerate(handle, 1):
            if any(p.search(line) for p in patterns):
                hits += 1
                print("FAIL {}:{} {}".format(path, line_no, line.strip()[:60]))
    return hits


def main():
    if len(sys.argv) != 2:
        print("usage: credential_scan.py <file-or-directory>")
        return 2
    target = sys.argv[1]
    if not os.path.exists(target):
        print("SKIP target does not exist: " + target)
        return 2
    hits = 0
    if os.path.isfile(target):
        hits += scan_file(target, [TOKEN_PATTERN])
    else:
        for base, dirs, names in os.walk(target):
            dirs[:] = [d for d in dirs if d != ".git"]
            for name in sorted(names):
                try:
                    hits += scan_file(os.path.join(base, name), [TOKEN_PATTERN])
                except OSError:
                    continue
            config = os.path.join(base, ".git", "config")
            if os.path.isfile(config):
                with open(config, "r", encoding="utf-8", errors="replace") as handle:
                    for line_no, line in enumerate(handle, 1):
                        if TOKEN_PATTERN.search(line) or CONFIG_EMBED in line:
                            hits += 1
                            print("FAIL {}:{} {}".format(config, line_no, line.strip()[:60]))
    if hits == 0:
        print("PASS no plaintext token in " + target)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
