# M8 tester script: tidy, approve and undo with no help

The M8 acceptance check (docs/05) is: **a non-technical tester completes tidy, approve and undo with no help.** The owner runs this session. Claude Code cannot: it needs a person who has never seen the app.

The app in M8 is a developer build. It works only on a generated fixture in a temporary folder, never on a real Downloads folder (D62). The tester sees the real screens; only the folder is made up.

## Before the session (the owner, about 10 minutes)

In Git Bash, from the repository:

```sh
export TRIAGE_DEV_ROOT="$(mktemp -d)/Downloads"
export TRIAGE_DEV_DATA="$(dirname "$TRIAGE_DEV_ROOT")/data"
uv run python -m evals.cli build --out "$TRIAGE_DEV_ROOT" --seed 1729
cd app && pnpm install && pnpm tauri dev
```

The app opens on Home with the button "Tidy my Downloads". If it says "The app could not start its engine", read the text under it. Usually one of the two variables is missing, or a folder is not in the temporary folder.

To see the result in Explorer, open the folder that `echo "$TRIAGE_DEV_ROOT"` prints.

## The session (the tester, alone with the app)

Say only this, then stay silent and take notes:

> "This app tidies a Downloads folder. Please use it to tidy this one. Look at what it plans to do and change anything you disagree with, then let it go ahead. Afterwards, put everything back the way it was."

Do not point, explain or answer questions about the screens. If the tester is stuck for 2 minutes, write down where, and only then help.

## What to write down

| # | Step | Done with no help? (yes / no, and where they got stuck) | Time |
|---|------|-----------------------------------------------------------|------|
| 1 | Started a tidy-up from Home | | |
| 2 | Read the plan, and understood what "Quarantine" and "Needs your look" mean | | |
| 3 | Changed at least one line (optional, but note whether they found how) | | |
| 4 | Approved, and answered the second question if one was asked | | |
| 5 | Saw what was moved | | |
| 6 | Undid everything (from the Done screen or from History) | | |
| 7 | Confirmed in Explorer that the files are back | | |

Also note any word they read aloud and did not understand, anything they expected to be clickable that was not, and anything that worried them.

## Pass

Steps 1, 2, 4, 5 and 6 are done with no help. Step 3 and the notes are reported, not scored. Write the result, with the tester's description (not their name) and the date, under the M8 report's heading 3 in docs/07.

## After

Close the app: the engine stops with it. Delete the two temporary folders.
