"""Check option-level clues in select-all-that-apply questions.

Each option is judged on its own, which is how a student should read a
multi-select item. The chance rate for a flagged option is the number of
correct options divided by the number of options on that question. Exact
permutation over all answer sets with the same number of correct options
gives a reference distribution without assuming a large sample.

Results are reported in two layers. A confirmed clue survives correction for
testing many clues. A possible clue shows a gain on at least three questions
but does not clear that bar. The second layer is for a student who would
otherwise guess at random.
"""

import argparse
import itertools
import json
import math
import random
import re
from pathlib import Path
from typing import Dict, List, Sequence, Set

from run_checks import ABSOLUTE, HEDGE, NEGATION, STOPWORDS, _opposed


def _words(text: str) -> Set[str]:
    return set(re.findall(r"[a-z]{4,}", text.lower())) - STOPWORDS


def _raw(text: str) -> Set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def features(bank: Sequence[dict]) -> List[str]:
    counts: Dict[str, int] = {}
    for question in bank:
        for value in question["opts"].values():
            for word in _words(value):
                counts[word] = counts.get(word, 0) + 1
    base = [
        "longest option", "shortest option", "middle length", "interior length",
        "hedge wording", "no hedge wording", "absolute wording",
        "no absolute wording", "negative wording", "stem keyword echo",
        "cross-question word echo", "opposite pair",
    ]
    return base + ["word:" + w for w, c in sorted(counts.items()) if c >= 2]


def flagged(question: dict, feature: str, bank: Sequence[dict]) -> List[str]:
    opts = question["opts"]
    words = {k: _words(v) for k, v in opts.items()}
    if feature == "longest option":
        top = max(len(v) for v in opts.values())
        return [k for k, v in opts.items() if len(v) == top]
    if feature == "shortest option":
        low = min(len(v) for v in opts.values())
        return [k for k, v in opts.items() if len(v) == low]
    if feature in ("middle length", "interior length"):
        ranked = sorted(opts, key=lambda k: len(opts[k]))
        m = len(ranked)
        if feature == "middle length":
            return [ranked[m // 2]] if m % 2 else [ranked[m // 2 - 1], ranked[m // 2]]
        lengths = [len(v) for v in opts.values()]
        low, high = min(lengths), max(lengths)
        return [k for k, v in opts.items() if low < len(v) < high]
    if feature == "hedge wording":
        return [k for k, v in opts.items() if any(w in _raw(v) for w in HEDGE)]
    if feature == "no hedge wording":
        return [k for k, v in opts.items() if not any(w in _raw(v) for w in HEDGE)]
    if feature == "absolute wording":
        return [k for k, v in opts.items() if any(w in _raw(v) for w in ABSOLUTE)]
    if feature == "no absolute wording":
        return [k for k, v in opts.items() if not any(w in _raw(v) for w in ABSOLUTE)]
    if feature == "negative wording":
        return [k for k, v in opts.items() if any(w in _raw(v) for w in NEGATION)]
    if feature == "stem keyword echo":
        stem = _words(question.get("stem", ""))
        return [k for k in opts if words[k] & stem]
    if feature == "cross-question word echo":
        others: Set[str] = set()
        for other in bank:
            if other["n"] != question["n"]:
                others |= _words(other.get("stem", ""))
        return [k for k in opts if words[k] & others]
    if feature == "opposite pair":
        return [k for k in opts
                if any(k != other and _opposed(words[k], words[other]) for other in opts)]
    if feature.startswith("word:"):
        word = feature.split(":", 1)[1]
        return [k for k in opts if word in words[k]]
    return []


def _stat(assign: Sequence[Set[str]], flags: Dict[int, List[str]], bank: Sequence[dict]) -> float:
    hits = 0
    flagged_count = 0
    chance_total = 0.0
    for i, (question, correct) in enumerate(zip(bank, assign)):
        mark = flags[i]
        flagged_count += len(mark)
        chance_total += len(mark) * len(correct) / len(question["opts"])
        hits += sum(1 for k in mark if k in correct)
    if not flagged_count:
        return 0.0
    return hits / flagged_count - chance_total / flagged_count


def tier(p: float, gain: float, n: int, q: float, alpha: float,
         weak_min_n: int, weak_gain: float = 0.05) -> str:
    if abs(gain) < 1e-12:
        return "none"
    if q <= alpha:
        return "confirmed"
    if p < 0.20 and n >= weak_min_n and abs(gain) >= weak_gain:
        return "possible"
    return "thin"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", required=True, help="JSON array with n, stem, opts, correct")
    parser.add_argument("--alpha", type=float, default=0.05, help="correction level")
    parser.add_argument("--weak-min-n", type=int, default=3, help="minimum flagged questions for a possible clue")
    parser.add_argument("--weak-gain", type=float, default=0.05, help="minimum gain for a possible clue")
    parser.add_argument("--max-perms", type=int, default=200000, help="permutation cap")
    args = parser.parse_args()

    bank = json.loads(Path(args.bank).read_text(encoding="utf-8"))
    if isinstance(bank, dict):
        bank = bank.get("questions", [])

    spaces = []
    for question in bank:
        keys = list(question["opts"])
        size = len(question["correct"])
        spaces.append([set(x) for x in itertools.combinations(keys, size)])
    total = 1
    for space in spaces:
        total *= len(space)
    if total <= args.max_perms:
        combos = list(itertools.product(*spaces))
    else:
        rng = random.Random(0)
        combos = [tuple(rng.choice(space) for space in spaces)
                  for _ in range(args.max_perms)]

    rows = []
    for feature in features(bank):
        flags = {i: flagged(q, feature, bank) for i, q in enumerate(bank)}
        if not any(flags.values()):
            continue
        observed = _stat([set(q["correct"]) for q in bank], flags, bank)
        null = [_stat(assign, flags, bank) for assign in combos]
        p_hi = sum(1 for x in null if x >= observed - 1e-12) / len(null)
        p_lo = sum(1 for x in null if x <= observed + 1e-12) / len(null)
        p = min(1.0, 2 * min(p_hi, p_lo))
        n = sum(1 for marks in flags.values() if marks)
        rows.append({"name": feature, "n": n, "gain": observed,
                     "p": p, "p_hi": p_hi, "q": 1.0})

    rows.sort(key=lambda r: r["p"])
    m = len(rows)
    running = 1.0
    for i in range(m - 1, -1, -1):
        running = min(running, rows[i]["p"] * m / (i + 1))
        rows[i]["q"] = min(1.0, running)

    print("questions %d, answer sets tested %d" % (len(bank), len(combos)))
    print("%-26s %4s %9s %8s %8s %s"
          % ("clue", "n", "gain", "p", "q", "tier"))
    for r in rows:
        label = tier(r["p"], r["gain"], r["n"], r["q"], args.alpha, args.weak_min_n, args.weak_gain)
        print("%-26s %4d %+9.3f %8.3f %8.3f %s"
              % (r["name"][:26], r["n"], r["gain"], r["p"], r["q"], label))

    useful = [r for r in rows
              if tier(r["p"], r["gain"], r["n"], r["q"], args.alpha, args.weak_min_n, args.weak_gain)
              in ("confirmed", "possible")]
    useful.sort(key=lambda r: abs(r["gain"]), reverse=True)
    print()
    if not useful:
        print("no clue beat blind guessing in this bank")
    else:
        print("clues worth a try when you do not know the answer")
        print("(small samples may be luck, never override real knowledge):")
        for r in useful:
            direction = "pick" if r["gain"] > 0 else "avoid"
            print("  %-26s %s  gain %+.3f  n %d" % (r["name"][:26], direction, r["gain"], r["n"]))


if __name__ == "__main__":
    main()
