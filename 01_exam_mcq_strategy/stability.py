"""Stability checks for answer-pattern clues.

A gain can look large by chance. This module adds three checks that are not
covered by the standard evaluation table:

- permutation test for single-answer papers, by shuffling answer letters
- leave-one-out gain, to show whether one question drives the result
- overlap-free gain, to show whether a clue survives after a related clue is removed

The checks use the same per-question guessing rate as the main framework.
"""

import argparse
import random
from typing import Callable, Dict, List, Sequence, Tuple

from mcq_framework import Question, _compute, load_json, load_markdown

NUMERIC_RULES = [
    "closest to mean",
    "closest to median",
    "middle numeric rank",
    "answer is sum of two others",
]


def _usable(rows: Sequence[Question], rule: Callable[[Question], Sequence[str]]):
    kept = []
    masks = []
    chances = []
    letters = []
    for question in rows:
        mask = question.flag(rule(question))
        m = len(mask)
        k = sum(mask.values())
        if k == 0 or k == m:
            continue
        kept.append(question)
        masks.append(mask)
        chances.append(k / m)
        letters.append(sorted(question.options))
    return kept, masks, chances, letters


def permutation_test(
    rows: Sequence[Question],
    rule: Callable[[Question], Sequence[str]],
    trials: int = 10000,
    seed: int = 0,
) -> Dict[str, float]:
    """Two-sided p value from shuffling answer letters within each question."""
    kept, masks, chances, letters = _usable(rows, rule)
    if not kept:
        return {"n": 0, "gain": 0.0, "p": 1.0, "trials": trials}

    def gain_for(answers: Sequence[str]) -> float:
        hits = sum(1 for mask, answer in zip(masks, answers) if mask[answer])
        hit_rate = hits / len(kept)
        chance = sum(chances) / len(chances)
        return hit_rate - chance

    observed = gain_for([q.answer for q in kept])
    rng = random.Random(seed)
    extreme = 0
    for _ in range(trials):
        sampled = [rng.choice(options) for options in letters]
        if abs(gain_for(sampled)) >= abs(observed) - 1e-12:
            extreme += 1
    p = (extreme + 1) / (trials + 1)
    return {"n": len(kept), "gain": observed, "p": p, "trials": trials}


def leave_one_out(
    rows: Sequence[Question],
    rule: Callable[[Question], Sequence[str]],
) -> Dict[str, object]:
    """Report the range of gains when each usable question is removed in turn."""
    kept, _, _, _ = _usable(rows, rule)
    if len(kept) < 3:
        return {"n": len(kept), "min": 0.0, "max": 0.0, "stable": False}
    gains = []
    for i in range(len(kept)):
        subset = kept[:i] + kept[i + 1:]
        gains.append(_compute(subset, rule)[4])
    full_gain = _compute(kept, rule)[4]
    stable = all((g > 0) == (full_gain > 0) for g in gains) and abs(full_gain) > 1e-12
    return {"n": len(kept), "min": min(gains), "max": max(gains), "stable": stable}


def overlap_free_gain(
    rows: Sequence[Question],
    rule: Callable[[Question], Sequence[str]],
    other: Callable[[Question], Sequence[str]],
) -> Tuple[int, float]:
    """Gain for a rule on questions where a related rule did not hold."""
    subset = []
    for question in rows:
        other_mask = question.flag(other(question))
        if other_mask.get(question.answer):
            continue
        subset.append(question)
    n, _, _, _, lift, _ = _compute(subset, rule)
    return n, lift


def check_rules(
    rows: Sequence[Question],
    rules: Dict[str, Callable[[Question], Sequence[str]]],
    trials: int = 10000,
    seed: int = 0,
):
    """Return one stability record per rule name."""
    records = []
    for name, rule in rules.items():
        perm = permutation_test(rows, rule, trials=trials, seed=seed)
        loo = leave_one_out(rows, rule)
        records.append({"name": name, "permutation": perm, "leave_one_out": loo})
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bank", "--pe2", dest="bank",
        help="JSON question bank (one single-answer question per object)",
    )
    parser.add_argument(
        "--markdown", "--pe1", dest="markdown",
        help="markdown question bank with ## Q<number> blocks",
    )
    parser.add_argument("--rule", action="append", help="rule name; repeat for several")
    parser.add_argument("--trials", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    from run_checks import RULES

    rows = []
    if args.markdown:
        rows.extend(load_markdown(args.markdown, "markdown_bank"))
    if args.bank:
        rows.extend(load_json(args.bank, "json_bank"))
    if not rows:
        parser.error("provide at least one question bank")

    names = args.rule or [name for name in NUMERIC_RULES if name in RULES]
    missing = [name for name in names if name not in RULES]
    if missing:
        parser.error("unknown rule: %s" % ", ".join(missing))

    selected = {name: RULES[name] for name in names}
    print("%-28s %4s %9s %9s %10s %8s"
          % ("rule", "n", "gain", "perm p", "leave one out", "stable"))
    for record in check_rules(rows, selected, trials=args.trials, seed=args.seed):
        perm = record["permutation"]
        loo = record["leave_one_out"]
        print("%-28s %4d %+9.3f %9.4f %+5.3f / %+5.3f %8s"
              % (record["name"][:28], int(perm["n"]), perm["gain"], perm["p"],
                 loo["min"], loo["max"], loo["stable"]))


if __name__ == "__main__":
    main()
