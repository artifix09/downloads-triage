# The M6 live run in Windows Sandbox (B.4)

How to repeat the live run: a fresh fixture inside Windows Sandbox, with the real model, through scan, plan, approve, apply, undo and score. The kit is in `evals/sandbox/`, and `tests/test_sandbox_kit.py` pins its safety settings.

## What goes in, and what never does
- In: a `git archive` of one commit; uv 0.13.5 and Ollama 0.40.14, downloaded from their GitHub releases with their sha256 checked; a uv-managed CPython 3.12 and the locked wheels, downloaded by the staged uv; and the qwen3.5:4b manifest and the 8 blobs it names, **copied** from `%USERPROFILE%\.ollama\models` (D40 (2)). The model's `manifests-v2` entry, which Ollama needs to report the registry digest the run checks, is rebuilt in the stage from its already-staged `manifest.list.v2+json` blob, not read from the profile. That model is the only thing read from the profile, and `C:\TriageSandbox\stage\copied-from-profile.txt` lists every file with its sha256 and confirms each source is still present and unchanged. And one Microsoft OS file, Windows OCR's en-US language pack `C:\Windows\OCR\en-us\MsOcrRes.orp`, **copied** and listed with its sha256 in `copied-from-windows.txt` (D48): Windows Sandbox ships with an empty `C:\Windows\OCR` and cannot add the language feature without network.
- Never: anything else from `%USERPROFILE%`, the owner's Downloads, Documents, Desktop or Pictures, or the host's Ollama server. Sandbox networking is off, so a host server could not be reached anyway, and G11 would refuse anything that is not loopback.

## Settings (`evals/sandbox/triage.wsb`)
- Networking, vGPU, clipboard, audio and video input and printers: off. Memory: 8 GB.
- `C:\TriageSandbox\stage` mapped **read-only** at `C:\stage`.
- `C:\TriageSandbox\out` mapped writable at `C:\out`: the only host folder the Sandbox writes.

## Steps

1. **Enable Windows Sandbox once** (Windows 11 Pro; admin; then reboot):
   ```powershell
   Enable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM
   ```
2. **Stage, on the host**, from the repository root in an ordinary PowerShell. It needs the network once, for about 1.7 GB of downloads (mostly the Ollama archive), and about 9 GB of disk. It refuses a stage or out folder that is not empty, and never deletes, moves or overwrites anything.
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File evals\sandbox\stage.ps1
   ```
   To stage a particular commit, add `-Commit <sha>`. The commit is recorded in `stage\repo-commit.txt` and printed again inside the Sandbox.
3. **Close the browser and other large programs.** The Sandbox takes up to 8 GB, and the model runner about 3.8 GB of it.
4. **Open the Sandbox:** double-click `evals\sandbox\triage.wsb`. At logon, a PowerShell window runs `C:\stage\repo\evals\sandbox\inside.ps1`, which:
   1. copies the stage to `C:\w` inside the Sandbox with `copy-stage.ps1`, which never follows a link and names each one it leaves out (uv leaves one in `python\` that points at the host's absolute stage path; following it stopped the first run on 2026-11-27);
   2. runs `uv sync --offline --frozen`; takes ownership of the Sandbox's own (disposable) `C:\Windows\OCR` and copies the staged en-US pack into it, without overwriting (D48); and stops if Windows OCR is still not available;
   3. starts a fresh `ollama serve` on 127.0.0.1:11434 and stops, before any run, if `/api/tags` does not give qwen3.5:4b the digest `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`;
   4. builds a fresh fixture in `C:\Windows\Temp\sb\s1729`, then runs `evals.cli model` (scan, classify, validate, approve, apply), `undo` and `score`, the same commands as on the host;
   5. stops the Ollama server.

   It takes about 10 to 15 minutes. To run both seeds, start it again by hand inside the Sandbox with `-Seeds 1729,20261031`, into a new, empty out folder.
5. **Read the results on the host**, in `C:\TriageSandbox\out`: `transcript.txt` (everything printed), and for each seed `s<seed>\build.txt`, `model.txt` (time, tokens, peak RAM, and the one-line JSON report), `undo.txt`, `scorecard.txt`, `exit-codes.txt`, and the store in `s<seed>\data`. `score` exits 0 only when every gated row passes.
6. **Close the Sandbox.** Its disk is discarded. `C:\TriageSandbox\stage` is left in place, for the owner to remove.

## Checking a result again
The fixture root is discarded with the Sandbox, so the scorecard cannot be recomputed on the host. The store in the out folder can still be read: its journal chain checked and any line asked "why", from the repository's own environment:
```powershell
uv run python -m engine.dev why --data C:\TriageSandbox\out\s1729\data --run run-1 --plan run-1-plan --file <name>
```

## M9: the installer run
The acceptance run for the installer (docs/05-milestones.md, M9). A release build works on the real Downloads folder, so it is only ever installed inside the Sandbox, whose Downloads is filled with the fixture and discarded afterwards. The Sandbox has no network, so Ollama is absent: the app runs on rules only, and Settings shows the first-run check's "Ollama is not installed" text, which is part of what is checked.

1. **Build the installer, on the host:** `uv run python packaging/build_installer.py`. It prints the installer's path and sha256. CI also builds one on every push (the `installer` job's artifact).
2. **Stage, on the host**, from the repository root in an ordinary PowerShell. It needs no network, and refuses a stage or out folder that is not empty:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File evals\sandbox\stage-installer.ps1
   ```
   It copies the newest `build\installer-*\*.exe` (or `-Installer <path>`) and its sha256 into `C:\TriageSandbox\install-stage`, builds a fresh fixture (seed 1729) there, and makes an empty `C:\TriageSandbox\install-out`.
3. **Open the Sandbox:** double-click `evals\sandbox\installer.wsb`. At logon, `inside-installer.ps1` checks the installer's hash, copies the fixture into the Sandbox's own Downloads (never following a link), saves a listing, and starts the installer. Then it waits for a person at each step and saves a listing after it:
   1. install: **no administrator prompt** should appear;
   2. Settings: the local model text; then tidy, check the plan, approve;
   3. History: the "You kept X of Y suggestions as they were" line; undo the tidy-up;
   4. tidy and approve again, so some files are in quarantine; close the app;
   5. uninstall from Settings > Apps, answering **Yes** to putting quarantined files back.
4. **Read the results on the host**, in `C:\TriageSandbox\install-out`: `transcript.txt`, the listings `1-before.txt` to `5-after-uninstall.txt`, the store in `data\`, and the person's `notes.txt`. Passing means: no admin prompt; `3-after-undo` equals `1-before` apart from empty folders the tidy-up made; `5-after-uninstall` has no file left under `_Quarantine`; and the journal chain of each run in `data\` verifies, from the repository's own environment (an empty list means intact):
   ```powershell
   uv run python -c "from engine import journal, store; c = store.connect(r'C:\TriageSandbox\install-out\data'); print([journal.verify_chain(c, r, check_head=False) for r in ('run-1', 'run-2')])"
   ```
5. **Close the Sandbox.** The stage and out folders are left for the owner to remove.

## M9: the installer run, unattended
The same acceptance run with no one at the keyboard. Stage as above (step 2, with `-Installer <the CI artifact's .exe>`), then open `evals\sandbox\installer-auto.wsb` (8 GB, as docs/05 asks; no network). `inside-installer-auto.ps1` does everything inside the Sandbox's own session and its own, disposable Downloads, writes `summary.txt` (one PASS or FAIL line per check, then `exit 0` only if all passed) and shuts the Sandbox down. The checks:
1. the installer's manifest asks for no elevation (`asInvoker`); a silent install exits 0 and lands per user: under `%LOCALAPPDATA%`, one HKCU uninstall key, none in HKLM;
2. the installed app opens its window, starts `engine-runtime\python.exe` on `%LOCALAPPDATA%\Triage` with no dev root, and its page shows "Tidy my Downloads" (read by UI Automation; a screenshot is saved as `app-window.png`); closing the app stops the engine (D62);
3. the installed engine, started as the app starts it and driven through its own API: the first-run check reports no Ollama; a tidy-up moves files and reports acceptance (D72); undo puts every file back (same paths and sizes); a second tidy-up puts files in quarantine;
4. the real uninstaller (not silent), answered by UI Automation inside the Sandbox: it asks the D71 question, Yes is pressed, every quarantined file is back at the top of Downloads, the program and its uninstall key are gone, and the journal is kept (copied to `data\`).

UI Automation here presses buttons only inside the Sandbox, never on the host. The window check in step 2 is the one part a person sees better: `app-window.png` is the evidence.

Run `evals\sandbox\keep-awake.ps1` alongside (it needs no admin rights): a host that sleeps pauses the Sandbox while the script's deadlines run on. Inside the Sandbox the script makes two adjustments, each recorded as a NOTE in `summary.txt`: it switches Smart App Control off after recording that it blocks the unsigned installer (D73 (8)), and it points the app at the WebView2 folder actually on disk, because the Sandbox's registry names an older version (D73 (1)). NSIS's buttons appear to UI Automation in the Sandbox as panes with no Invoke support, so they are found by exact name and pressed with the standard `BM_CLICK` message. The first full pass (try 10, 2026-11-29) is kept in `docs/evidence/m9/`.
