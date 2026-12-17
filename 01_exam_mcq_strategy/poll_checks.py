"""Check whether the audience majority points at the right answer.

Input is a JSON array. Each item needs ``n``, ``correct`` (a list of
letters), ``votes`` (letter -> count), and optionally ``n_opts``. Question
text is not needed. Every check is reported against the rate blind guessing
would give on the same options, so a five-option item is not treated like a
four-option one.

Two layers are printed. A confirmed clue clears the permutation check. A
possible clue has a gain of at least 5 points and a chance of luck below 20%.
A thin clue has too few questions to rely on.
"""

import argparse
import json
import random
from pathlib import Path
from typing import Dict, List, Sequence

LETTERS = "ABCDE"
PERMS = 10000


def letters(n: int) -> List[str]:
    return list(LETTERS[:n])


def infer_m(row: dict) -> int:
    seen = set(row.get("votes", {})) | set(row.get("correct", []))
    seen |= set(row.get("opts", {}))
    if row.get("n_opts"):
        seen.add(letters(int(row["n_opts"]))[-1])
    return max((ord(x) - 64 for x in seen), default=0)


def ranked(row: dict) -> List[str]:
    return sorted(row["votes"], key=lambda k: (-row["votes"][k], k))


def shares(row: dict) -> Dict[str, float]:
    total = sum(row["votes"].values()) or 1
    return {k: v / total for k, v in row["votes"].items()}


def auc(rows: Sequence[dict]) -> float:
    wins = ties = pairs = 0
    for row in rows:
        s = shares(row)
        cor = row["correct"]
        inc = [k for k in row["votes"] if k not in cor]
        for c in cor:
            for i in inc:
                pairs += 1
                if s.get(c, 0) > s[i]:
                    wins += 1
                elif s.get(c, 0) == s[i]:
                    ties += 1
    return (wins + 0.5 * ties) / pairs if pairs else 0.0


def topk_precision(rows: Sequence[dict]) -> float:
    vals = []
    for row in rows:
        k = len(row["correct"])
        order = ranked(row)[:k]
        vals.append(sum(1 for x in order if x in row["correct"]) / k)
    return sum(vals) / len(vals)


def _single_hits(rows: Sequence[dict], kind: str) -> int:
    hits = 0
    for row in rows:
        m = infer_m(row)
        order = ranked(row)
        if kind == "plurality":
            hits += order[0] in row["correct"]
        elif kind == "top2":
            hits += bool(set(order[:2]) & set(row["correct"]))
        else:
            hits += order[-1] not in row["correct"]
    return hits


def _single_chance(rows: Sequence[dict], kind: str) -> float:
    total = 0.0
    for row in rows:
        m = infer_m(row)
        if kind == "plurality":
            total += 1 / m
        elif kind == "top2":
            total += min(2, m) / m
        else:
            total += (m - 1) / m
    return total


def _perm_single(rows: Sequence[dict], kind: str, observed: int, rng) -> float:
    null = []
    for _ in range(PERMS):
        h = 0
        for row in rows:
            fake = rng.choice(letters(infer_m(row)))
            order = ranked(row)
            if kind == "plurality" or kind == "top2":
                h += fake in row["correct"]
            else:
                h += fake not in row["correct"]
        null.append(h)
    return sum(1 for x in null if x >= observed - 1e-12) / len(null)


def tier(p: float, gain: float, n: int) -> str:
    if abs(gain) < 1e-12:
        return "none"
    if p <= 0.01:
        return "confirmed"
    if p < 0.20 and n >= 3 and abs(gain) >= 0.05:
        return "possible"
    return "thin"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", required=True, help="JSON array with n, correct, votes")
    parser.add_argument("--seed", type=int, default=2024)
    args = parser.parse_args()

    rows = json.loads(Path(args.bank).read_text(encoding="utf-8"))
    if isinstance(rows, dict):
        rows = rows.get("questions", [])
    single = [r for r in rows if len(r.get("correct", [])) == 1]
    multi = [r for r in rows if len(r.get("correct", [])) > 1]
    rng = random.Random(args.seed)

    print("questions %d  single %d  multi %d" % (len(rows), len(single), len(multi)))
    print("%-24s %4s %8s %8s %8s %8s %s"
          % ("clue", "n", "hit", "chance", "gain", "p", "tier"))
    if single:
        for kind, label in (("plurality", "most-voted option"),
                            ("top2", "top two options"),
                            ("least_wrong", "least-voted is wrong")):
            hits = _single_hits(single, kind)
            n = len(single)
            hit = hits / n
            chance = _single_chance(single, kind) / n
            p = _perm_single(single, kind, hits, rng)
            print("%-24s %4d %8.3f %8.3f %+8.3f %8.4f %s"
                  % (label, n, hit, chance, hit - chance, p, tier(p, hit - chance, n)))

    if multi:
        a = auc(multi)
        top = sum(1 for r in multi if ranked(r)[0] in r["correct"]) / len(multi)
        least = sum(1 for r in multi if ranked(r)[-1] not in r["correct"]) / len(multi)
        precision = topk_precision(multi)
        chance = sum(len(r["correct"]) / infer_m(r) for r in multi) / len(multi)
        least_chance = sum((infer_m(r) - len(r["correct"])) / infer_m(r) for r in multi) / len(multi)

        null_top_hit = []
        null_least = []
        null_top = []
        null_auc = []
        for _ in range(PERMS):
            fake = []
            for r in rows:
                m = infer_m(r)
                fake.append(dict(r, correct=list(rng.sample(letters(m), len(r["correct"])))))
            fake_multi = [r for r in fake if len(r["correct"]) > 1]
            null_top_hit.append(sum(1 for r in fake_multi if ranked(r)[0] in r["correct"]) / len(fake_multi))
            null_least.append(sum(1 for r in fake_multi if ranked(r)[-1] not in r["correct"]) / len(fake_multi))
            null_top.append(topk_precision(fake_multi))
            null_auc.append(auc(fake_multi))

        p_hit = sum(1 for x in null_top_hit if x >= top - 1e-12) / PERMS
        p_least = sum(1 for x in null_least if x >= least - 1e-12) / PERMS
        p_top = sum(1 for x in null_top if x >= precision - 1e-12) / PERMS
        p_auc = sum(1 for x in null_auc if x >= a - 1e-12) / PERMS

        print("%-24s %4d %8.3f %8.3f %+8.3f %8.4f %s"
              % ("most-voted option", len(multi), top, chance, top - chance, p_hit,
                 tier(p_hit, top - chance, len(multi))))
        print("%-24s %4d %8.3f %8.3f %+8.3f %8.4f %s"
              % ("least-voted is wrong", len(multi), least, least_chance, least - least_chance,
                 p_least, tier(p_least, least - least_chance, len(multi))))
        print("%-24s %4d %8.3f %8.3f %+8.3f %8.4f %s"
              % ("top k options", len(multi), precision, chance, precision - chance, p_top,
                 tier(p_top, precision - chance, len(multi))))
        print("%-24s %8.3f   permutation p %.4f" % ("option-level AUC", a, p_auc))

        above = hit = keyed = covered = 0
        for r in multi:
            keyed += len(r["correct"])
            for k, v in shares(r).items():
                if v > 0.5:
                    above += 1
                    if k in r["correct"]:
                        hit += 1
                        covered += 1
        if above:
            print("options above 50%%: %d, correct %d, recall %d/%d"
                  % (above, hit, covered, keyed))


if __name__ == "__main__":
    main()
