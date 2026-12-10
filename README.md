# Downloads Triage

A Windows desktop app that tidies the loose files in your Downloads folder, and never deletes anything.

A model proposes a plan: by default a free local model on your own PC, or just the built-in rules. You review the plan and approve it. Then a separate executor, with no AI in it, does the moves. Every step is written to a journal, and every move can be undone.

Open source under the [MIT license](LICENSE). **Status: beta, not yet released.** The installer is unsigned for now, so Windows Smart App Control blocks it; see the [Code signing policy](CODE_SIGNING_POLICY.md).

## What it does, and what it never does
- It sorts your files into Important (ID, Finance, Education, Legal, Medical, Work), Documents, Images, Video and Audio, Installers, Archives, Other and Needs your look. Junk goes to a `_Quarantine` folder.
- It finds important files, such as ID card scans, bank statements, degrees and contracts, even when their names say nothing. This uses detectors and Windows' own offline text recognition.
- It **never** deletes, never overwrites, never runs commands, and never touches anything outside Downloads. It acts only on a plan you approved.
- It works offline by default. Nothing leaves your PC unless you choose a cloud model in Settings ([privacy](CODE_SIGNING_POLICY.md#privacy)).
- Undo puts every file back, checked by hash.

## How it is built
| Part | What it is |
|---|---|
| `app/` | Desktop app (Tauri 2, React, TypeScript). It has no file, shell or network permission and talks only to the engine on 127.0.0.1 |
| `engine/` | Python 3.12 and LangGraph: scan, classify, validate, approve, apply, undo. Guards G1 to G11 are code, not prompt text |
| `tools/` | Read-only MCP tool server, with its root fixed to Downloads |
| `executor/` | The only code that writes files |
| `evals/` | A generated 500-file test folder (fake data only), its answer key and the scoring |
| `docs/` | The design, which is the source of truth: start with [CLAUDE.md](CLAUDE.md) |

It was built milestone by milestone (M0 to M9); [docs/05-milestones.md](docs/05-milestones.md) lists them with their acceptance checks. Each pull request carries its milestone's report, with the evidence behind it.

## Developing
After cloning, point git at the repository's hooks:

```
git config core.hooksPath .githooks
```

`core.hooksPath` lives in `.git/config`, which is not committed, so every clone needs this once. It enables `.githooks/pre-push`, which refuses any push to `main`. Until it is set, the PreToolUse hook in `.claude/settings.json` refuses `git push` outright.

Then, with [uv](https://docs.astral.sh/uv/) installed and nothing else:

```
uv run pytest
```

uv fetches Python 3.12 and the locked dependencies on first run.

**Never run the engine on a real folder while developing.** Use a generated test folder in a temporary directory:

```
python -m evals.cli build --out <empty temp folder> --seed 1729
python -m evals.cli rules --data <folder> --root <fixture>
python -m evals.cli score --key <fixture>__answer_key.json --mode rules --data <folder> --root <fixture> --run run-1 --plan plan-1
```

## Contributing and security
Issues and pull requests are welcome. Please read [CLAUDE.md](CLAUDE.md) first: its safety rules are not negotiable. Report security problems privately, as [SECURITY.md](SECURITY.md) describes.

## License
[MIT](LICENSE). The installer also ships open-source components under their own licenses: CPython (PSF license), and the Python packages pinned in `uv.lock`.
