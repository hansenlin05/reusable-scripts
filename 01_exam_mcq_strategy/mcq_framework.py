"""Shared helpers for multiple-choice answer-pattern checks.

The expected hit rate for a rule is k/m when the rule flags k of m options.
Gain is the hit rate minus that expected rate. Results are reported in two
layers. A confirmed clue clears the core thresholds in whichever direction the
gap points, survives two-sided Benjamini-Hochberg correction, and has the same
sign in both split halves and in every source paper present. A possible clue has
a directional gain of at least five points on three or more questions but does
not clear the strict gates. The second layer exists for students who would
otherwise guess at random, because a small gain in either direction can still be
worth a try. It is never presented as proof of a writer's habit.
"""

import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

LETTERS = "ABCD"


@dataclass
class Question:
    source: str
    number: int
    stem: str
    options: Dict[str, str]
    answer: str
    lo: str = ""

    def flag(self, letters: Iterable[str]) -> Dict[str, bool]:
        """Return an option mask for the letters selected by a rule."""
        chosen = {str(x).upper() for x in letters}
        available = sorted(self.options)
        return {k: (k in chosen) for k in available}


@dataclass
class Result:
    name: str
    n: int
    hits: int
    baseline: float
    hit_rate: float
    net_lift: float
    z: float
    accepted: bool
    by_source: Dict[str, Tuple[float, float, float, int]] = field(default_factory=dict)
    q_value: Optional[float] = None
    split_half: Dict[str, object] = field(default_factory=dict)
    sources_checked: bool = False
    halves_checked: bool = False
    reason: str = ""


def _clean(text: str) -> str:
    text = re.sub(r"!?\[[^\]]*\]\([^)]*\)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_markdown(path: str, source: str) -> List[Question]:
    """Read a markdown question bank with `## Q<number>` blocks."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    blocks = re.split(r"^## Q(\d+)\s*$", text, flags=re.M)
    questions = []
    for i in range(1, len(blocks) - 1, 2):
        number = int(blocks[i])
        body = blocks[i + 1]
        options: Dict[str, str] = {}
        stem_lines = []
        for line in body.split("\n"):
            match = re.match(r"^\*\*([A-D])\.\*\*\s*(.*)$", line.strip())
            if match:
                options[match.group(1)] = _clean(match.group(2))
                continue
            if not options:
                stem_lines.append(line)
        answer_match = re.search(
            r"\*{0,2}correct answer:?\*{0,2}[\s\xa0]*([A-D])", body, re.I
        )
        lo_match = re.search(r"\*{0,2}(?:LO|learning objective):?\*{0,2}\s*([^\n]+)", body, re.I)
        if answer_match and len(options) == 4:
            questions.append(
                Question(
                    source=source,
                    number=number,
                    stem=_clean(" ".join(stem_lines)),
                    options=options,
                    answer=answer_match.group(1).upper(),
                    lo=_clean(lo_match.group(1)) if lo_match else "",
                )
            )
    return questions


def load_json(path: str, source: str) -> List[Question]:
    """Read a JSON array produced by one of the parser scripts."""
    payload = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    if isinstance(payload, dict):
        payload = payload.get("questions", [])
    questions = []
    for item in payload:
        answer = item.get("ans") or item.get("answer")
        raw_options = item.get("opts") or item.get("options") or {}
        options = {str(k).upper(): _clean(v) for k, v in raw_options.items()}
        if answer is None:
            continue
        key = str(answer).strip().upper()
        if len(key) != 1 or key not in options:
            raise ValueError(
                "question %s: ans must be a single option letter, got %r"
                % (item.get("n", item.get("number", "?")), answer)
            )
        if len(options) < 2:
            continue
        stem = item.get("stem_clean") or item.get("stem") or ""
        questions.append(
            Question(
                source=source,
                number=int(item.get("n", item.get("number", 0))),
                stem=_clean(stem),
                options=options,
                answer=key,
                lo=_clean(item.get("lo", "")),
            )
        )
    return questions


def _compute(rows: Sequence[Question], rule: Callable[[Question], Iterable[str]]):
    pairs = []
    for question in rows:
        mask = question.flag(rule(question))
        m = len(mask)
        k = sum(mask.values())
        if k == 0 or k == m:
            continue
        pairs.append((1 if mask[question.answer] else 0, k / m))
    if not pairs:
        return 0, 0, 0.0, 0.0, 0.0, 0.0
    n = len(pairs)
    hits = sum(h for h, _ in pairs)
    baseline = sum(e for _, e in pairs) / n
    rate = hits / n
    lift = rate - baseline
    variance = max(baseline * (1 - baseline), 1e-12)
    z = lift / math.sqrt(variance / n)
    return n, hits, baseline, rate, lift, z


def _split_parts(rows: Sequence[Question], seed: int):
    ordered = sorted(rows, key=lambda q: (q.source, q.number))
    shuffled = list(ordered)
    random.Random(seed).shuffle(shuffled)
    mid = len(shuffled) // 2
    return shuffled[:mid], shuffled[mid:]


def split_half(
    rows: Sequence[Question],
    name: str,
    rule: Callable[[Question], Iterable[str]],
    seed: int = 0,
) -> Dict[str, object]:
    """Check whether the net lift survives a deterministic split."""
    left, right = _split_parts(rows, seed)
    a_lift = _compute(left, rule)[4]
    b_lift = _compute(right, rule)[4]
    return {
        "name": name,
        "lift_a": a_lift,
        "lift_b": b_lift,
        "same_direction": (a_lift > 0) == (b_lift > 0),
    }


def evaluate(
    rows: Sequence[Question],
    name: str,
    rule: Callable[[Question], Iterable[str]],
    min_n: int = 5,
    lift_min: float = 0.10,
    z_min: float = 1.3,
    seed: int = 0,
) -> Result:
    """Evaluate one rule with core thresholds and stability gates."""
    n, hits, baseline, rate, lift, z = _compute(rows, rule)
    core = n >= min_n and abs(lift) >= lift_min and abs(z) > z_min

    by_source = {}
    source_lifts = []
    for source in sorted({q.source for q in rows}):
        sub = [q for q in rows if q.source == source]
        s_n, _, _, _, s_lift, s_z = _compute(sub, rule)
        if s_n:
            by_source[source] = (s_lift, s_z, s_n, s_n / len(sub))
            source_lifts.append(s_lift)
    sources_checked = len(source_lifts) >= 2
    sources_ok = (not sources_checked) or all(
        (x > 0) == (lift > 0) for x in source_lifts
    )

    halves = split_half(rows, name, rule, seed=seed)
    halves_checked = len(rows) >= 4
    halves_ok = (not halves_checked) or (
        halves["same_direction"] and (halves["lift_a"] > 0) == (lift > 0)
    )

    accepted = core and sources_ok and halves_ok
    reasons = []
    if n < min_n:
        reasons.append("n")
    if abs(lift) < lift_min:
        reasons.append("lift")
    if abs(z) <= z_min:
        reasons.append("z")
    if sources_checked and not sources_ok:
        reasons.append("source")
    if halves_checked and not halves_ok:
        reasons.append("split")
    reason = ",".join(reasons) if reasons else "ok"

    return Result(
        name=name,
        n=n,
        hits=hits,
        baseline=baseline,
        hit_rate=rate,
        net_lift=lift,
        z=z,
        accepted=accepted,
        by_source=by_source,
        split_half=halves,
        sources_checked=sources_checked,
        halves_checked=halves_checked,
        reason=reason,
    )


def benjamini_hochberg(results: Sequence[Result], alpha: float = 0.05) -> List[Result]:
    """Attach two-sided BH q-values and reject rules above alpha."""
    if not results:
        return list(results)
    p_values = [math.erfc(abs(r.z) / math.sqrt(2.0)) for r in results]
    order = sorted(range(len(results)), key=lambda i: p_values[i])
    m = len(results)
    adjusted = [1.0] * m
    running = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        running = min(running, p_values[idx] * m / (rank + 1))
        adjusted[idx] = min(1.0, running)
    for result, q in zip(results, adjusted):
        result.q_value = q
        if q > alpha:
            result.accepted = False
            result.reason = (result.reason + ",bh").strip(",") if result.reason else "bh"
    return list(results)


def train_holdout(
    rows: Sequence[Question],
    name: str,
    rule: Callable[[Question], Iterable[str]],
    train_frac: float = 0.6,
    seed: int = 0,
    rule_factory: Optional[Callable[[Sequence[Question]], Callable[[Question], Iterable[str]]]] = None,
    **kwargs,
) -> Dict[str, object]:
    """Fit on a train slice and confirm on a disjoint holdout slice.

    A rule that derives its word list from other questions must be rebuilt
    from the training slice only; pass a factory for those rules.
    """
    left, right = _split_parts(rows, seed)
    train_rows = left[: max(1, int(len(left) * train_frac))]
    holdout_rows = left[int(len(left) * train_frac) :] + right
    fit_rule = rule_factory(train_rows) if rule_factory else rule
    train = evaluate(train_rows, name, fit_rule, seed=seed, **kwargs)
    holdout = evaluate(holdout_rows, name, fit_rule, seed=seed, **kwargs)
    confirmed = (
        train.accepted
        and holdout.accepted
        and (train.net_lift > 0) == (holdout.net_lift > 0)
    )
    return {"train": train, "holdout": holdout, "confirmed": confirmed}


def answer_position_share(rows: Sequence[Question]) -> Tuple[Dict[str, float], float]:
    """Return per-letter shares and the largest share for a whole bank."""
    counts: Dict[str, int] = {}
    for q in rows:
        counts[q.answer] = counts.get(q.answer, 0) + 1
    total = sum(counts.values())
    if not total:
        return {}, 0.0
    shares = {k: v / total for k, v in sorted(counts.items())}
    return shares, max(shares.values())


def tier_of(result: Result, weak_min_n: int = 3, weak_gain: float = 0.05) -> str:
    """Return the reporting tier for one result."""
    if abs(result.net_lift) < 1e-12:
        return "none"
    if result.accepted:
        return "confirmed"
    if result.n >= weak_min_n and abs(result.net_lift) >= weak_gain:
        return "possible"
    return "thin"


def format_results(results: Sequence[Result], weak_min_n: int = 3,
                   weak_gain: float = 0.05) -> str:
    lines = [
        "%-24s %5s %7s %8s %8s %8s %7s %s"
        % ("rule", "n", "chance", "hit rate", "gain", "z", "q", "tier")
    ]
    for r in results:
        q = "-" if r.q_value is None else "%.3f" % r.q_value
        lines.append(
            "%-24s %5d %7.3f %8.3f %8.3f %8.2f %7s %s"
            % (r.name[:24], r.n, r.baseline, r.hit_rate, r.net_lift, r.z, q,
               tier_of(r, weak_min_n, weak_gain))
        )
    return "\n".join(lines)


def format_student_picks(results: Sequence[Result], weak_min_n: int = 3,
                         weak_gain: float = 0.05) -> str:
    """List actionable clues with a plain-language warning."""
    thin = [r for r in results if tier_of(r, weak_min_n, weak_gain) == "thin"]
    ranked = sorted(
        [r for r in results if tier_of(r, weak_min_n, weak_gain)
         in ("confirmed", "possible")],
        key=lambda r: abs(r.net_lift),
        reverse=True,
    )
    if not ranked and not thin:
        return "no clue beat blind guessing in this bank"
    lines = [
        "clues worth a try when you do not know the answer "
        "(small samples may be luck, never override real knowledge):"
    ]
    if not ranked:
        lines = ["no clue cleared the possible bar in this bank"]
    for r in ranked:
        lines.append(
            "  %-24s %s  gain %+.3f  chance %.3f  hit %.3f  n %d  [%s]"
            % (r.name[:24], "pick" if r.net_lift > 0 else "avoid",
               r.net_lift, r.baseline, r.hit_rate, r.n,
               tier_of(r, weak_min_n, weak_gain))
        )
    if thin:
        lines.append(
            "too little data to rely on: "
            + ", ".join("%s (n %d, gain %+.3f)" % (r.name, r.n, r.net_lift) for r in thin)
        )
    return "\n".join(lines)
