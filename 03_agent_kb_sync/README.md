# Shared Knowledge Sync Check

## What this does

One command tells you whether the three copies of the knowledge base still agree. The GitHub repositories are the source of truth. The agent skill is a deployed copy of one file in the agent repository. The mirror cache holds the copies that are uploaded to the ima libraries. Drift in any of these three is cheap to fix when it is caught and expensive when it is not, because a stale mirror answers questions with old rules and nobody notices.

The script reports one line per check and exits non-zero if anything is out of step. It finds the repository clones by reading their git remotes, so no machine path is stored in this repository.

## What it checks

| Check | Meaning of a pass |
|---|---|
| sync | the clone's HEAD equals the freshly fetched remote, and the working tree is clean |
| skill copy | the deployed `SKILL.md` hashes the same as the committed blob, after line endings are normalised |
| mirrors | every cached mirror body matches its source file byte for byte, after line endings are normalised |
| credentials | no plaintext token in any clone |

Anything the script cannot see is reported as skipped, never as passing. A skipped check is not evidence of health.

## Two rules worth keeping

A mirror carries four header lines before its body. The body starts at the fifth line, which is how the script separates them without parsing the header text.

Line endings differ between machines. The script strips carriage returns before comparing, so a Windows copy of an identical file does not report as stale. A real stale mirror shows a difference in the hundreds or thousands of characters, not one per line.

## Run it

Python 3, standard library only.

```
python check_sync.py --root <directory holding the clones> --cache <directory holding the mirror copies> --skill-dir <directory holding SKILL.md>
```

Run it at three points: when a session starts, after every push, and once a week. Expected output on a healthy machine:

```
PASS   sync agent-shared-knowledge      <sha>
PASS   skill copy                       <sha prefix>
PASS   mirrors                          13 files match their source
PASS   credentials                      no plaintext token in any clone
```

## Known gaps

The script cannot see inside the ima libraries. It compares the cached copy against the source file, not the entry that was uploaded. Confirming the uploaded entry still needs a library listing after each write.

Deletion, renaming, moving an entry into a folder, and creating a folder have no official interface. The script does not attempt them and neither should anything else that uses the official credential path.
