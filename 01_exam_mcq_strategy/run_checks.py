"""Run reusable answer-pattern checks on one or more question banks."""

import argparse
import re
from typing import Callable, Dict, List

from mcq_framework import (
    Question,
    answer_position_share,
    benjamini_hochberg,
    evaluate,
    format_results,
    format_student_picks,
    load_json,
    load_markdown,
    train_holdout,
)

HEDGE = {
    "often", "usually", "sometimes", "may", "might", "can", "could",
    "generally", "typically", "possibly", "perhaps", "tends", "likely",
    "relatively", "some", "many", "appears", "seems",
}
ABSOLUTE = {
    "always", "never", "all", "none", "must", "only", "every",
    "definitely", "certainly", "guaranteed", "impossible", "cannot",
}
NEGATION = {"not", "no", "never", "none", "cannot", "except", "unless", "without"}
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was",
    "were", "will", "would", "could", "should", "which", "would", "about",
    "into", "than", "then", "have", "has", "had", "not", "but", "all",
}


def _numbers(text: str) -> List[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", text)]


def _first(question: Question, letter: str):
    values = _numbers(question.options.get(letter, ""))
    return values[0] if len(values) == 1 else None


def _by_number(question: Question, predicate: Callable[[float], bool]) -> List[str]:
    return [
        k for k in question.options
        if _first(question, k) is not None and predicate(_first(question, k))
    ]


_VALUE = re.compile(r"^[+-]?\d[\d,]*\.?\d*$")


def _numeric_values(question: Question) -> Dict[str, float]:
    """Return values only when every option is a single plain number."""
    values: Dict[str, float] = {}
    for letter, text in question.options.items():
        clean = text.strip()
        if not _VALUE.fullmatch(clean):
            return {}
        values[letter] = float(clean.replace(",", ""))
    return values


def _closest_to_mean(question: Question) -> List[str]:
    values = _numeric_values(question)
    if len(values) < 2:
        return []
    mean = sum(values.values()) / len(values)
    low = min(abs(v - mean) for v in values.values())
    return [k for k, v in values.items() if abs(abs(v - mean) - low) < 1e-9]


def _closest_to_median(question: Question) -> List[str]:
    values = _numeric_values(question)
    if len(values) < 2:
        return []
    ordered = sorted(values.values())
    mid = len(ordered) // 2
    median = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    low = min(abs(v - median) for v in values.values())
    return [k for k, v in values.items() if abs(abs(v - median) - low) < 1e-9]


def _middle_numeric_rank(question: Question) -> List[str]:
    values = _numeric_values(question)
    if len(values) < 4:
        return []
    low, high = min(values.values()), max(values.values())
    return [k for k, v in values.items() if low < v < high]


def _answer_is_sum(question: Question) -> List[str]:
    values = _numeric_values(question)
    if len(values) < 3:
        return []
    letters = list(values)
    marked = []
    for target in letters:
        for i in letters:
            if i == target:
                continue
            for j in letters:
                if j == target or j == i:
                    continue
                if abs(values[i] + values[j] - values[target]) < 1e-9:
                    marked.append(target)
                    break
            if target in marked:
                break
    return marked


def _by_text(question: Question, predicate: Callable[[str], bool]) -> List[str]:
    return [k for k, v in question.options.items() if predicate(v.lower())]


def _words(text: str) -> set:
    return set(re.findall(r"[a-z]{5,}", text.lower()))


def _tokens(text: str) -> set:
    return set(re.findall(r"[a-z]+", text.lower()))


def _keyword_echo(question: Question) -> List[str]:
    """Flag options holding a stem word that no other option holds."""
    stem = _words(question.stem) - STOPWORDS
    options = {k: _words(v) - STOPWORDS for k, v in question.options.items()}
    flagged = []
    for key, words in options.items():
        exclusive = words & stem
        for other, other_words in options.items():
            if other != key:
                exclusive -= other_words
        if exclusive:
            flagged.append(key)
    return flagged


def _longest_ties(question: Question) -> List[str]:
    longest = max(len(v) for v in question.options.values())
    return [k for k, v in question.options.items() if len(v) == longest]


def _middle_length(question: Question) -> List[str]:
    ordered = sorted(question.options, key=lambda k: len(question.options[k]))
    m = len(ordered)
    if m % 2:
        return [ordered[m // 2]]
    return [ordered[m // 2 - 1], ordered[m // 2]]


def _interior_length(question: Question) -> List[str]:
    lengths = [len(v) for v in question.options.values()]
    low, high = min(lengths), max(lengths)
    return [k for k, v in question.options.items() if low < len(v) < high]


OPPOSITES = {
    frozenset(("increase", "decrease")),
    frozenset(("increases", "decreases")),
    frozenset(("increasing", "decreasing")),
    frozenset(("higher", "lower")),
    frozenset(("greater", "smaller")),
    frozenset(("larger", "smaller")),
    frozenset(("more", "less")),
    frozenset(("positive", "negative")),
    frozenset(("above", "below")),
    frozenset(("accept", "reject")),
    frozenset(("include", "exclude")),
    frozenset(("linear", "nonlinear")),
    frozenset(("parametric", "nonparametric")),
    frozenset(("biased", "unbiased")),
    frozenset(("true", "false")),
    frozenset(("always", "never")),
    frozenset(("maximum", "minimum")),
    frozenset(("best", "worst")),
    frozenset(("risk", "safe")),
    frozenset(("bias", "variance")),
}


def _plain_words(text: str) -> set:
    return set(re.findall(r"[a-z]{4,}", text.lower()))


def _opposed(a: set, b: set) -> bool:
    for pair in OPPOSITES:
        pair_list = list(pair)
        if pair_list[0] in a and pair_list[1] in b:
            return True
        if pair_list[1] in a and pair_list[0] in b:
            return True
    for word in a:
        if word.startswith("non") and word[3:] in b:
            return True
        if word.startswith("un") and word[2:] in b:
            return True
    for word in b:
        if word.startswith("non") and word[3:] in a:
            return True
        if word.startswith("un") and word[2:] in a:
            return True
    if "not" in a and len(a - {"not", "this", "that", "with", "from", "than"}) > 0:
        if (a - {"not"}) & b:
            return True
    if "not" in b and (b - {"not"}) & a:
        return True
    return False


def _opposite_pair(question: Question) -> List[str]:
    """Flag options that have a contrasting twin among the other options."""
    words = {k: _plain_words(v) for k, v in question.options.items()}
    flagged = []
    for key in question.options:
        for other in question.options:
            if key != other and _opposed(words[key], words[other]):
                flagged.append(key)
                break
    return flagged


def _no_absolute(question: Question) -> List[str]:
    return [k for k, v in question.options.items()
            if not any(w in _tokens(v) for w in ABSOLUTE)]


def _cross_echo_rule(rows):
    """Build a rule that flags options reusing a word from another stem."""
    stems = {id(q): _plain_words(q.stem) - STOPWORDS for q in rows}

    def rule(question: Question) -> List[str]:
        others = set()
        for other in rows:
            if id(other) != id(question):
                others |= stems[id(other)]
        return [k for k, v in question.options.items()
                if (_plain_words(v) - STOPWORDS) & others]

    return rule


RULES: Dict[str, Callable[[Question], List[str]]] = {
    "answer A": lambda q: ["A"],
    "answer B": lambda q: ["B"],
    "answer C": lambda q: ["C"],
    "answer D": lambda q: ["D"],
    "longest option": lambda q: [max(q.options, key=lambda k: len(q.options[k]))],
    "longest option ties": _longest_ties,
    "shortest option": lambda q: [min(q.options, key=lambda k: len(q.options[k]))],
    "middle length": _middle_length,
    "interior length": _interior_length,
    "odd first number": lambda q: _by_number(q, lambda x: x == int(x) and int(x) % 2 != 0),
    "negative first number": lambda q: _by_number(q, lambda x: x < 0),
    "multiple of five": lambda q: _by_number(q, lambda x: x == int(x) and int(x) % 5 == 0),
    "contains zero": lambda q: _by_text(q, lambda v: bool(re.search(r"\b0\b", v))),
    "closest to mean": _closest_to_mean,
    "closest to median": _closest_to_median,
    "middle numeric rank": _middle_numeric_rank,
    "answer is sum of two others": _answer_is_sum,
    "hedge wording": lambda q: _by_text(q, lambda v: any(w in _tokens(v) for w in HEDGE)),
    "absolute wording": lambda q: _by_text(q, lambda v: any(w in _tokens(v) for w in ABSOLUTE)),
    "negative wording": lambda q: _by_text(q, lambda v: any(w in _tokens(v) for w in NEGATION)),
    "all/none above": lambda q: _by_text(
        q, lambda v: "all of the above" in v or "none of the above" in v
    ),
    "stem keyword echo": _keyword_echo,
    "no absolute wording": _no_absolute,
    "opposite pair": _opposite_pair,
    "cross-question word echo": _cross_echo_rule([]),
}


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
    parser.add_argument("--seed", type=int, default=0, help="split-half random seed")
    parser.add_argument("--alpha", type=float, default=0.05, help="BH FDR level")
    parser.add_argument("--holdout", action="store_true", help="add train/holdout check")
    args = parser.parse_args()

    questions = []
    if args.markdown:
        questions.extend(load_markdown(args.markdown, "markdown_bank"))
    if args.bank:
        questions.extend(load_json(args.bank, "json_bank"))
    if not questions:
        parser.error("provide at least one question bank")

    print("loaded questions: %d" % len(questions))
    rules = dict(RULES)
    rules["cross-question word echo"] = _cross_echo_rule(questions)
    results = [evaluate(questions, name, rule, seed=args.seed) for name, rule in rules.items()]
    benjamini_hochberg(results, alpha=args.alpha)
    print(format_results(results))
    print()
    print(format_student_picks(results))

    shares, largest = answer_position_share(questions)
    print("\nanswer position share: %s" % ", ".join(
        "%s %.3f" % (k, v) for k, v in shares.items()
    ))
    print("largest share %.3f (lint warning at 0.35)" % largest)

    accepted = [r for r in results if r.accepted]
    for result in accepted:
        print("\n%s" % result.name)
        for source, (lift, z, n, share) in sorted(result.by_source.items()):
            print("  %s lift %.3f z %.2f n %d share %.2f" % (source, lift, z, n, share))
        print("  split half lift %.3f / %.3f same direction %s" % (
            result.split_half["lift_a"], result.split_half["lift_b"],
            result.split_half["same_direction"]
        ))
        if args.holdout:
            factory = _cross_echo_rule if result.name == "cross-question word echo" else None
            check = train_holdout(
                questions, result.name, rules[result.name],
                seed=args.seed, rule_factory=factory,
            )
            print("  train/holdout confirmed %s" % check["confirmed"])


if __name__ == "__main__":
    main()
