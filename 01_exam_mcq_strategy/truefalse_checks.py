"""Run answer-pattern checks on true-or-false banks.

Each statement is read as a two-option question. A rule flags the side it
predicts (TRUE or FALSE), the chance rate is one half, and the gain is the hit
rate minus that half. The same two layers as the option checks apply: a
confirmed rule clears the core thresholds in its direction, survives
correction, and keeps the same sign in both halves and in every bank supplied;
a possible rule is an observation worth a try on unknown answers only.

Word families follow the option checks and published true-or-false guidance:
absolute and negation wording tends to mark a false statement, and hedged
wording tends to mark a true one. Frequency hedges (often, usually) are
reported apart from modal hedges (can, may, tends), because a sentence can use
a frequency hedge around a claim that is still false.

A statement can also be false because a definition or a direction is reversed.
That trap needs subject knowledge and cannot be measured from plain text, so
it is out of scope here.
"""

import argparse
import json
import math
import re
from pathlib import Path

from mcq_framework import (
    Question,
    benjamini_hochberg,
    evaluate,
    format_results,
    format_student_picks,
)

ABSOLUTE = {
    "always", "never", "all", "none", "must", "only", "every",
    "entirely", "completely", "fully", "guaranteed", "impossible",
    "definitely", "certainly",
}
NEGATION = {"not", "no", "never", "none", "cannot", "except", "unless", "without"}
MODAL_HEDGE = {"may", "might", "can", "could", "tends", "likely", "possibly", "perhaps"}
FREQUENCY_HEDGE = {
    "often", "usually", "sometimes", "generally", "typically",
    "relatively", "appears", "seems",
}


def load_tf(path: str, source: str):
    """Read a JSON array of true-or-false statements.

    Each item needs `n`, `text` (the statement), and `key` ("TRUE", "FALSE",
    "T", or "F"). Statements without a readable key are skipped.
    """
    payload = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    if isinstance(payload, dict):
        payload = payload.get("statements", payload.get("questions", []))
    rows = []
    for index, item in enumerate(payload):
        raw = item.get("key") or item.get("ans") or item.get("answer")
        if raw is None:
            continue
        key = str(raw).strip().upper()
        if key in ("TRUE", "T"):
            answer = "T"
        elif key in ("FALSE", "F"):
            answer = "F"
        else:
            continue
        raw_n = item.get("n", item.get("number", index + 1))
        match = re.search(r"\d+", str(raw_n))
        number = int(match.group()) if match else index + 1
        rows.append(
            Question(
                source=source,
                number=number,
                stem=re.sub(r"\s+", " ", str(item.get("text", ""))).strip(),
                options={"T": "TRUE", "F": "FALSE"},
                answer=answer,
            )
        )
    return rows


def _family_rule(words: set, predicted: str):
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(w) for w in sorted(words)) + r")\b", re.I
    )

    def rule(question: Question):
        return [predicted] if pattern.search(question.stem) else []

    return rule


def bank_balance(rows):
    """Share of TRUE statements with an exact two-sided binomial p vs one half."""
    trues = sum(1 for q in rows if q.answer == "T")
    n = len(rows)
    if not n:
        return trues, n, 1.0
    p = min(
        1.0,
        2.0 * sum(
            math.comb(n, k) * 0.5 ** n for k in range(min(trues, n - trues) + 1)
        ),
    )
    return trues, n, min(1.0, p)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bank", nargs="+", required=True,
                        help="JSON files of true-or-false statements")
    parser.add_argument("--source", nargs="+", default=None,
                        help="one label per bank, defaults to the file names")
    parser.add_argument("--alpha", type=float, default=0.05)
    args = parser.parse_args()

    labels = args.source or [Path(p).name for p in args.bank]
    if len(labels) != len(args.bank):
        parser.error("--source needs one label per bank")
    rows = []
    for path, label in zip(args.bank, labels):
        rows.extend(load_tf(path, label))
    if not rows:
        raise SystemExit("no readable statements found")

    trues, n, p = bank_balance(rows)
    print("bank: %d statements, %d TRUE (%.1f%%), exact binomial p vs 50/50 = %.3f"
          % (n, trues, 100.0 * trues / n, p))
    print("a TRUE lean is a bank-level fact, not a rule for every statement\n")

    rules = [
        ("absolute words", _family_rule(ABSOLUTE, "F")),
        ("negation words", _family_rule(NEGATION, "F")),
        ("modal hedge", _family_rule(MODAL_HEDGE, "T")),
        ("frequency hedge", _family_rule(FREQUENCY_HEDGE, "T")),
    ]
    absolute_rule = rules[0][1]

    def no_absolute(question: Question):
        return ["T"] if not absolute_rule(question) else []

    results = [evaluate(rows, name, rule) for name, rule in rules]
    results.append(evaluate(rows, "no absolute words", no_absolute))
    benjamini_hochberg(results, alpha=args.alpha)
    print(format_results(results))
    print()
    print(format_student_picks(results))


if __name__ == "__main__":
    main()
