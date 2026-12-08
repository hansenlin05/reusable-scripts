# Reusable Scripts

This repository holds scripts that can be used again in other projects. Each top-level folder has a number and an English name. The number keeps the folders in a stable order when new ones are added.

The first folder is `01_exam_mcq_strategy`. It checks past multiple-choice papers for clues that might help a student guess. A clue is kept only if it beats random guessing and still works when the paper is split into smaller groups. The tool reads four-option papers from Markdown and papers with other option counts from JSON.

Keep input paths near the top of a script. Describe the expected data in the folder README. Course papers, answer keys, and personal data do not belong in this repository.
