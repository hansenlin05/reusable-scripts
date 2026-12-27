"""Verify that key standing rules still exist in the authoritative ritual file.

Golden regression for the highest-frequency L2 rules: each anchor is a phrase
that must survive any rewrite of the rule it protects. A failure after an edit
means the edit either removed a rule (regression) or rewrote it (update the
anchor in the same commit so the change stays conscious). Anchors are matched
as case-insensitive substrings; each group passes when any one needle hits.

Usage:
    python rule_anchor_check.py <file-or-directory>

A directory target anchors the KB_RITUAL* files inside it. Other targets are
reported as nothing to check.

Exit codes follow the shared contract: 0 = pass, 1 = findings, 2 = nothing
to check.
"""
import os
import sys

ANCHOR_GROUPS = [
    ("ima REPLACE discipline", ["duplicate_name_strategy_replace"]),
    ("ima SAVE ban", ["save 硬禁令", "save ban"]),
    ("credential boundary", ["token 只活在", "token stays in"]),
    ("hook logging", ["钩子：", "hook:"]),
]

RULE_FILE_HINT = "KB_RITUAL"


def main():
    if len(sys.argv) != 2:
        print("usage: rule_anchor_check.py <file-or-directory>")
        return 2
    target = sys.argv[1]
    candidates = []
    if os.path.isfile(target):
        base = os.path.basename(target)
        parent = os.path.basename(os.path.dirname(target))
        parent_l = parent.lower()
        ritual_dir = RULE_FILE_HINT.lower() in parent_l or "kb-ritual" in parent_l
        if base.startswith(RULE_FILE_HINT) or (base == "SKILL.md" and ritual_dir):
            candidates.append(target)
    elif os.path.isdir(target):
        candidates = [
            os.path.join(target, entry)
            for entry in sorted(os.listdir(target))
            if entry.endswith(".md")
            and entry.startswith(RULE_FILE_HINT)
            and os.path.isfile(os.path.join(target, entry))
        ]
    if not candidates:
        print("SKIP no {} file to anchor-check in {}".format(RULE_FILE_HINT, target))
        return 2
    failures = 0
    for path in candidates:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
        lower = text.lower()
        for group, needles in ANCHOR_GROUPS:
            if not any(needle in lower for needle in needles):
                failures += 1
                print("FAIL {} missing anchor group: {}".format(os.path.basename(path), group))
    if failures == 0:
        print(
            "PASS {} anchor groups present in {}".format(
                len(ANCHOR_GROUPS), ", ".join(os.path.basename(c) for c in candidates)
            )
        )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
