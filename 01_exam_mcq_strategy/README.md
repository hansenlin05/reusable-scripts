# Multiple Choice Answer Pattern Checks

## What this does

This folder checks a past exam paper or a set of in-class poll responses for guessing clues. A clue is a simple rule about the options, such as "the answer is A" or "the answer is the longest option". A poll clue uses the class vote counts instead. The tool asks whether the rule finds the right answer more often than random guessing would. It is meant for a student who has not studied and wants to gain a few marks, not for proving how an examiner writes papers.

Guessing is worked out for each question. If a rule marks two of four options, random guessing would be right half the time. A rule that is right 60% of the time is stronger than guessing. A rule that is right 50% of the time is not.

## Two layers of results

| Label | Meaning |
|---|---|
| confirmed | Clears every strict check in its direction: at least 10 points of gain, correction for many clues, and the same sign in both halves and in every paper supplied |
| possible | At least 5 points of gain in one direction on at least 3 questions, but one or more strict checks failed |
| thin | A directional gap under 5 points, or on fewer than 3 questions |
| none | No gap between hit rate and chance |

A student can use a confirmed clue as a tiebreak and may try a possible clue when the answer is unknown. A thin clue is only an observation. The first version printed only confirmed rules, which ignored the student's actual situation. Both layers are now reported, with the weaker one clearly marked. A negative gap means the options fitting the clue are right less often than chance; the tool reports those as avoid, and the same checks apply in that direction.

The strict checks are: at least 5 questions, at least 10 percentage points from guessing in one direction, correction for testing many clues at once, and the same sign in both halves and in every paper. An optional train and holdout check gives a stricter test on a fresh slice of questions.

## Run it

Python 3, standard library only.

```bash
cd 01_exam_mcq_strategy

# single-answer questions
python run_checks.py --pe1 paper_one.md --pe2 paper_two.json --alpha 0.05 --holdout

# select-all-that-apply questions
python multi_checks.py --bank multi_questions.json --alpha 0.05

# in-class poll responses
python poll_checks.py --bank poll_questions.json

# extra stability checks for numeric clues
python stability.py --pe2 paper_two.json --trials 10000 --rule "closest to mean"
```

The output shows one row per clue. `n` is the number of questions the clue applies to. `chance` is the guessing rate. `hit rate` is how often the clue finds the answer. `gain` is the gap between the two. `p` and `q` show how unusual the gain is. `tier` is the label from the table above. A short list of usable clues is printed at the end.

## Input formats

The Markdown reader expects question blocks headed `## Q<number>`, four options written as `**A.**` to `**D.**`, and a line with `Correct answer: X`.

The JSON reader expects an array of objects with `n`, `opts`, `ans`, `stem`, and an optional `lo` or `stem_clean`. The options may number more than four, and the guessing rate adjusts to the number of options.

The multi-select reader expects `n`, `opts`, `correct` as a list of letters, and `stem`. Each option is judged on its own, so the number of right answers is never guessed in advance.

The poll reader expects `n`, `correct` as a list of letters, and `votes` as a map from each option letter to its vote count. `n_opts` is optional and is inferred when absent.

## What the rules look at

| Group | Clues |
|---|---|
| Answer position | A, B, C, D, and the overall share of each position |
| Option length | longest, shortest, longest with ties, middle, neither longest nor shortest |
| Numbers | odd, negative, a multiple of five, contains zero, closest to mean, closest to median, middle numeric rank, answer is sum of two others |
| Wording | hedge words, no hedge words, absolute words, no absolute words, negative words, all or none above, words shared with the stem, words reused from another question stem |
| Option pairs | options that have a contrasting twin |
| Per word | any content word in at least two options |
| Poll consensus | most-voted option, top two options, least-voted option, top k options, option-level vote share |

The poll check does not use question text. It compares the vote share of correct and incorrect options, and it shuffles the keyed options within each question to see how often a random key would look as good. A poll result describes what the class knew after teaching or discussion, not a habit of the examiner.

The wording and length families follow published testwiseness and item quality guidance. Letter rhymes were dropped because published guidance and large banks disagree about them. Numeric rules run only when every option is a plain number, so they do not affect word-based questions. These clues flag possibilities for review. They do not prove that a setter meant to leave a clue.

`stability.py` adds checks that the main table does not print. A permutation test shuffles answer letters within each question. Leave-one-out shows whether one question drives the gain. The overlap-free helper measures a rule after questions already explained by a related rule are removed. A clue should keep its direction under these checks before it is used as a tiebreak.

## Where the older work lives

Earlier working scripts split raw papers into question blocks, fixed known parse errors, and tried each rule family. They used absolute paths on one machine and are kept outside this repository. Published here are only the tools that run on the input formats described above.

## Limits

A confirmed clue only narrows the options when a student is unsure. It does not replace knowing the material. A paper with a few dozen questions is too small for a strong claim. Treat any clue found there as a guess to test on the next paper. Published high stakes exams deliberately balance answer positions, which weakens letter-based clues.
