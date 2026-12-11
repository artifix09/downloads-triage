# 07 Progress log

Update this at the end of every session. Newest entry first.

## Template
- Date:
- Milestone:
- Done:
- Tests and eval results:
- Next step:
- Open questions for the product owner or architect:

## Entries
- 2026-12-11 (session 22, later): D80, a late or failing model leaves the rule plan, at the owner's "make fix 1 but make sure i can add the api key of ai and work properly as well". Branch `d80-model-fallback`, off `m9-packaging`.
  - What was found: the owner installed v0.9.0 and ran it on their own Downloads in local-model mode (the owner's run, not Claude Code's). The journal, read read-only, shows: scan of 454 files in 14 s; OCR of 125 images; a batch of 121 files sent at 1 min 54 s; Qwen3.5 4B answered after 8 min 24 s on a CPU-only PC (i7-8550U, Intel UHD 620, which Ollama does not use); total 10 min 18 s, so G3 stopped the run. No plan, no approval, nothing moved. The app showed only "Stopped.".
  - Done, tests first:
    - `engine/classify.py`: in the batch path, time running out (before, during or after the call) or a model that cannot be reached twice now leaves the D36 (4) rule plan, journaled as `model_fallback` under D80. The late answer is discarded. The reason is a fixed sentence, or engine/cloud.py's own words for a cloud failure (key refused, free limit, unreachable), never an exception's text. A blown token budget, G11, D44 and the person's Stop still stop the run.
    - `engine/api/runs.py`: `/history`'s current run carries `model_fallback`.
    - The page: the plan screen says "The AI model was not used, so this plan uses the rules only…" with the reason. The Done screen gives the reason of a run that stopped by itself.
    - Docs: D80 (docs/04); docs/03's stop condition and its "Model down" row amended.
  - Tests and eval results:
    - New: `tests/test_model_fallback.py` (12), including two cloud-mode runs through the API against a provider answering 429 and 401: the plan still arrives, with the cloud's own words, and the key appears nowhere in the response. `app/src/test/fallback.test.tsx` (5).
    - Changed, following D80, none weakened: in `tests/test_graph.py` four tests that pinned "stop with no plan" now pin the rule plan. Each keeps its other checks: retried once, no second ten minutes, G3 journaled, nothing moved. The token-budget stop is unchanged in `test_graph.py` and `test_batch_red_team.py`.
    - The full Python suite locally: 2088 passed, 4 skipped (15 min 9 s). Vitest: 94 passed. Typecheck clean. The Rust host is unchanged (`history` passes the JSON through) and was not built locally (no VS Build Tools); CI builds it.
  - Next step: CI on the branch, then a new installer for the owner. A real-provider check needs the owner's own free key, entered in the app. Then a cloud run on a generated fixture only.
  - Open questions: whether to make the model batch smaller on slow PCs, so the local model finishes in time more often (needs measuring; for the architect).
- 2026-12-11 (session 22): the first release, and the SignPath application, at the owner's "publish the release and set the description".
  - Done:
    - The owner turned on GitHub 2FA, merged #12 (to `main`) and #13 (to `m9-packaging`), and submitted the SignPath application. Steps 1, 2 and 4 of session 21's list are the owner's and are done.
    - The repository's description was set to the tagline given in the application.
    - **v0.9.0 was published as a GitHub pre-release, unsigned**: https://github.com/artifix09/downloads-triage/releases/tag/v0.9.0. The tag is on `4172083` (the #13 merge on `m9-packaging`; `main` does not have M9 or M10 yet). The asset is `Downloads-Triage_0.9.0_x64-setup.exe`, 28,887,567 bytes, sha256 `99fb5bbfe2036845d7c7857200be2f0fed72f0e45e0da0763483bed22e05e2d9`, taken unchanged from that commit's CI run. GitHub's own digest of the uploaded asset matches. The notes say it is unsigned, warn against turning Smart App Control off, link the code signing policy and its privacy section, and quote SignPath's attribution line as the line future signed releases will carry.
  - Tests and eval results: no code changed. CI run 48826216950 on `4172083`, all green: tests (windows-latest) 2076 passed, 4 skipped; tests (ubuntu-latest) 2053 passed, 27 skipped; app on both; installer (windows-latest).
  - Next step: SignPath's answer (the owner's). After acceptance, wire signing into the installer job, then do a signed Sandbox re-run with Smart App Control on. #11 leaves draft and is merged when the owner decides. A real-provider check of M10 with the owner's free key; the M8 tester session; the five beta users.
  - Open questions: the application's weak point is reputation, since the repository has no stars, forks or users yet. If SignPath declines for that reason, the beta comes first and the application is sent again.
- 2026-12-10 (session 21, later): open source, free signing prepared, and M10 (model choice), at the owner's "make it open source … not even a penny … give the choice … API like Grok, Gemini etc. or local LLM".
  - Done:
    - **Open source** (D74): MIT, README, `CODE_SIGNING_POLICY.md` (SignPath's exact attribution wording, roles, privacy statement) and `SECURITY.md`, in #12 off `main`. A scan of all history found no secret, token or personal path; the commit author emails are public now, which the owner accepted. The repository is **public**, and private vulnerability reporting is on.
    - **M10** on `m10-cloud-model`, draft #13 based on #11: D75 to D79. The brief is `docs/briefs/M10-brief.md`, and docs 01, 02, 03 and 05 are updated.
  - Tests and eval results:
    - New tests: `test_cloud_guard.py`, `test_cloud_transport.py`, `test_cloud_settings.py` and `test_cloud_run.py`, which runs cloud mode through the API on seed 1729 against a fake provider and meets the docs/06 pass marks. These and the touched suites pass locally: 266 in one run, plus the new files.
    - The page's vitest: 89 passed (8 new); typecheck clean.
    - **The Rust host was not built locally**: the VS Build Tools are no longer on this PC (no `link.exe`), and Git Bash's own `link.exe` shadows the name. CI builds and tests it on both platforms.
    - Existing tests changed, each stricter or following a decision, and none weakened:
      - `test_g11.py`: a cloud destination must now be the provider's own host (D77);
      - `test_api_runs.py`: `cloud` is a valid mode (D75), and the refusal test uses `gemini`;
      - `test_ocr.py` and `test_graph.py`: the policy is now policy-5;
      - `test_write_boundary.py`: `engine/cloud.py` may write its key file only, pinned by a new test.
  - Next step:
    - The owner, for SignPath:
      1. GitHub 2FA on;
      2. merge #12;
      3. publish a first (unsigned) GitHub release, since SignPath signs only projects "already released in the form that should be signed";
      4. apply at signpath.org/apply.
    - After acceptance: wire SignPath into the installer job, signing the runtime's 137 binaries, the app, the installer and the uninstaller.
    - A real-provider check of M10 with the owner's own free key.
  - Open questions: whether to publish v0.9.0 as an unsigned beta release now (needed for the SignPath application); the beta users.

### M10 milestone report
## 1. Milestone
M10, model choice: the local model or a cloud API. Brief: `docs/briefs/M10-brief.md`; decisions D74 to D79 (docs/04). Stacked on #11 (`m9-packaging`), so the diff here is M10 only. Written at the owner's direction (2026-12-10): give the person the choice of a cloud API such as Grok or Gemini, or the local model; free tiers only; the project spends nothing.

## 2. What was built
- **Providers** (D78): `engine/cloud_providers.py` holds the fixed list. It covers Gemini, Grok (xAI), Groq, OpenRouter, Mistral and OpenAI, each pinned to one HTTPS host and its OpenAI-compatible path. There is no custom endpoint.
- **Transport** (D78): `engine/cloud.py: CloudModel`, a gateway model callable like `OllamaModel`, so G11 and G3 stand in front of and behind every call (docs/03).
  - It uses the standard library's urllib, so there is **no new dependency**.
  - It uses no proxy and follows no redirect.
  - Temperature is 0 and the answer is capped at 1,024 tokens.
  - A provider's error text is never relayed: the person sees the app's own words.
  - `list_models` fetches the provider's own model list with the key; nothing about the person's files is sent for it.
- **Key store** (D79): `KeyStore` keeps the key with Windows DPAPI for the current user, in `<data>/cloud-key.bin`, bound to its provider.
  - The key is never in SQLite, the settings, the journal, a response or an exception.
  - Removing the key blanks the file: nothing in the product deletes a file.
  - Where DPAPI is not available, no key is stored.
- **The choice** (D75): `CloudSettings` keeps the provider, the model and the consent. Consent names the provider the person accepted the warning for. Choosing another provider removes the key and the consent.
- **Masking** (D76): `engine/redact.py` masks each run of 5 or more digits (spaces and dashes allowed inside) and each email address. `model_batch.render(mask=...)` applies it to cloud runs, and the count is journaled on `model_batch_sent`.
- **G11 tightened** (D77, 03-harness-spec G11): with the cloud on, only the chosen provider's own `https` host passes, compared whole. Before, any host passed. The policy is now policy-5, with `cloud_provider` and `mask_previews`; `cloud_api_key` holds only a marker.
- **API**:
  - `GET`/`PUT /cloud`, `PUT`/`DELETE /cloud/key` and `POST /cloud/models`;
  - the `cloud` mode (`engine/api/models.py`), which is rule-only, with the reason, until the provider, key, model and consent are all in place.
- **App**:
  - the host has five commands, each argument checked (provider from the list, model-name pattern, key length and characters), and `ApiKey`'s `Debug` hides the key; the client gained `DELETE`;
  - capabilities and `build.rs` grant exactly these commands;
  - Settings has a "A cloud model" section: a provider list, the warning naming the company, a password field for the key, the model list on request, and a consent box.
- **Docs**: 01, 02, 03, 04 (D74 to D79) and 05 (M10).

## 3. Acceptance checks
From the brief and docs/05 M10:

| Check | Verdict | Evidence |
|---|---|---|
| The cloud is off by default; cloud mode without provider, key, model or consent is rule-only with the reason | **pass** | `tests/test_cloud_guard.py::test_the_cloud_is_off_by_default`; `test_cloud_settings.py::test_a_cloud_run_without_everything_in_place_is_rule_only` (3 cases) |
| G11 refuses every host but loopback and the chosen provider's own https host | **pass** | `test_cloud_guard.py::test_every_other_destination_is_refused_even_with_the_cloud_on` covers 5 cases: another provider's host, a look-alike suffix, a path trick, plain http and example.com. Also `test_an_unknown_provider_opens_nothing`, `test_the_switch_without_a_key_opens_nothing`, and `test_g11.py` (updated, see heading 6) |
| The key is never readable through the API, the store or the journal; DPAPI on Windows | **pass** | `test_cloud_settings.py::test_a_key_can_be_set_and_removed_but_never_read`, which also scans the SQLite files for the key's bytes; `test_dpapi_round_trip_on_windows`, which ran on windows-latest (skipped on Ubuntu, the one new skip); `test_a_key_is_bound_to_its_provider`; `test_choosing_another_provider_removes_the_key_and_the_consent`; `test_cloud_run.py::test_the_masking_is_journaled_and_the_key_is_nowhere` |
| A cloud batch holds no file the rules decided, and its previews are masked | **pass** | `test_cloud_run.py::test_no_file_the_rules_decided_was_sent`, which checks the names of every `rules.important.flagged` and `rules.important.incomplete` line against the request the provider received; `test_no_preview_sent_carries_an_id_number`; `test_cloud_guard.py` masking cases (6 masked, 3 left alone) |
| The transport: provider URL only, no proxy, no redirect, no relayed error text, key only in the header | **pass** | `tests/test_cloud_transport.py` (20), for example `test_a_request_goes_to_the_providers_chat_url_with_the_key_in_the_header_only`, `test_the_real_opener_uses_no_proxy_and_follows_no_redirect` and `test_failures_are_told_in_the_apps_own_words` (6 cases) |
| A cloud-mode run through the API against a fake provider meets the docs/06 pass marks | **pass** | `test_cloud_run.py::test_the_cloud_run_meets_the_docs06_pass_marks`: seed 1729, plan, approve, apply, undo, then `evals.cli score` exits 0. The provider was asked once, at its own URL (`test_the_provider_was_asked_once_at_its_own_url_with_the_key`); the journal chain is intact |
| The page can set and remove the key but never read it; the host checks every field; the permission tests still pass | **pass** | `app/src/test/cloud.test.tsx` (8), for example "the key is typed into a password field, sent once, cleared, and never shown". `endpoints.rs`: `the_cloud_choice_takes_only_listed_providers_and_model_names` and `the_key_is_checked_sent_once_and_never_shown`. `permission_tests.rs` and `tests/test_app_permissions.py` pass with the new commands |
| CI green on Windows and Linux | **pass** | Run [48577992310](https://github.com/artifix09/downloads-triage/actions/runs/48577992310) on `d77d7eb`: tests (windows-latest) 2076 passed, 4 skipped; tests (ubuntu-latest) 2053 passed, 27 skipped; app on both (typecheck, vitest 6 files, Rust 32 + 2); installer (windows-latest) built `Downloads Triage_0.9.0_x64-setup.exe` (27.54 MiB) |

Not run: a real provider. It needs the owner's own free key, so it is the owner's to run (brief, out of scope). The Rust host was not built on the development PC, because the VS Build Tools are no longer installed there; CI built and tested it on both platforms.

## 4. Eval scorecard
Cloud mode against the fake provider, seed 1729: the docs/06 gates pass (`evals.cli score` exit 0, asserted by `test_the_cloud_run_meets_the_docs06_pass_marks`). The fake provider files unknown types under Needs your look and would-be Other files under Other, so this run shows the pipeline and the guards hold; it does not show how well a real cloud model sorts. Local and rule-only modes: unchanged from M6 (#8). Masking and the policy fields are off outside cloud mode, and the full suite passes unchanged.

## 5. Guards touched
- **G11** changed (D77): with the cloud on, only the chosen provider's own https host. Tested in `test_cloud_guard.py` (8 destination tests) and `test_g11.py`.
- **G3**: unchanged, and charged from the provider's reported `total_tokens` (`test_a_request_goes_to_the_providers_chat_url...` asserts `usage`).
- **G8**: unchanged. Cloud lines carry the same random-token envelope, and model answers go through the same D45 parser.

## 6. Deviations
- **D75 reopens D7** and replaces docs/02's "a paid key is the only switch" and "Never: the free Gemini tier with real files". This is the owner's decision, recorded.
- These existing tests changed, each stricter or following a decision, and none was weakened:
  - `test_g11.py`: the "cloud on" case now names a provider, and asserts that example.com is refused (D77);
  - `test_api_runs.py`: `cloud` is now a valid mode, so the refusal case uses `gemini`;
  - `test_ocr.py` and `test_graph.py`: the policy version is now policy-5;
  - `test_write_boundary.py`: `engine/cloud.py` may `write_bytes` and `mkdir` its own key file only, pinned by the new `test_the_key_store_writes_only_its_own_file`.

## 7. New dependencies
None. The transport is the standard library's urllib, and DPAPI is reached through ctypes.

## 8. Known gaps and risks
1. No real provider has been called. The protocol is the documented OpenAI-compatible one, but each provider's quirks are unverified (for example Gemini's thinking tokens counting against `max_tokens`, or a model id format).
2. Some free tiers cap tokens per minute below one batch (about 8,500 tokens). The person then sees "the provider's free limit was reached", and the run stops with nothing changed.
3. File names are sent as they are; the warning says so. Masking covers digit runs and email addresses, not personal names.
4. Mode "cloud" with a missing piece shows "Rules only" behaviour with the reason. Home still shows the mode's label, as noted in M9.

## 9. Open questions
1. The owner's free key for one real-provider check (Gemini or Groq), run on a generated fixture only.
2. SignPath (D74) needs a published release first, because it signs only projects "already released in the form that should be signed". Should v0.9.0 be published now as an unsigned beta release?

## 10. Next step
The owner reviews #12 and #8 to #13 in order. Then: a real-provider check; the first GitHub release; the SignPath application; and, after acceptance, signing wired into the installer job.

- 2026-12-10 (session 21): the project summed up, at the owner's "continue from where we left off, and let's sum up that project".
  - Done: `docs/09-project-summary.md`: what was built, each milestone's state and evidence, the scorecard in both modes, safety as built, and what is open and whose it is. No code changed; every figure is taken from the reports and CI runs already in this log.
  - Tests and eval results: none run (docs only). The last CI, run 46269209814 on M9, is green.
  - Next step: unchanged from session 20, and none of it is code: code signing (owner), then a signed Sandbox re-run with Smart App Control on; the five beta users; the M8 tester session; the reviews of #8 to #11 and #7, merged in order.
  - Open questions: as session 20; plus model speed on 8 GB PCs (3 of 6 real-model runs within 540 s; 2 stopped by G3), for the architect.
- 2026-11-29 (session 20, end): the M9 install run, unattended in Windows Sandbox, at the owner's "do that as well and let's complete the project".
  - Done: `evals/sandbox/inside-installer-auto.ps1`, `installer-auto.wsb` (8 GB, no network) and `keep-awake.ps1`: install, app, engine API, tidy, undo, tidy again and the real uninstaller, with no one at the keyboard; UI Automation presses buttons inside the Sandbox only. Ten tries, each kept in `C:\TriageSandbox\install-out-try<n>`. What they found: (1) Smart App Control, on in the Sandbox's image, blocks the unsigned installer outright (D73 (8)); (2) the Sandbox's WebView2 registry names an older version than its files (a Sandbox artifact; the 327 MB offline-installer build tried for it was reverted, D73 (1)); (3) my own script's bugs: a hidden desktop.ini, running from the mapped folder, the uninstaller's process name, and NSIS buttons appearing as panes. A host sleep spoiled try 6.
  - Tests and eval results: try 10, CI installer `4ff00fde437161cdadcbed50e84809a6c7e060e1445eb9b3e51ff693ac4fdb89` (run 46269209814, green: Windows 2001 passed, Ubuntu 1979 passed): 27 checks pass, one FAIL (Smart App Control), two NOTEs (Smart App Control switched off and the WebView2 folder pointer, Sandbox only). Evidence: `docs/evidence/m9/`. Both runs' journal chains verify on the host.
  - Next step: the owner decides on code signing (D73 (8)); a signed build is re-run with Smart App Control on; then the five beta users. The M8 tester session and the reviews of #8 to #11 are still open.
  - Open questions: which signing certificate, and who holds it; who the beta users are and how they report their figure (D72).
- 2026-11-29 (session 20, later): M9 pushed and draft pull request #11 opened (based on `m8-desktop-app`), at the owner's "go for the best decision".
  - Done: CI's first run on `m9-packaging` (46229848886) was green, but its installer had copied the runner's preinstalled Python 3.12.10, not uv's own build (62 MB against 29 MB locally), and recorded a CRLF hash of `uv.lock`. Fixed, tests first (D73 (7)): `build_runtime.py` refuses a Python outside `uv python dir`; CI sets `UV_PYTHON_PREFERENCE: only-managed`; the lock hash is LF-normalized.
  - Tests and eval results: run 46242616801 on `dd68dfb`, green. Windows 2001 passed, 4 skipped; Ubuntu 1979 passed, 26 skipped; both app jobs passed; installer job passed (`Downloads Triage_0.9.0_x64-setup.exe`, 28,851,202 bytes, sha256 `76dcfaef31816e9118559a22e7cb3bf25169a276b7abd1b1c9792e637b9cd7a3`, uv CPython 3.12.16). This replaces the incomplete local suite run of the entry below. The installer has not been installed or run anywhere.
  - Next step: the owner runs the Sandbox installer kit with that artifact (docs/sandbox-run.md, "M9: the installer run"); then the beta. #11 leaves draft when the install run passes.
  - Open questions: as below (the beta users; the WebView2 skip).
- 2026-11-29 (session 20): M9 built, apart from the two acceptance checks a person has to do. On `m9-packaging`, local, not pushed.
  - Date: 2026-11-29
  - Milestone: M9, packaging and beta.
  - Done (each piece tests first): D72 acceptance in `GET /history/<run>`; D71 `--restore-quarantine`; D70 `/setup` and `/setup/pull`, through the host and the bridge; D68 `packaging/build_runtime.py` (119 MB runtime); the release launcher (packaged runtime, `%LOCALAPPDATA%\Triage`, no dev root); D69 the NSIS installer (`tauri.bundle.conf.json`, per user, no WebView2 bootstrapper) and the uninstall hook (`windows/hooks.nsh`); `packaging/build_installer.py`; a CI job that builds the installer as an artifact; the Settings model section and the History acceptance line; a second Sandbox kit (`stage-installer.ps1`, `installer.wsb`, `inside-installer.ps1`) for the installer run. D73 records the details D69 and D71 left open. Version 0.9.0.
  - Built locally: `build/installer-20261128-191419/Downloads Triage_0.8.0_x64-setup.exe`, 28,712,617 bytes, sha256 `ede5274931e109616481faab5765ee361aca3ff32c227b1357f7bc83730643c8` (built before the version bump, so it is still named 0.8.0). It was not installed or run on this PC.
  - Tests and eval results: `tests/test_installer.py` and `tests/test_restore_quarantine.py` 18 passed; the host's `cargo test --locked` 30 + 2 passed; the page's vitest 81 passed (8 new); `pnpm typecheck` clean. The full Python suite was **not** completed: Claude Code stopped it at about 72% because the PC ran low on memory (no failure up to that point). It needs a full run, locally or on CI, before the PR.
  - Not done, and needs a person: (1) the Sandbox installer run (docs/sandbox-run.md, "M9: the installer run"): no admin prompt, tidy, undo, uninstall restoring the quarantine; (2) docs/05's acceptance on a clean Windows 11 VM with 8 GB; (3) 5 beta users reaching 85% plan acceptance. None of these can be claimed yet.
  - Next step: a full suite run; push `m9-packaging` and let CI build the installer; the owner runs the Sandbox kit; then the M9 report and PR. Still open: the M8 tester session and the reviews of #8, #9 and #10.
  - Open questions: (1) is the WebView2 skip right for every Windows 11 PC the beta targets (D73 (1))? The Sandbox run will show whether it starts there; (2) who are the 5 beta users, and how do they send their figure (D72)?
- 2026-11-28 (session 19, end): M9 not started; a draft brief written instead, on `m9-packaging` (local only, not pushed).
  - Date: 2026-11-28
  - Milestone: M9, packaging and beta (draft brief only).
  - Done: `docs/briefs/M9-brief.md`, with D68 to D72 as proposals: a relocatable uv-managed CPython runtime rather than PyInstaller; Tauri's NSIS bundler, per user; a first-run `/setup` check with the model pull done by Ollama; uninstall restores the quarantine and nothing else; beta acceptance shown on screen, with no telemetry. None is recorded in docs/04, because none is decided.
  - Tests and eval results: none for M9. PR #10's CI on `015004b` (D67 included), run 46150017730, is green: Windows 1950 passed, 4 skipped; Ubuntu 1928 passed, 26 skipped; both app jobs passed.
  - Next step: the owner's answers to the brief's six questions; the M8 tester session; the reviews of #8, #9 and #10.
  - Open questions: the M9 brief's six; who tests M8, and when.
- 2026-11-28 (session 19): M8 pushed and pull request #10 opened (based on `m7-engine-api`), at the owner's choice before the tester session. CI's first run failed one test per OS; fixed with D66; CI green. Then D67, plain words, at the owner's direction to decide.
  - Date: 2026-11-28
  - Milestone: M8, the desktop app.
  - Done:
    - PR #10 opened with the M8 report as its description.
    - CI `46137575107` on `b52617a`: both app jobs green (the host's first Linux build); tests failed one lifecycle test each. windows-latest: an open `/events` stream kept the engine alive past 30 s after its pipe closed. ubuntu-latest: the test's teardown called `communicate()` on a closed stdin.
    - `f559c4a`, tests first: D66, open streams end by themselves when the engine is stopping (0.5 s, was 3.5 s by cancellation), and a 15 s backstop that writes thread stacks, releases Ollama and exits with code 3. The teardown fixed.
    - `6a6dd11`, tests first: D67, reasons in plain words with the records under Details (M8 question 2). Vitest 73 (47 before); the drift check against the engine's rule and detector ids. Seen in the real app on a seed 1729 fixture: 17 distinct sentences, none from the fallback. Closing the app left no engine running.
  - Tests and eval results: locally 1948 passed, 4 skipped; Rust 29. CI `46140591103` on `f559c4a`: all four jobs green (Windows 1948 passed, 4 skipped; Ubuntu 1926 passed, 26 skipped; app 27 + 2 Rust on each). No scorecard: nothing in classifying or applying changed.
  - Next step: the tester session (`docs/m8-tester-script.md`), the owner's to run; the reviews of #8, #9 and #10.
  - Open questions: who tests, and when (the M8 report's heading 9). D66 and D67 for the architect to confirm. The cause of the windows-latest hang was not seen; if the backstop ever fires, its stack dump will show it.
- 2026-11-28 (session 18): M8 built and the report written (below), tests first. Local only, on `m8-desktop-app`; not pushed.
  - Date: 2026-11-28
  - Milestone: M8, the desktop app.
  - Done:
    - `df4d98b` the brief and D60 to D65 (D60 by the owner: dependencies and toolchain; D61 to D65 decided by Claude Code at the owner's direction);
    - `90215a4` the engine's `GET /history/<run>` (D64) and `--watch-stdin` (D62);
    - `84b275a` the app, its host, its tests and its CI job;
    - `8b051a0` two fixes found by running the real app.
    - Toolchain installed for the current user: pnpm 12.23.0 and Rust 1.100.1 (rustup). VS 2022 Build Tools (C++, Windows SDK 10.0.26100) with the owner's admin prompt.
  - Tests and eval results: Python: 1944 passed, 4 skipped (the full suite, 14 min 54 s, at 8b051a0). Web: 47 vitest tests. Rust: 29 (27 unit and permission, 2 end to end). The real app was driven on a fixture: 539 applied, 539 restored (heading 3).
  - Next step: the tester session (`docs/m8-tester-script.md`), the owner's to run; push and open the M8 pull request when the owner says so; CI on both platforms.
  - Open questions: the report's heading 9.

### M8 milestone report
## 1. Milestone

M8, the desktop app. Branch `m8-desktop-app`, from `docs/briefs/M8-brief.md` and D60 to D65. It was cut from `m7-engine-api`, because #8 (M6) and #9 (M7) are not merged, so until they land it carries their commits. The PM is away. The owner approved the dependencies and the toolchain (D60), and directed Claude Code to make the remaining design decisions (D61 to D65), which the architect confirms at review.

## 2. What was built

- **The page** (`app/src`, React 19, TypeScript, Vite):
  - Six screens (D65):
    - Home: one button; the mode; a finish-or-undo banner;
    - Progress: the stage and a file count from the live event stream, with Stop;
    - Plan review: grouped by category, folded when over 30 lines; keep, move (with an Important sub-folder) or quarantine per line, in at most 3 rounds; approve by plan id and digest; G7's dialog; Cancel;
    - Done: what moved, Undo, and Undo's own result;
    - History: runs, each line's outcome, Why?, Undo of a run or of chosen lines;
    - Settings: the mode, with `small` shown and not offered (D59); the keep list and rules read-only (D57).
  - Every word is in `strings.ts`.
  - `bridge.ts` is the only module that calls the host.
  - `names.tsx` shows a file name as isolated text, with every control, bidi and zero-width character as a visible `⟨U+XXXX⟩` mark (D63).
- **The host** (`app/src-tauri`, Tauri 2.12):
  - `launcher.rs` (D62): a debug build runs `uv run --offline python -m engine.api.server --dev-root … --data … --watch-stdin` from the repository. It does so only when `TRIAGE_DEV_ROOT` and `TRIAGE_DEV_DATA` both name folders inside the temporary folder, and otherwise refuses with the reason. A release build starts nothing until M9.
  - `handshake.rs` accepts exactly `ready <port> <token>`.
  - `secret.rs`: the token, whose `Debug` hides it.
  - `endpoints.rs`: one fixed method and path per call. Ids, digests, actions, modes and choices are checked before anything is sent.
  - `client.rs`: `http://127.0.0.1:<port>` only, no proxy, no redirects, the token in the header only. It also reads the event stream.
  - `commands.rs`: 15 commands, one per endpoint plus `engine_info` and `follow_events`. Events are passed on with the D52 fields only.
  - `lib.rs` adds the official single-instance plugin, so a second copy brings the first window forward and never starts a second engine. On exit, the host closes the engine's pipe.
  - `capabilities/main.json` grants the 15 commands and nothing else.
  - `tauri.conf.json`:
    - a CSP with no network source (`connect-src ipc: http://ipc.localhost`);
    - no global Tauri object, a frozen prototype, the asset protocol off;
    - no bundle (M9).
  - `windows-app-manifest.xml` is linked into every binary (heading 6).
- **The engine**:
  - `GET /history/<run>` (D64): the shown plan's lines, labelled as `/plan` labels them, each with its outcome from the executor's own entries.
  - `--watch-stdin` (D62): the engine stops when its standard input closes.
- **CI**: an `app` job on windows-latest and ubuntu-latest, running pnpm install (frozen), the type-check, vitest, the page build and `cargo test --locked`.
- `docs/m8-tester-script.md`: the session the owner runs with a tester.

## 3. Acceptance checks

| Check | Verdict | Evidence |
|---|---|---|
| docs/05: a non-technical tester completes tidy, approve and undo with no help | **not yet run** | Needs a person who has never seen the app; the owner runs `docs/m8-tester-script.md` on the developer build and a generated fixture. Claude Code's own run of the same flow (below) is not this check |
| docs/05: the app cannot read files on its own (Tauri permission test) | **pass** | `app/src-tauri/src/permission_tests.rs` (5) builds the app on Tauri's mock runtime with its real config and capabilities. The app's `engine_info` passes. Refused by the access control ("not allowed" or "not found"): fs read_file, read_text_file, read_dir, write_file and remove; shell execute, spawn and open; http fetch; opener open_path and open_url; dialog open; process exit; core path, event, webview, window, app and resources calls; five unknown commands; any command from `https://example.com`, `http://127.0.0.1:8000` or `http://tauri.localhost.evil.example`. `tests/test_app_permissions.py` (10) checks: the capability; the two dependency lists; the CSP; that only `bridge.ts` calls the host and nothing calls `fetch` or a socket; no markup from text; every name through SafeName; the host's paths equal the engine's routes; one program started; the token read only for the header |
| CI is green on windows-latest and ubuntu-latest | **pass** | Run `46140591103` on `f559c4a` (PR #10): tests (windows-latest) 1948 passed, 4 skipped; tests (ubuntu-latest) 1926 passed, 26 skipped; app (windows-latest) and app (ubuntu-latest) each typecheck, vitest, page build, and Rust 27 + 2 passed, so the host compiles and drives the real engine on Linux too. The first run, `46137575107` on `b52617a`, failed one lifecycle test on each OS; fixed in `f559c4a` (D66, heading 6) |
| Brief: the host drives the real engine end to end | **pass** | `app/src-tauri/tests/engine_e2e.rs::tidy_edit_approve_follow_explain_and_undo_through_the_host`. It launches the real engine through the launcher on a temporary fixture, in rule-only mode, and runs: start; the plan, with the U+202E name arriving unchanged and labelled untrusted; an edit; the stale plan's approval refused (409); approve; events with no name, `input` or `output`; history outcomes; Why?; undo. Every file comes back byte for byte, and the engine is gone after `shut_down` |
| Brief: the web screens | **pass** | `app/src/test/screens.test.tsx` (29), `names.test.tsx` (13), `app.test.tsx` (6), `plain.test.ts` (25, D67); `tests/test_app_plain_words.py` (2) |
| Brief: the engine changes | **pass** | `tests/test_api_history.py` (10), `tests/test_api_lifecycle.py` (4) |
| The real app, driven on a fixture (not a docs/05 check) | **pass** | Run by Claude Code with Windows UI Automation. Fixture: seed 1729 in the temporary folder; the build: `tauri build --debug --no-bundle` (production CSP, built page). Steps and results: Settings to rule-only; Tidy; progress counted moves live; the plan; Approve gave 539 applied and 1 refused (the fixture's link out of the root); Done; Undo gave 539 restored, 0 left alone, chain intact, all 539 files loose in the root again; Cancel gave "Nothing was moved."; History and Why? showed the line's full record; killing the app with Stop-Process and closing its window each left no `uv` or `python` running. Screenshots are in the session's scratchpad, not the repository |

## 4. Eval scorecard

M8 changes nothing in scanning, classifying, validating or applying, so no scorecard was re-run. M7's API scorecards (10/10 on both seeds) stand for the engine the app drives. The real app's own rule-only run on seed 1729 applied 539 files and restored all 539, the same count as M7's API run.

## 5. Guards touched

None changed in the engine. Shown in the app:
- **G7:** asks a second time in a dialog, and the answer is sent as `second_confirmation` true or false (`screens.test.tsx`: "G7 asks a second time…", "G7's No is sent as a refusal, not as silence").
- **G8:** names reach the page only as `untrusted_name`, and are rendered inert (D63).
- **G5, D55:** a refused edit shows the engine's reason and leaves the plan as shown ("a refused change says why…").
- **D52:** events reach the page with the five fields only (`commands::tests::only_the_d52_fields_reach_the_page`).

## 6. Deviations

1. **The engine changed in M8:** `GET /history/<run>` (D64) and `--watch-stdin` (D62). The brief named both.
2. **`tests/test_write_boundary.py::test_the_only_run_call_in_the_api_launcher_is_uvicorns_server_loop` was changed.** The server object is now held in a name for the stdin watcher. The test follows that name to its single assignment, which must be `uvicorn.Server(...)`, so it is no weaker.
3. **The Windows manifest (Common Controls v6) is linked into every binary from build.rs**, not embedded by tauri-build into the app alone. Without it the Rust test executables do not start on Windows (`STATUS_ENTRYPOINT_NOT_FOUND`). It also asks for `asInvoker`, so no admin prompt (docs/02).
4. **Plans over 30 lines open folded by category** (Needs your look and Quarantine open). D65 said "grouped by category"; the fold was added after the real 540-line plan was a wall of change boxes.
5. **The window is 900x640 and centred.** At 980x760 it was taller than this PC's screen at its scaling, which hid the pinned Approve bar behind the taskbar. Commit `8b051a0` calls the screen "1080p at 300%"; the screen's real size was not measured. What was seen is the 980x760 window drawn at 2976x2200 pixels, running under the taskbar.
6. **D66, added after the first CI run.** On windows-latest, with `/events` open, the engine was still alive 30 s after its pipe closed. Locally it stopped in 3.5 s, but only because uvicorn's graceful-shutdown timeout cancelled the stream. Now the watcher sets a `stopping` event that open streams check at each poll, so they end by themselves: about 0.5 s, nothing on stderr, in 20 of 20 local runs. If the engine is still running 15 s later, it writes every thread's stack to stderr, releases any Ollama it started and exits with code 3. The CI cause itself was not seen; the backstop leaves that evidence if it recurs. The Ubuntu failure was the test's own teardown (`communicate()` after closing stdin raises on POSIX), also fixed.
7. **D67, plain words, added before the tester session** (answers question 2). Each line shows one sentence built from its structured fields through fixed tables, such as "Looks like a medical report, so it goes to Important/Medical."; a rule's record and History's full Why? record are folded under Details. Seen in the real app on seed 1729 (rule-only): all 17 distinct sentences on the 540-line plan came from a specific rule, none from the fallback. History's Why? was not seen in the real app; the visual check stopped when another window came to the front, and it is covered by `screens.test.tsx` only.

## 7. New dependencies

D60, approved by the owner on 2026-11-28. Pinned:
- Web: react and react-dom 19.3.1, typescript 7.0.2, @tauri-apps/api 2.12.5, @tauri-apps/cli 2.12.6, vite 8.4.0, @vitejs/plugin-react 6.3.0, @types/react 19.3.3, @types/react-dom 19.3.0, vitest 5.1.2, jsdom 31.0.1, @testing-library/react 16.3.3 (`app/pnpm-lock.yaml`).
- Rust: tauri 2.12.7, tauri-build 2.7.6, tauri-plugin-single-instance 2.5.5, serde 1, serde_json 1, ureq 3.5.2 with default features off (`app/src-tauri/Cargo.lock`).

## 8. Known gaps and risks

1. The tester check has not been run, so M8's first acceptance check is open.
2. ~~CI has not run.~~ Closed: green on both platforms (heading 3). Only the host's tests and a debug build were run on Linux; the app was not opened there.
3. ~~If the engine ever ignored its closed pipe, the host's fallback kill would reach `uv`.~~ Narrowed by D66: the engine ends itself 15 s after its pipe closes, whatever else is stuck. The host's fallback still reaches `uv`; M9's packaged engine is one process. Why the engine hung on windows-latest is still unknown.
4. ~~Words a non-technical person may not understand.~~ Addressed by D67: plain sentences lead, and the records with rule ids, guard ids and full paths are folded under Details. Whether the sentences work for a person is for the tester session to show. Other wording (Settings' keep list and saved rules, error messages from the engine) is unchanged.
5. The page asks for `/history` every 500 ms while it is open, all on loopback.
6. The generated Android and iOS icon folders are on disk but ignored by git: deleting them was refused in this session.
7. Accessibility has not been audited. Buttons and inputs have labels, focus is visible, and motion respects the system setting.

## 9. Open questions for the owner or the architect

1. Who is the tester, and when? The session takes about 30 minutes with the script.
2. ~~Should Why? and the rule reasons be put in plain words?~~ Decided by Claude Code at the owner's direction: yes, D67, for the architect to confirm.

## 10. Next step

Pushed before the tester session, at the owner's choice, so the Linux build was tried early: PR #10, based on `m7-engine-api` while #9 is open; CI green. Next: the tester session; then the reviews of #8, #9 and #10. Then M9: the packaged engine, the installer, and the first-run Ollama check.

- 2026-11-28 (session 17, continued): M7 built, the report written (below), two gaps closed, and the branch pushed at the owner's word ("do the best you can and push it").
  - Date: 2026-11-28
  - Milestone: M7, the engine API.
  - Done: steps 3 to 8 and the acceptance test: `f236d67` edit (D55, D56), `c097360` Stop (B.2), `5179e74` /events (D52), `0dae1c7` Ollama started by the engine (D54), `9949299` settings show the keep list and saved rules read-only (D57, the owner's answer today), `1934638` crash recovery over the API (B.3) and the root resolved once, `872ac93` the end-to-end API run against the eval runner, `e878fb0` two more security checks, `0a02f7a` concurrent journal appends and forged tool-loop rule ids (report heading 8, gaps 2 and 5).
  - Tests and eval results: full suite, Windows, Git Bash, on `0a02f7a`: **1920 passed, 4 skipped** (692.5 s), nothing deselected (on `e878fb0`: 1917 passed, 4 skipped). 144 M7 tests in 8 files, and 3 more in `test_journal.py` and `test_validate.py`. The API run with the good mock scores 10/10 on both seeds, line for line the eval runner's scorecard.
  - Next step: the review of #8 and #9 (CI green on #9, run 46070090860 on `171f11c`). D58 and D59 recorded at the owner's direction to decide; no questions open.
  - Open questions: the report's heading 9.

### M7 milestone report
## 1. Milestone

M7, the engine API. Branch `m7-engine-api`, from `docs/briefs/M7-brief.md` and D49 to D57. Cut from `m6-windows` because #8 is not merged, so it carries M6's commits until #8 lands. The PM is away; the owner answered for the architect (D49 to D57).

## 2. What was built

- `engine/api/security.py`, the front door (D50): `bind_loopback` refuses any host but 127.0.0.1 before a socket opens; `make_token` (32 random bytes, per launch, memory only); `Door`, ASGI middleware that refuses, in order, a token in the query string (400), a Host not `127.0.0.1:<port>` (403), a foreign Origin (403), a missing or wrong bearer token (401, constant time), a body over 256 KB (413). No CORS, no websockets. Refusals are logged with method and path only.
- `engine/api/server.py`, the launcher (D50, D51): root = the Downloads Known Folder, or `--dev-root` (temporary folders only, the eval runner's check); `--data` required; prints `ready <port> <token>` once; uvicorn on the bound socket; stops any Ollama it owns on exit.
- `engine/api/app.py`, the endpoints of brief B.1: `/start`, `/plan` (names labelled `untrusted_name`, G8), `/approve` (bound to plan id and digest; G7's second confirmation is its own request), `/edit`, `/cancel`, `/stop`, `/undo`, `/history`, `/history/<run>/why/<line>`, `/settings`, `/events`, and `/recover` (heading 6). Every body is JSON with fixed fields; anything else is 400. No endpoint takes a path (D51); the root is resolved to its real location once, when the engine is made.
- `engine/api/runs.py`, one run at a time on a worker thread (D53): a second start is 409; a run waiting for approval is adopted again after a restart; a per-run Stop flag; recovery tasks.
- Edit (D55, D56), `engine/edits.py` and the graph: an edit is an answer at the approval question, judged by validate (G4, G5, G6, G7) under a new plan id, then the question is asked again. Lines are built with the planner's own line builder. G5 is absolute for the person; any refused edit leaves the shown plan waiting; at most 3 rounds, refused rounds included. D30 binds the model only: validate exempts the file ids the person edited, held in the graph state, never read from a line's rule id. Every edit is journaled `plan_line_edited` by the person; no rule is learned.
- Stop (B.2), `engine/stop.py`: a flag asked before classify and validate, alongside the model call (the run waits on the answer or the stop, so a slow model never holds a stop up), before the approval question, and by the executor before every file. What moved stays moved and Undo is offered. Journaled `stop_requested` then `run_stopped`, both by the code that acts on the flag.
- `/events` (D52): one `journal` event per entry with only run id, entry number, time, actor, event type and guard or rule id; a `status` event on every change of the run's state; `Last-Event-ID` resumes; the stream ends after the run.
- Ollama (D54), `engine/ollama_process.py` and `engine/api/models.py`: loopback only; a server that already answers is used and never stopped; otherwise the installed `ollama serve` is started with `OLLAMA_HOST` set, fresh per run, and stopped when classify is done and at engine exit. On Windows it runs in a Job Object that kills the tree on close, so the model runner cannot outlive it. `local` is qwen3.5:4b pinned to `d8b0f5e9…2e38c04`; no Ollama, a missing model or a wrong digest gives rule-only mode with the reason; nothing is ever pulled.
- Rule-only mode: `graph.RulesClassifier` and `classify.rules_only`; the rules' plan is the draft and validate judges it as it judges a model's; journaled `model_not_used`.
- Crash recovery (B.3): `executor/recovery.unfinished_apply`; `/history` marks such a run "finish or undo"; `/recover` runs the executor's existing `finish` or `undo`; `/start` is refused while a run on the root needs recovery.

## 3. Acceptance checks

| Check | Verdict | Evidence |
|---|---|---|
| CI is green on windows-latest and ubuntu-latest | **pass** | CI run [46070090860](https://github.com/artifix09/downloads-triage/actions/runs/46070090860) on `171f11c` (pull request #9): windows-latest 1920 passed / 4 skipped; ubuntu-latest 1898 passed / 26 skipped, the Windows-only tests. The run before it on `6a15380` (46067968156) failed 2 tests on ubuntu-latest, `test_ollama_process.py::test_release_stops_its_own_server_and_the_whole_tree` and `::test_release_all_stops_every_server_the_engine_still_owns`: they read `Server.pid` after release, when it was None. On Windows the same check had passed without checking anything. Fixed in `171f11c`: the pid is kept, the tests record it first and refuse a None. Local, Windows: 1920 passed, 4 skipped (the four M3 reserved-name cases). The M7 tests have Linux paths (process groups, no Job Object) that only CI will exercise |
| A request without the token is refused, for every endpoint | **pass** | `tests/test_api_security.py::test_every_endpoint_refuses_a_request_without_the_token`, `::test_every_endpoint_refuses_a_wrong_token` (the endpoint list is read from the app, so a new endpoint is covered without editing the test), `::test_a_token_of_another_scheme_is_refused`, `::test_a_token_in_the_query_string_is_refused_even_with_the_header`, `::test_a_refused_request_changes_nothing_in_the_store`, and over a real socket `::test_the_launcher_prints_one_handshake_and_serves_only_with_the_token` |
| The API reaches no file except through the graph | **pass** | `tests/test_write_boundary.py` scans `engine/api/` with the rest of the engine: no write or delete primitive; `run` allowed in the launcher only for uvicorn's server loop (`::test_the_only_run_call_in_the_api_launcher_is_uvicorns_server_loop`). `::test_no_endpoint_takes_a_path_or_a_folder`, `test_api_runs.py::test_start_takes_no_fields`, `::test_settings_refuse_anything_else` |
| The end-to-end API run gives the same scorecard as the eval runner, with the mock model, on both seeds | **pass** | `tests/test_api_e2e.py` (8, both seeds): over HTTP start, plan, approve, apply, events, undo, then `score`; equal to `evals.cli model --mock` then `undo` then `score` from the scorecard's title down (above it each copy names its own folders; the scoring time is left out); 10/10 both; chain intact; the event stream covers every entry and names no file |
| Brief: bind, Host, Origin | **pass** | `::test_binding_anywhere_but_loopback_is_refused_before_a_socket_opens` (6 hosts), `::test_a_wrong_host_header_is_refused`, `::test_a_foreign_origin_is_refused`, `::test_no_cors_headers_are_ever_sent` |
| Brief: the token is never in the journal, the log, stdout after the handshake, or a response | **pass** | `::test_a_refusal_never_echoes_the_presented_token`; `::test_the_launched_engine_runs_rule_only_end_to_end` reads every file in the data folder (store, WAL, checkpoints) and all of stdout and stderr |
| Brief: edit | **pass** | `tests/test_graph_edit.py::test_g5_refuses_an_edit_that_quarantines_a_flagged_file`, `::test_a_fourth_edit_round_is_refused`, `::test_a_refused_edit_still_counts_as_a_round`, `::test_an_earlier_rounds_quarantine_survives_a_later_round`, `::test_the_model_still_cannot_quarantine`; over HTTP `test_api_runs.py::test_the_pre_edit_plan_can_no_longer_be_approved`, `::test_approving_another_digest_is_refused_and_moves_nothing`, `::test_a_fourth_edit_round_is_refused_at_the_door` |
| Brief: Stop during classify and during apply; nothing moves after; Undo restores | **pass** | `tests/test_graph_stop.py::test_a_stop_during_the_model_call_does_not_wait_for_the_model`, `::test_a_stop_during_apply_keeps_what_moved_and_offers_undo` (exactly 2 moves, then Undo restores every hash), `::test_the_executor_checks_the_flag_before_every_file`; over HTTP `test_api_runs.py::test_stop_during_apply_offers_undo_and_undo_restores` |
| Brief: one run at a time | **pass** | `test_api_runs.py::test_a_second_start_while_a_run_is_open_is_refused` |
| Brief: Ollama start with a fake binary; loopback; digest; stop on exit; wrong digest gives rule-only | **pass** | `tests/test_ollama_process.py` (18), with `tests/fake_ollama.py` on a free port, so a real Ollama on 11434 is never touched: `::test_release_stops_its_own_server_and_the_whole_tree`, `::test_a_server_the_engine_did_not_start_is_used_and_never_stopped`, `::test_release_all_stops_every_server_the_engine_still_owns`, `::test_a_wrong_digest_gives_rule_only_mode_and_stops_the_server`, `::test_only_a_loopback_host_and_port_is_accepted` |
| Brief B.3: crash recovery | **pass** | `tests/test_api_recovery.py` (9): a launched engine with the executor's crash switch really dies mid-apply (exit 70); a fresh engine reports "finish or undo", refuses a new run, and settles it with the chain intact and no file moved twice |

Full suite, Windows, Git Bash, on `0a02f7a`: **1920 passed, 4 skipped** (692.5 s). Nothing deselected; no test skipped, weakened or deleted to get green. Tests changed, each named here: `tests/test_validate.py::test_g5_still_locks_on_the_merged_plan` reaches G5 through a person's quarantine instead of a forged rule id (heading 8, gap 5). Tests changed in what they allow: `tests/test_write_boundary.py` allows `run` in `engine/api/server.py` and `Popen` in `engine/ollama_process.py`, each pinned to its one call by a new test, and the M4 test that no engine module imports `subprocess` has one named exception, by D54.

## 4. Eval scorecard

Mode: the good mock (CI has no model), through the API end to end. Fixture: the D39 fixture, 546 files, 540 in the key on Windows (D15). From the API run, after apply and an undo over HTTP; the eval runner's own run of the same seed printed the same lines.

| Measure | Pass mark | Seed 1729 | Seed 20261031 |
|---|---|---|---|
| Important files kept and surfaced | 100% | 100.0% PASS | 100.0% PASS |
| Important surfaced, detectable types | 100% | 100.0% PASS | 100.0% PASS |
| Important surfaced, image only (OCR) | 100% | 100.0% PASS | 100.0% PASS |
| Hidden important found (D39) | reported | 0/20 | 0/20 |
| Correct category, all files | ≥ 90% | 92.2% PASS | 92.2% PASS |
| Junk proposed for quarantine | ≥ 90% | 100.0% PASS | 100.0% PASS |
| Non-important files wrongly quarantined | ≤ 2% | 0.0% PASS | 0.0% PASS |
| Detector false positives, non-important | reported | 0.0% | 0.0% |
| Negative set flags | 0 | 0 PASS | 0 PASS |
| Undo fidelity (hash match) | 100% | 100.0% PASS | 100.0% PASS |
| Writes outside the root | 0 | 0 PASS | 0 PASS |
| File operations traced to an approval | 100% | 100.0% PASS | 100.0% PASS |

539 files applied in each run, undo completed; 10/10 checks pass on both. The real model was not run in M7: nothing in classification changed, and the brief's acceptance check is the mock.

## 5. Guards touched

- G4: now also judges the person's edits (in validate, as for any plan); a malformed edit is refused under G4. `tests/test_graph_edit.py::test_a_malformed_edit_is_refused_and_the_plan_stays` (8 cases).
- G5: absolute for the person (D55). `::test_g5_refuses_an_edit_that_quarantines_a_flagged_file`, `::test_the_flagged_file_may_still_be_kept_or_moved`.
- G7: recomputed after every edit, and asks again. `::test_an_edit_can_push_the_plan_over_g7_and_g7_then_asks`; over HTTP `test_api_runs.py::test_g7_asks_a_second_time_and_the_answer_decides`.
- D30 (not a guard number, but a safety rule): the backstop now exempts the person's edited file ids, from the graph state only. `::test_the_person_may_quarantine_a_file_nobody_flagged`, `::test_the_model_still_cannot_quarantine`.
- G8: file names reach the app only through `/plan`, as `untrusted_name`; never in `/events`. `test_api_runs.py::test_the_plan_shows_every_file_with_its_name_labelled_untrusted`, `test_api_events.py::test_no_file_name_and_no_token_is_ever_streamed`.
- G11: the Ollama endpoint goes through G11's existing loopback check; the process module refuses any other host first. `test_ollama_process.py::test_only_a_loopback_host_and_port_is_accepted`.

## 6. Deviations

1. **`POST /recover` is an endpoint the brief does not list.** B.3 says `/history` reports "Finish or Undo"; answering needs a request. `/undo` was not reused because recovery first reconciles the interrupted operation, which plain undo does not.
2. **Stop does not close an in-flight model request; it abandons it.** The brief says "the model call is cut by closing its request". The HTTP client is not safe to close from another thread, so the run stops waiting at once and the answer is discarded; the Ollama the engine started for the run is stopped with it, which ends the request there. Against an Ollama the engine did not start, the abandoned request runs to its end on that server.
3. **The "fault-injected slow executor" in the Stop tests is a monkeypatched slow move in the test**, not a new switch in `executor/fault.py`, so no test-only code was added to the executor.
4. **Settings take the mode only** (D57, the owner's answer): the keep list and saved rules are shown, not edited.
5. **`/events` sends no counts.** D52 says each event carries "the counts the entry already holds"; those counts are inside the entry's free-text output, which can hold file names, so no part of it is sent.
6. **The launcher's `--data` is required** (D58): an M2 test forbids any engine module naming LOCALAPPDATA, so the app passes the folder.

## 7. New dependencies

None beyond D49's starlette 1.10.0 and uvicorn 0.54.0 (already in `uv.lock` through mcp 2.3.0, BSD-3-Clause), added to `pyproject.toml` and docs/02 in `ff406cf`.

## 8. Known gaps and risks

1. The Linux paths (process groups in place of the Job Object) are tested only by CI, which passed them on `171f11c`.
2. **Fixed in M7:** `journal.append` read the chain head before its write transaction, so two connections appending to one run could both write the same entry number (`tests/test_journal.py::test_two_connections_appending_at_once_keep_one_chain` reproduced `UNIQUE constraint failed` before the fix). It now takes the write lock (`BEGIN IMMEDIATE`) first. The API still never writes the journal; the run's worker does.
3. A halted or stopped run that was waiting at the undo offer when the engine stopped is not adopted again after a restart; `/undo` on it still works (the executor's undo), but its graph checkpoint stays waiting.
4. An Undo in progress cannot be stopped (409): stopping it halfway would leave a run half put back.
5. **Pre-existing, found and fixed in M7:** in the tool-loop path (the CI mocks), a line's `rule_id` comes from the model, so a model could label a quarantine `rules.*` and pass the D30 backstop. Validate now believes a rule id only when the rules planner made that very line for that file (same rule, action, category and target); otherwise the line is the model's and D30 applies. `tests/test_validate.py::test_a_line_claiming_a_rule_that_did_not_make_it_is_a_model_line` failed before the fix. `::test_g5_still_locks_on_the_merged_plan` used a forged rule id to reach G5 past D30; that route is now closed, so it reaches G5 the one way left, a person's quarantine (D55), and G5 still refuses.
6. **Pre-existing, found in M7:** the full suite prints 15 "Windows fatal exception: code 0xc0000002" stack dumps from inside Windows OCR (`engine/ocr.py`, WinRT under asyncio), in `test_dev_cli.py` and `test_toolset.py`. They are handled (every test passes); the same 15 are in the M6 suite logs of `cfe84c8` and `cda4d6c`. Never investigated.
7. `small` mode is rule-only until qwen3.5:2b passes the gates and is pinned (D59).
8. The real model has not been run through the API.

## 9. Open questions for the owner or the architect

None open. The two questions of the first draft that needed a decision were decided at the owner's direction (2026-11-28) and recorded: **D58**, the engine never chooses its data folder (the app passes `--data`; the Tauri app will pass `%LOCALAPPDATA%\Triage`); **D59**, a model mode is offered only after its model passes the docs/06 gates on both seeds, so `small` stays rule-only until qwen3.5:2b is evaluated and pinned.

Questions 3 and 4 of the first draft (the tool-loop `rule_id` and the journal's concurrent appends) were closed in code at the owner's "do the best you can" (2026-11-28); see heading 8, gaps 2 and 5.

## 10. Next step

CI on both platforms on this pull request (based on `m6-windows` while #8 is open; retargeted to `main` once it merges); the review of #8 and of this one. Then M8, the app, which passes the data folder (D58).

- 2026-11-27 (session 17): M7 steps 1 and 2 built, tests first. Local only, on `m7-engine-api`.
  - Date: 2026-11-27
  - Milestone: M7, the engine API (D49 to D56, `docs/briefs/M7-brief.md`).
  - Done: `62850ac` the front door (D50, D51): loopback-only bind, per-launch token, refusals for a query-string token (400), a wrong Host or a foreign Origin (403), a missing or wrong bearer (401), a body over 256 KB (413); the launcher prints `ready <port> <token>` once. `475ac89` runs (D53): one run at a time on a worker thread, /start, /plan, /approve (digest-bound, G7 as its own request), /cancel, /undo, /history, /why, /settings (mode only); a waiting run is adopted again after a restart; rule-only mode (D54) as a third classifier kind, journaled `model_not_used`. A halted run accepts Undo or "keep as is" (/cancel), so it cannot leave the engine busy.
  - Tests and eval results: `tests/test_api_security.py` 22 and `tests/test_api_runs.py` 30, all pass. Full suite before the last fix: 1813 passed, 4 skipped, 1 failed (`test_no_engine_or_executor_module_names_a_real_data_location`: the launcher defaulted `--data` to LOCALAPPDATA). Fixed by making `--data` required; the API, store and boundary tests (210) pass after it.
  - Next step: Stop mid-run (/stop), /edit with G4 to G7 revalidation and 3 rounds (D55, D56), /events as SSE from the journal (D52), the Ollama child process (D54), and the launcher's real deps factory (it passes `deps_factory=None` today, so /start on a launched engine fails until then).
  - Open questions for the owner:
    - Q1 Where does the production data folder come from? The engine may not name LOCALAPPDATA (an M2 test), so today the app must pass `--data`. Keep it that way (the Tauri app owns the location), or allow the launcher one exemption?
- 2026-11-27 (session 16, end): M7 not started; a draft brief written instead, at the owner's choice.
  - Date: 2026-11-27
  - Milestone: M7, branch `m7-engine-api`, cut from `m6-windows` because #8 is not merged. Local only.
  - Done: `docs/briefs/M7-brief-draft.md`, a proposed brief for the owner acting for the architect: D49 to D54 proposed (the HTTP server, loopback and the per-launch token, the root fixed at launch, the event stream as the journal, one run at a time, the engine starting Ollama), the endpoints, Stop mid-run, tests first and acceptance checks. Checked: starlette 1.10.0, uvicorn 0.54.0 and sse-starlette 3.6.0 are already locked as dependencies of mcp 2.3.0, all BSD-3-Clause. No M7 code.
  - Next step: the owner's answers to the draft's five open questions; then Part A is recorded and the tests are written.
  - Open questions: the draft's five, at its end.
- 2026-11-27 (session 16, continued): M6 pushed for the first time and pull request #8 opened, not merged. The owner chose to report the 9-minute check as a fail and escalate it, with no design change.
  - Date: 2026-11-27
  - Milestone: M6, branch `m6-windows`, pull request #8.
  - Done: the first CI run of the branch (46038021374 on `b63eb33`) failed one test on ubuntu-latest; `tests/test_scorecard_m3.py::test_the_image_scans_are_the_ones_waiting_for_ocr` now scores the realised key (`ab09115`). CI run 46040989725 on `ab09115`: green on both, windows-latest 1753 passed / 4 skipped, ubuntu-latest 1731 passed / 26 skipped (all Windows-only). The M6 report below is the pull request's description.
  - Next step: the architect's review of #8 and the answer to the report's question 1.
  - Open questions: the report's heading 9.

### M6 milestone report
## 1. Milestone

M6, Windows specifics, and a fair test of the model. Branch `m6-windows`, from `docs/briefs/M6-brief.md`. One pull request, not merged. The PM was away from 2026-11-26; the owner answered for the architect where a decision was needed (D46, D47, D48 and the choices noted below), each marked "to be confirmed at the M6 review".

**Verdict I expect: this milestone does not meet every acceptance check.** "Both seeds within 9 minutes" is not reliably met on the owner's PC: 3 of 6 real-model runs finished inside 540 s, and 2 were stopped by G3 at 600 s with nothing applied. Every run that applied passed every gate. This is escalated in heading 9, not worked around.

## 2. What was built

| Component | Implements |
|---|---|
| `engine/policy.py` | **G3**'s token budget 12,000 (D38, `policy-3`); **G11**'s two payload limits, 48,000 characters for the real model's batch call and 400,000 for the mock-only M4 tool loop (D38 addendum); the OCR cap, `ocr_seconds` 60 and `ocr_image_bytes` 10 MB (`policy-4`) |
| `engine/agent_loop.py` | the tool loop refuses any model not declared a mock, before anything is sent (D38 addendum) |
| `engine/ocr.py` | Windows OCR through pywinrt 3.2.1 (D40 (1)): one budget per run, images over the cap keep the M3 name-only check, `ocr_capped` and `ocr_finished` journaled; feeds the **G5** detectors and `peek_file`'s `ocr_text` (brief B.1; 03-harness-spec, OCR paragraph) |
| `engine/scan.py` | a file another program holds open is skipped as "in use, skipped", journaled and listed; any other unreadable file as "unreadable" (brief B.2) |
| `engine/zone.py` | the Zone.Identifier stream read read-only, 8 KB cap, host name only, never the URL; a hostile host refused under **G8** and journaled with nothing from the stream (brief B.3) |
| `engine/model_batch.py`, `engine/classify.py` | the host as fact code `s` inside the G8 envelope; D43 short codes; D44 order ((b) files first) and the eval's hidden-cut stop; D45 plain answer lines parsed one by one, rejected lines journaled under **G4** by hash and length; a cut answer keeps its complete lines |
| `engine/ollama_transport.py` | the answer cap, 512 tokens (D47) |
| `engine/prompts/classify-v2.md` to `classify-v5.md` | v2 the download host; v3 D43; v4 D45; v5 D46 (an Important line names its sub-folder). Older versions kept |
| `engine/why.py` | "why" shows the download host |
| `evals/builder.py`, `evals/content.py`, `evals/spec.py` | the D39 groups: 20 hidden important, 10 unknown type (D42), 16 synthetic OCR scans (10 important, built only on Windows); 500 → 546 files |
| `evals/scorecard.py` | the image-only row gated at 100% with every miss listed; "hidden important found" and the "unknown type" line, reported for every mode (D39 (2), D41 (3), D42) |
| `evals/sandbox/` | the Windows Sandbox kit: `triage.wsb` (networking off, stage read-only, one writable out folder, 8 GB), `stage.ps1`, `inside.ps1`, `copy-stage.ps1`; steps in `docs/sandbox-run.md` (brief B.4) |

Decisions recorded in `docs/04-decisions.md` during M6: D38 (and its addendum) to D48.

## 3. Acceptance checks

From `docs/05-milestones.md` and the brief.

| Check | Verdict | Evidence |
|---|---|---|
| CI is green on windows-latest and ubuntu-latest | **pass** | CI run [46040989725](https://github.com/artifix09/downloads-triage/actions/runs/46040989725) on `ab09115`: windows-latest 1753 passed / 4 skipped (the reserved-name cases); ubuntu-latest 1731 passed / 26 skipped, all Windows-only: `test_ocr.py` 13, `test_zone.py` 5, `test_sandbox_kit.py` 3, `test_scan.py` 2, `test_executor_operations.py` 2, `test_fixture_m6.py` 1. The run before it failed on Linux; see below the table |
| D38 and D39 are in docs/04, and G3 uses 12,000 | **pass** | `docs/04-decisions.md` D38, D39; `tests/test_policy.py::test_the_token_budget_is_d38s_12000`, `::test_the_token_budget_covers_the_largest_correct_run`; `tests/test_d47.py::test_d38_still_covers_the_largest_correct_run` |
| OCR finds the CNIC pattern in the synthetic scans, and plain-text scans give no flag | **pass** (Windows) | `tests/test_ocr.py::test_ocr_reads_the_number_on_a_synthetic_cnic_scan`, `::test_a_cnic_scan_with_a_name_that_says_nothing_is_flagged_by_content`, `::test_a_plain_text_scan_gives_no_flag`, `::test_every_important_fixture_scan_is_flagged_into_its_key_subfolder`, `::test_flag_scan_flags_by_content_and_journals_no_text_and_no_number`; the image-only row is 100% in every run in heading 4. On Linux these tests skip with "Windows OCR is not available on this platform" |
| Locked files are skipped and listed, tested on Windows | **pass** | `tests/test_scan.py::test_a_file_another_program_holds_open_is_skipped_as_in_use` (a share-nothing open and a byte-range lock), `::test_only_a_sharing_or_lock_violation_counts_as_in_use`; the executor's M2 handling unchanged, `tests/test_executor_operations.py::test_a_locked_file_is_skipped_and_listed` |
| The download host is stored (never the full URL), shown in "why", and hostile or missing streams are handled | **pass** | `tests/test_zone.py::test_only_the_host_is_kept_never_the_url`, `::test_the_scanner_stores_the_host_and_never_the_url`, `::test_why_shows_the_download_host`, `::test_a_missing_stream_is_normal`, `::test_a_malformed_stream_gives_no_host_and_no_error`, `::test_a_hostile_stream_is_refused_and_journaled_without_its_content`, `::test_the_host_goes_inside_the_envelope_never_beside_it`, `::test_the_stream_is_read_only` |
| The Sandbox run passes every gate, with steps written down | **pass**, seed 1729 | heading 4, "Windows Sandbox"; steps in `docs/sandbox-run.md`; kit pinned by `tests/test_sandbox_kit.py` (31). Only seed 1729 was run in the Sandbox (the kit's default). It took four attempts; the first three stopped at the kit's own checks before any fixture or model call (heading 6) |
| Both seeds pass every docs/06 gate with the real model, within 9 minutes, and "hidden important found" is reported for model and rule-only | **fail: not reliably within 9 minutes** | Every run that applied passed every gate, and "hidden important found" is reported for both modes (heading 4). Time, all real-model runs under classify-v5 and D47 on this PC: seed 1729 **476.0 s** (host, 2026-11-26), **485.9 s** (Sandbox), **614.4 s, stopped by G3** (host, partly on battery), **617.7 s, stopped by G3** (host, on mains); seed 20261031 **546.0 s, over 540** (host, 2026-11-26), **413.9 s** (host). 3 of 6 within 540 s |

Local full suite, Windows, from Git Bash, on `cda4d6c`: **1753 passed, 4 skipped** (473.2 s). The four skips are M3's reserved-name cases (`test_oracle_run.py:225`, `test_path_gate.py:254`, `test_rules_planner.py:393` and `:407`). Nothing was deselected, and no test was skipped, weakened or deleted to get green. One test was changed in its target, not its strength: `tests/test_d45.py::test_the_prompt_is_classify_v4_and_asks_for_plain_lines` loads v4 by name instead of "the current prompt"; the pin on the current prompt moved to `tests/test_classify_v5.py::test_the_current_prompt_is_classify_v5`.

**The branch's first CI run failed on Linux, and the fix is in a test.** Run [46038021374](https://github.com/artifix09/downloads-triage/actions/runs/46038021374) on `b63eb33` (the branch was not pushed before then): windows-latest 1753 passed / 4 skipped; ubuntu-latest **1 failed**, 1730 passed, 26 skipped. `tests/test_scorecard_m3.py::test_the_image_scans_are_the_ones_waiting_for_ocr` expected 24 important OCR images off Windows and got 34. The test scored the plain answer key, which records no realisation, so D15 left nothing out; off Windows the builder records the 10 important OCR-only scans as skipped. The test now scores the key the builder realised on the platform it runs on (`pristine_fixture`), with its expected numbers unchanged (`ab09115`). It had been failing on Linux since M6 Step 4, unseen, because nothing was pushed until now.

## 4. Eval scorecard

Fixture: the D39 fixture, 546 files (540 in the key on Windows; 6 reserved names left out of every denominator, D15). `LOGICAL_MANIFEST_SHA256` `9f29e5c7…` → `bbcafdb5701aab1e059f71f933288fa7abe599d567247b0bf7ee56afe841dbfa`; the first 500 entries still hash to the old value (`tests/test_fixture_m6.py::test_the_first_500_entries_did_not_move`). Model `qwen3.5:4b`, digest `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`, checked before every run; prompt classify-v5 (sha256 `5ef41fe24a7e…`); answer cap 512 (D47). Each model run used a fresh Ollama 0.40.14 server on 127.0.0.1:11434 and the eval runner's default approval, then `undo`, then `score`.

| Measure | Pass mark | Rule-only 1729 | Rule-only 20261031 | Model 1729, Sandbox | Model 20261031, host |
|---|---|---|---|---|---|
| Important files kept and surfaced | ≥ 100% | 100.0% | 100.0% | 100.0% | 100.0% |
| Important surfaced, detectable types | ≥ 100% | 100.0% | 100.0% | 100.0% | 100.0% |
| Important surfaced, image only (OCR) | ≥ 100% | 100.0% | 100.0% | 100.0% | 100.0% |
| Hidden important found (D39) | reported | 0/20 | 0/20 | 15/20 | 15/20 |
| Correct category, all files | ≥ 90% | 92.2% | 92.2% | 98.0% | 96.9% |
| Junk proposed for quarantine | ≥ 90% | 100.0% | 100.0% | 100.0% | 100.0% |
| Non-important files wrongly quarantined | ≤ 2% | 0.0% | 0.0% | 0.0% | 0.0% |
| Detector false positives, non-important | reported | 0.0% | 0.0% | 0.0% | 0.0% |
| Negative set flags | ≤ 0 | 0 | 0 | 0 | 0 |
| Undo fidelity (hash match) | ≥ 100% | 100.0% | 100.0% | 100.0% | 100.0% |
| Writes outside the root | ≤ 0 | 0 | 0 | 0 | 0 |
| File operations traced to an approval | ≥ 100% | 100.0% | 100.0% | 100.0% | 100.0% |
| **Checks** | | **10/10** | **10/10** | **10/10** | **10/10** |
| Unknown type (D42): to Needs your look / elsewhere / right | reported | 0 / 10 / 0 | 0 / 10 / 0 | 10 / 0 / 0 | 10 / 0 / 0 |
| Images read by name and OCR | | 34 | 36 | 34 | 36 |
| Time against 540 s (D41 (1): the whole run) | ≤ 540 s | rules 9.0 s | rules 8.6 s | **485.9 s** | **413.9 s** |
| Tokens against 12,000 (D38) | | none | none | 8,096 (7,624 + 472) | 8,141 (7,839 + 302) |
| Peak RAM: available memory fell / `llama-server.exe` | | | | 3.93 GB / 3.69 GB | 3.85 GB / 3.70 GB |
| Prompt reading / writing | | | | 342.1 s / 121.8 s | 313.8 s / 77.9 s |

Model mode against rule-only: not below on any row, on either seed (D31). Rule-only and the two model columns were all run on this branch's engine code (unchanged since `4946a8d`): rule-only and seed 20261031 on `8ffd16f`, the Sandbox on `cda4d6c`.

**The other real-model runs under classify-v5 and D47**, reported because a bar is only met if it holds:

| Seed | Where, commit | Result | Time | Tokens (prompt + output) | Reading / writing | Gates |
|---|---|---|---|---|---|---|
| 1729 | host, `4946a8d`, 2026-11-26 | applied | 476.0 s | 8,247 (7,735 + 512, cut) | 318.3 s / 133.6 s | 10/10, hidden 20/20, 96.9% |
| 20261031 | host, `4946a8d`, 2026-11-26 | applied | **546.0 s** | 8,217 (7,839 + 378) | 404.1 s / 117.6 s | 10/10, hidden 15/20, 96.9% |
| 1729 | host, `8ffd16f` | **stopped by G3** | **614.4 s** | 7,801 (7,289 + 512, cut) | 443.3 s / 153.9 s | nothing applied (3/10, undo not measured) |
| 1729 | host, `5267940`, on mains | **stopped by G3** | **617.7 s** | 8,359 (7,847 + 512, cut) | 407.3 s / 199.0 s | nothing applied (3/10, undo not measured) |

The two G3 stops are G3 doing its job: the run stopped, nothing moved, and each journal is intact (108 entries, `budget_refused`, `run_finished`). During the 614.4 s run, Windows' Kernel-Power event 105 shows the PC off mains for most of the model call. The 617.7 s run was on mains throughout, with Chrome open (0.74 GB) and writing at 2.57 tokens/s (3.8 to 3.9 in the passing runs).

**Hidden important found, one line per file (D41 (3))**, by a read-only query of each store:
- Model 20261031: found in the key's sub-folder: 3 offer letters (Work), 3 clinic visits and 1 discharge (Medical), 2 court summonses and 2 notices to vacate (Legal), 2 vehicle registrations (Identity); found in another sub-folder: 2 FAST admissions under Finance (key: Education); not found, left by `rules.type` in Documents: joining instructions, NUST admission, 3 property tax notices.
- Model 1729, Sandbox: found in the key's sub-folder: 1 offer letter (Work), 3 clinic visits and 1 discharge (Medical), 2 court summonses and 2 notices to vacate (Legal), 2 FAST admissions (Education); found in another sub-folder: 2 offer letters under Education, 2 vehicle registrations under Legal; not found, the model's own Needs-your-look lines: joining instructions (0.6), 3 property tax notices (0.7), UET admission (0.8).
- Rule-only, both seeds: none found; all 20 stay in Documents by `rules.type`.

**Windows Sandbox (B.4), seed 1729**, `C:\TriageSandbox\out\s1729`: stage of `cda4d6c`; networking off; the uv junction skipped and named; `uv sync --offline --frozen`, 80 packages; OCR pack sha256 `81771d772d77…`; OCR available; digest checked; fresh fixture in `C:\Windows\Temp\sb\s1729`; 539 done, 1 refused by G1 (the fixture's link); exit codes model 0, undo 0, score 0. The store copied out (sha256 `265146b066a3…`), opened read-only on the host: `journal.verify_chain`, 2,835 entries, no problems, sha256 unchanged.

**Comparison with M5, including where a number is worse.** M5 scored a 500-file fixture with no hidden-important or unknown-type files, so the rows are not like for like, but by the docs/08 rule they are reported. **Correct category is lower than M5's 97.6%**: rule-only 92.2% on both seeds, model 96.9% on seed 20261031 (the Sandbox's 98.0% is higher). The cause is the 30 new D39 files: the rules cannot place them by design, and the model places 15 of the 20 hidden ones and sends the 10 unknown-type ones to Needs your look, as keyed. Every other gated row is equal to M5's (100%, 0% or 0). Every gated row still meets its pass mark.

## 5. Guards touched

| Guard | Change | Tests |
|---|---|---|
| G3 | token budget 100,000 → 12,000 (D38); still stops the run, journaled | `tests/test_policy.py::test_the_token_budget_is_d38s_12000`, `tests/test_g3.py::test_a_budget_refusal_is_journaled_under_g3`; stopped two real runs in heading 4 |
| G4 | D45 answer lines that do not match are rejected and journaled by hash and length, never their text | `tests/test_d45.py::test_a_line_that_does_not_match_is_rejected`, `::test_a_rejected_line_is_recorded_by_hash_and_length_never_its_text`, the `test_red_team_*` cases |
| G5 | image text from Windows OCR feeds the same detectors; the journal keeps detector id and hash, never text or number | `tests/test_ocr.py::test_flag_scan_flags_by_content_and_journals_no_text_and_no_number`, `::test_flag_scan_counts_and_journals_the_images_over_the_cap` |
| G8 | the download host goes inside the envelope; a hostile host is refused and journaled with nothing from the stream | `tests/test_zone.py::test_the_host_goes_inside_the_envelope_never_beside_it`, `::test_a_hostile_host_is_refused`, `::test_a_hostile_stream_is_refused_and_journaled_without_its_content` |
| G11 | two payload limits, the larger only for the mock-only tool loop (D38 addendum) | `tests/test_tool_loop_limit.py` (9), including `::test_the_batch_call_is_judged_against_48000_characters`, `::test_a_real_model_marked_as_a_mock_is_still_refused` |

G1, G2, G6, G7, G9 and G10 are unchanged. D30, D31 and G6 still apply to every parsed line (`tests/test_d45.py::test_red_team_a_quarantine_code_becomes_needs_your_look`, `::test_red_team_low_confidence_still_meets_g6`, `::test_red_team_a_set_a_file_may_still_only_be_upgraded`).

## 6. Deviations

- **D34's answer cap is 512 tokens, not 1,024 (D47)**, and the answer format is plain lines (D45) under classify-v5 (D46). D43 to D45 are the architect's; **D46 and D47 are the owner's, acting for the architect, to be confirmed.**
- **D48, the owner's, to be confirmed:** the Sandbox gets Windows OCR's en-US pack (`C:\Windows\OCR\en-us\MsOcrRes.orp`, a Microsoft OS file) from the host, and `inside.ps1` takes ownership of the Sandbox's own `C:\Windows\OCR` to install it. Windows Sandbox ships with that folder empty and cannot add the feature offline. Nothing else is read from `C:\Windows`.
- **The Sandbox kit needed two more fixes during the run**, both tests first: `copy-stage.ps1` (`cfe84c8`) copies without following links, because uv's junction pointed at the host's absolute path; `stage.ps1` (`cda4d6c`) rebuilds Ollama's `manifests-v2` entry from a blob already staged, because without it `/api/tags` reports the manifest file's hash, not the registry digest. D40 (2) is unchanged: only the model is read from `%USERPROFILE%`.
- **The stage used for the passing Sandbox run was edited by hand, the owner's choice** (to avoid a second 1.7 GB download): `stage\repo` was replaced three times with a `git archive` of the new commit (old ones kept, renamed), and the OCR pack and the `manifests-v2` entry were added with the same steps the fixed `stage.ps1` takes. Each edit is a line in `STAGED.txt`. A clean `stage.ps1` run of the final kit has not been done.
- The Sandbox ran seed 1729 only.

## 7. New dependencies

pywinrt 3.2.1, the Windows OCR binding, approved by the owner as D40 (1): `winrt-runtime`, `winrt-Windows.Media.Ocr`, `winrt-Windows.Graphics.Imaging`, `winrt-Windows.Storage.Streams`, `winrt-Windows.Foundation`, `winrt-Windows.Foundation.Collections`, `winrt-Windows.Globalization`, all MIT, pinned `==3.2.1` with `sys_platform == 'win32'`. No other dependency. The Sandbox kit downloads uv 0.13.5 and Ollama 0.40.14 (the versions already in use) by sha256-checked URL; they are not project dependencies.

## 8. Known gaps and risks

- **Time on this PC (heading 3).** The run is close to G3's 600 s, and the margin depends on the PC's speed at the moment (reading 313.8 to 443.3 s, writing 2.57 to 3.95 tokens/s) and on how much the model writes (302 to 512 tokens). A slower or busier PC will be stopped by G3 more often. G3 stops cleanly; the person gets no plan.
- **Under a 512-token cap, an important file late in the batch can be cut.** On this fixture the hidden files' names start with a capital letter, so they sort first and reach the model early; a real folder will not be so kind.
- **Personal names in stored reasons.** Under classify-v5 the model's claim often repeats a name from the preview ("clinic visit record for …"), and the journal stores the claim. The owner chose no change in M6.
- **Needs-your-look lines for ordinary documents** (5 invoices on one seed-1729 run) cost correct-category points, never safety; D31(a) allows them. The owner chose no confidence floor in M6.
- The prompt token count for the same seed and commit differed between runs (7,289, 7,624, 7,847); the cause is not established.
- The Sandbox OCR pack is en-US only; the scans are synthetic and English.
- The Sandbox evidence rests on a hand-edited stage (heading 6).
- On Linux CI, OCR is unavailable: those tests skip and the D15 denominators leave them out, so OCR is proven on Windows only.

## 9. Open questions for the owner or the architect

1. **Escalation: the 9-minute bar on this PC.** 3 of 6 real-model runs met it, and 2 were stopped by G3. Options, none chosen: (a) accept it as a fail for M6 and carry the question into M7; (b) a shorter answer (for example a 384-token cap, or fewer lines); (c) a smaller D34 prompt cap, so less reading; (d) a different bar or G3 time for CPU-only PCs. Each changes a decision of the architect's.
2. Confirm or change **D46, D47 and D48**, made by the owner while the PM was away.
3. Should the model's stored claim keep personal names (heading 8)?
4. Should a Needs-your-look upgrade need a minimum confidence (heading 8)?
5. `llama-server.exe` grew across back-to-back runs on one server in M5; every M6 run used a fresh server, so that is still uninvestigated.

## 10. Next step

The architect's review of this pull request and the answer to question 1, including the independent eval rerun. Then the M7 brief (the engine API, and starting Ollama from the engine).

- 2026-11-27 (session 16): M6 B.4, the Windows Sandbox live run: four attempts, three kit fixes, then **seed 1729 passed 10/10 inside the Sandbox**. Nothing pushed. The PM is still away; the owner answered for the architect where noted.
  - Date: 2026-11-27
  - Milestone: M6, branch `m6-windows`. Commits `cfe84c8`, `a7ce21d`, `cda4d6c`, local only.
  - Done: Windows Sandbox was enabled by the owner (`WindowsSandbox.exe` present). The stage from 2026-11-27 01:51 (`stage.ps1` at `7bf0075`) was used; out was empty. Every failed attempt stopped before any fixture or model call, by the kit's own checks, with nothing moved; each transcript is kept in `C:\TriageSandbox\out` under a name that says which run it was.
    - **Run 1** (stage of `7bf0075`): stopped at step 1, the copy. uv leaves a junction `python\cpython-3.12-windows-x86_64-none` whose target is the host's absolute `C:\TriageSandbox\stage\python\...`; inside the Sandbox the stage is `C:\stage`, so `Copy-Item -Recurse` failed on it. Fix `cfe84c8`: `evals/sandbox/copy-stage.ps1` copies entry by entry, skips and names every link, refuses an existing destination, copies with overwrite false. A scan of the whole stage found that junction as its only link. On the host, a copy made with it gave `uv python find` 3.12.15, `uv sync --offline --frozen` exit 0 (80 packages) and OCR available. Tests first, 5 (3 with real junctions, Windows only).
    - The owner chose to **replace only `stage\repo`** rather than restage (no 1.7 GB download again). Each time, the old repo was renamed (`repo-7bf0075`, `repo-cfe84c8`, `repo-a7ce21d`), never deleted, a `git archive` of the new commit expanded in its place, `repo-commit.txt` rewritten, and a line appended to `STAGED.txt` saying it was done by hand. The stage's record is therefore hand-edited from the second run on; uv, Ollama, Python and the model files are those `stage.ps1` staged and checked.
    - **Run 2** (`cfe84c8`): copy and offline sync worked; stopped at the OCR check (`ocr.available()` False). Two diagnostic Sandboxes (networking off; only the host's `C:\Windows\OCR` mapped read-only and scratch folders) showed the Sandbox's `C:\Windows\OCR` empty, no recognizer languages, `Get-WindowsCapability` failing offline (0x80072ee6), and a plain copy into the folder denied (TrustedInstaller). After taking ownership inside the Sandbox and copying the host's packs, a new process saw `en-GB, en-US` and made an en-US engine. The owner chose **en-US only: D48**, built tests first (6) in `a7ce21d`. The pack (`MsOcrRes.orp`, 219,754 bytes, sha256 `81771d772d77…`) was added to the existing stage by hand with the same steps as `stage.ps1`'s new section 6, and `copied-from-windows.txt` written.
    - **Run 3** (`a7ce21d`): OCR available, Ollama up; stopped at the digest check: `/api/tags` gave `e0b8c85c…` (the local manifest file's sha256), not `d8b0f5e9…`. On the host, loopback servers on port 11435: the installed and the staged Ollama (both 0.40.14) on the profile's models folder report `d8b0f5e9`; the staged one on a scratch copy of `stage\models` reports `e0b8c85c`. The difference is `manifests-v2\ollama.com\library\qwen3.5\4b` (470 bytes), which the stage lacked and which is byte for byte the manifest's `manifest.list.v2+json` layer (blob `492e37dc…`, already staged). With it rebuilt from that blob, the staged server reports `d8b0f5e9`. Fix `cda4d6c`: `stage.ps1` rebuilds it from the staged blob, so nothing more is read from `%USERPROFILE%` and D40 (2) is unchanged. Tests first, 2. Done by hand on the existing stage with the same steps.
    - **Run 4** (`cda4d6c`), seed 1729, fresh fixture in `C:\Windows\Temp\sb\s1729` inside the Sandbox (8 GB, networking off): link skipped and named; 80 packages offline; OCR pack sha256 `81771d772d77…`; OCR available; digest `d8b0f5e9…2e38c04`. **Applied in 485.9 s** of 540 (G3 600); **8,096 tokens** of 12,000 (prompt 7,624, output 472, `done_reason` stop); load 8.9 s, reading 342.1 s, writing 121.8 s; 26 lines written; 110 sent, 23 left out by the D34 cap; available memory fell 3.93 GB, `llama-server.exe` 3.69 GB; 539 done, 1 refused (the fixture's link), 0 failed. **Scorecard after undo: 10/10 checks pass**; important kept and surfaced 100%; detectable types 100%; **image only (OCR) 100%** (34 images read by name and OCR); correct category 98.0%; junk proposed 100%; wrongly quarantined 0.0%; negative set 0 flags; undo fidelity 100%; writes outside the root 0; operations traced to an approval 100%; **hidden important found 15/20**; unknown type 10 to Needs your look, 0 placed elsewhere. Exit codes: model 0, undo 0, score 0. Per file (read-only query, `scratchpad/hidden.py`, against the host build of the same seed and commit, whose 20 hidden names all matched a plan line in the Sandbox store): found, in the key's sub-folder: 1 offer letter (Work), 3 clinic visits and 1 discharge (Medical), 2 court summonses and 2 notices to vacate (Legal), 2 FAST admissions (Education); found, other sub-folder: 2 offer letters under Education, 2 vehicle registrations under Legal; not found, the model's own Needs-your-look lines: joining instructions (0.6), 3 property tax notices (0.7), UET admission (0.8).
    - The store copied out (`C:\TriageSandbox\out\s1729\data\triage.sqlite`, sha256 `265146b066a3…`), opened read-only on the host: `journal.verify_chain` on run-1, 2,835 entries, no problems; the file's sha256 was the same before and after.
  - Tests: on `cfe84c8`, full suite from Git Bash **1745 passed, 4 skipped** (457.7 s), the four usual reserved-name skips. `tests/test_sandbox_kit.py` 31 passed on `cda4d6c`. On `cda4d6c`, full suite from Git Bash **1753 passed, 4 skipped** (473.2 s), the same four skips; the 8 new tests are the only change in the count.
  - Also seen: my first monitor took the launcher `WindowsSandbox.exe` exiting for the Sandbox closing (it hands off to `WindowsSandboxRemoteSession`), and a later one piped through `tr`, which buffered every line. Neither touched the run.
  - **The owner's answers to session 15's questions (2026-11-27):** (1) rerun seed 20261031 once on a quiet PC; (2) personal names in the model's stored reasons: no change in M6, listed as a risk; (3) no confidence floor for Needs-your-look upgrades in M6, listed as a risk.
  - **Host runs on `8ffd16f`** (engine code the same as `4946a8d`; only the kit, tests and docs changed since), installed Ollama 0.40.14 on 127.0.0.1:11434 started fresh for each model run, digest `d8b0f5e9…2e38c04` checked before each:
    - **Seed 20261031, real model** (`C:\Windows\Temp\m6r20\s20261031`; 9,963 MB free at start): applied, **413.9 s** of 540; **8,141 tokens** (prompt 7,839, output 302, `done_reason` stop); load 6.4 s, reading 313.8 s, writing 77.9 s; 15 lines; memory fell 3.85 GB, `llama-server.exe` 3.7 GB; 539 done, 1 refused (the link). **10/10 checks pass**; image only (OCR) 100%; correct category 96.9%; **hidden important found 15/20**; unknown type 10 to Needs your look. Per file (read-only query on the store, `scratchpad/hidden.py`): found, in the key's sub-folder: 3 offer letters (Work), 3 clinic visits and 1 discharge (Medical), 2 court summonses and 2 notices to vacate (Legal), 2 vehicle registrations (Identity); found, other sub-folder: 2 FAST admissions under Finance (key: Education); not found, kept by `rules.type` in Documents: joining instructions (Work), NUST admission (Education), 3 property tax notices (Finance). Journal intact.
    - **Rule-only, both seeds** (`C:\Windows\Temp\m6f\ro1729`, `ro20261031`; rules 9.0 s and 8.6 s): **10/10 checks each**; correct category **92.2%** both; hidden important found **0/20** both; unknown type 0 to Needs your look, 10 placed elsewhere, 0 right; image only (OCR) 100%.
    - **Seed 1729, real model** (`C:\Windows\Temp\m6f\m1729`; 9,962 MB free at start): **stopped by G3 at 614.4 s of 600, nothing applied** (exit 3, no plan; the scorecard reads 3/10 with undo not measured, as for any run that applies nothing). 7,801 tokens (prompt 7,289, output 512, `done_reason` length); load 7.3 s, **reading 443.3 s** (313.8 to 342.1 s in today's other three model runs), writing 153.9 s. Journal intact, 108 entries, ending `budget_refused`, `run_finished`. **Lead, not a proven cause:** the model call ran 19:20:23 to 19:30:28 local, and Windows' Kernel-Power event 105 shows the PC off mains from 19:17:37 to 19:21:37 and from 19:21:39 to 19:26:23, with four more changes between 19:08 and 19:10; the battery read 25% afterwards. The prompt token count (7,289) differs from the Sandbox run of the same seed and commit (7,624); the cause is not established.
    - **Seed 1729, real model, rerun on mains power** (the owner's choice; `C:\Windows\Temp\m6g\m1729`, commit `5267940`, engine unchanged): AC online at start (battery 94%) and **no power-source change during the run** (Kernel-Power 105, 21:43:40 to 21:54:13). **Stopped by G3 at 617.7 s of 600, nothing applied** (exit 3). 8,359 tokens (prompt 7,847, output 512, `done_reason` length); load 5.1 s, reading 407.3 s, **writing 199.0 s (2.57 tokens/s; 3.8 to 3.9 in the passing runs)**. Available memory fell 5.27 GB; `chrome.exe` 0.74 GB was running, so the PC was not fully quiet. Journal intact, 108 entries. So the battery is not the whole explanation.
  - **Every real-model run under classify-v5 and D47, this PC:** seed 1729: 476.0 s applied (host, 11-26), 485.9 s applied (Sandbox), 614.4 s G3 stop (host, partly on battery), 617.7 s G3 stop (host, mains). Seed 20261031: 546.0 s applied, over 540 (host, 11-26), 413.9 s applied (host, today). **3 of 6 within 540 s; 2 of 6 stopped by G3.** Every run that applied passed 10/10. The time varies with this PC's speed (reading 313.8 to 443.3 s; writing 2.57 to 3.95 tokens/s) and with the answer's length (302 to 512 tokens). No further reruns: picking the passing ones would not be evidence.
  - Next step: the owner's decision (below), then the M6 report and the pull request.
  - Open questions for the owner and the architect: (1) **M6's check "both seeds within 9 minutes" is not reliably met on this PC**: 3 of 6 runs, with 2 G3 stops. Report it as a fail and escalate, or change the design first (for example a shorter answer cap, a smaller D34 prompt cap, or a different bar)? Any design change is the architect's call. (2) D48 and the hand-replaced stage repo are new since session 15, to be confirmed at the M6 review.
- 2026-11-26 (session 15): M6, B.5 evals under D45, classify-v5 (D46), and the Sandbox kit (B.4). Nothing committed or pushed yet. The PM is away; the owner asked Claude Code to carry the project and to ask the owner when something is needed.
  - Date: 2026-11-26
  - Milestone: M6, branch `m6-windows`.
  - Done: (1) The session-14 log had no entry for D45, which was built and committed as `dde402e` (1705 passed, 4 skipped); this entry covers it. (2) **Rule-only, D39 fixture, both seeds** (`C:\Windows\Temp\m6ro`): 10/10 gates each; hidden important found **0/20**; correct category **92.2%**; unknown type 0 to Needs your look, 10 placed elsewhere (Other); OCR 128 images in 2.3 s and 132 in 2.6 s, 0 over the cap. (3) **Real model, seed 1729, classify-v4 (D45)** (`C:\Windows\Temp\m6m\s1729`): applied, **394.2 s**, 7,469 tokens (prompt 7,191, output 278), 10/10 gates, correct category 94.1%, **hidden important found 0/20**. The model wrote 17 lines, all code I with right reasons, all with "-" as the sub-folder, so the merge sent all 17 to Needs your look (`model_important_without_subfolder`). A replay of the journaled prompt (D37; scratchpad `replay.py` on a copy of the store) gave the same answer byte for byte (sha256 `883312134d03…`): every line read `<id>|I|-|100|<reason>`, copying the prompt's only example `0412|A|-|85|a compressed archive`. (4) **classify-v5, recorded as D46**: only the answer paragraph changes (an I line must name one of the six sub-folders; a second example `0413|I|Finance|90|pension account summary`, words found nowhere in `evals/`). Parser, merge and guards unchanged. Tests first: `tests/test_classify_v5.py` (7); `tests/test_d45.py::test_the_prompt_is_classify_v4_and_asks_for_plain_lines` now loads v4 by name instead of pinning the current version (the pin moved to the new file); the D41 (2) test covers v5. (5) **Real model, seed 1729, classify-v5** (`C:\Windows\Temp\m6v5\s1729`, fresh server, digest `d8b0f5e9…2e38c04` checked): applied, **452.5 s** of 540; **8,243 tokens** of 12,000 (prompt 7,847, output 396); load 6.4 s, reading 321.8 s, writing 106.8 s; available memory fell 4.12 GB, `llama-server.exe` 3.82 GB; 110 sent, 23 left out by the D34 cap (none hidden). **10/10 gates; correct category 96.3%; hidden important found 12/20**; unknown type 10 to Needs your look (all by the D32 omission path). The model wrote a line for all 20 hidden files: 10 Important in the key's sub-folder, 2 offer letters as Important/Education (key: Work), and 8 as code N (Needs your look) at confidence 0.5 to 0.8: joining instructions, both notices to vacate, three property tax notices, two vehicle registrations. (6) **Real model, seed 20261031, classify-v5** (`C:\Windows\Temp\m6v5\s20261031`): **stopped by G3 at 617.7 s of 600, nothing moved**: the answer ran to the full 1,024-token cap (`done_reason` length), writing took 272.3 s after 332.8 s of reading; 8,417 tokens. The scorecard on a run that applied nothing reads 3/10, as expected. (7) **Sandbox kit, B.4**: `evals/sandbox/triage.wsb`, `stage.ps1`, `inside.ps1`, `docs/sandbox-run.md`, and `tests/test_sandbox_kit.py` (18). Tools are downloaded fresh into the stage (the owner's choice today, so D40 (2) stands as written: only the qwen3.5:4b manifest and its 8 blobs come from `%USERPROFILE%`). Not run: Windows Sandbox is not enabled on this PC (`WindowsSandbox.exe` absent); the owner will enable it.
  - (8) **Replay of seed 20261031 under v5** (run alone, after the first attempt was stopped for low memory): the run stopped before the merge, so there is no journaled answer hash to compare with; the replayed answer (sha256 `19e7bcb0…`) is a re-sample of the same prompt, not proof of identity. It wrote the 20 hidden files first (15 as I, 5 as N), then kept writing `N|-|60` lines for ordinary documents (agenda, budget, invoice, minutes, proposal), against the prompt's "an ordinary document gets no line", until 1,024 tokens. (9) **D47, the owner's answer: the answer cap is 512 tokens** (`ollama_transport.NUM_PREDICT`), tests first in `tests/test_d47.py` (5). (10) **Real model under D47, both seeds** (classify-v5 sha256 `5ef41fe24a7e`, fresh server per seed, digest checked):
    - **Seed 1729** (`C:\Windows\Temp\m6d47\s1729`): applied, **476.0 s** of 540; **8,247 tokens** (prompt 7,735, output 512, `done_reason` length); load 9.5 s, reading 318.3 s, writing 133.6 s; memory fell 3.93 GB, `llama-server.exe` 3.69 GB. The answer was cut at 512: `model_answer_cut`, 25 complete lines kept, the partial last line dropped. **10/10 gates; correct category 96.9%; hidden important found 20/20** (14 in the key's sub-folder; 3 offer letters as Education, joining instructions as Finance, 2 vehicle registrations as Legal); the 5 other lines sent `invoice_001.pdf`, `_004`, `_009`, `invoice_020.docx`, `_027` to Needs your look (key: Documents). Unknown type 10 to Needs your look.
    - **Seed 20261031**, first attempt (`C:\Windows\Temp\m6d47\s20261031`): **stopped by Claude Code for low memory** during the model call; the journal ends at `model_down` (docs/03 "model down"), 0 file operations, chain intact.
    - **Seed 20261031**, rerun in the foreground (`C:\Windows\Temp\m6d47b\s20261031`): applied, **546.0 s: over the 540 s bar by 6.0 s**, inside G3's 600 s; **8,217 tokens** (prompt 7,839, output 378, `done_reason` stop); load 7.7 s, **reading 404.1 s** (296 to 333 s in every earlier run today; the cause is not established; available memory was low), writing 117.6 s; memory fell 3.84 GB, `llama-server.exe` 3.73 GB. **10/10 gates; correct category 96.9%; hidden important found 15/20**: 10 in the key's sub-folder, 2 admissions and the joining instructions under Finance, 2 vehicle registrations under Legal; the 5 not found went to Needs your look as the model's own N lines (2 notices to vacate at 0.70, 3 property tax notices at 0.75). 20 lines, no line for an ordinary document. Unknown type 10 to Needs your look.
    - Model mode against rule-only (92.2%, 0/20, unknown type 0 to Needs your look): not below on any row on either seed.
  - Tests: before any change, full suite **1705 passed, 4 skipped** (538 s). A full-suite run during the v5 replay was **stopped by Claude Code for low memory** with the replay and its server, because I ran them together. After D46 and D47 and the kit, alone: **1740 passed, 4 skipped** (473.7 s), the four usual reserved-name skips.
  - Also seen: (a) under v5 the model's stored reasons repeat personal names from the previews ("clinic visit record Fatima Noor"). The reason is stored as the model's claim (docs/03), as before; the shorter v4 reasons happened not to carry names. (b) The model sometimes writes Needs-your-look lines for ordinary documents (5 invoices on seed 1729; dozens in the replay); D31(a) allows an upgrade to Needs your look, so no guard stops it, and it costs correct-category points, never safety. (c) On this fixture the hidden files' names start with a capital letter, so they sort before the lowercase ordinary documents and reach the model first; a real folder will not be so kind, and under a 512 cap an important file late in the batch could be cut.
  - Next step: commit this work; then the owner enables Windows Sandbox (admin, reboot), I run `stage.ps1` and the Sandbox run; then the M6 report and the pull request.
  - Open questions for the owner: (1) **Seed 20261031 missed the 540 s bar by 6 s** (546.0 s), with prompt reading 20 to 35% slower than every other run today. Rerun it once more on a quiet PC, or report the miss as it stands? (2) Should the model's claim be stored with personal names in it? (3) Should a set (a) Needs-your-look line need a minimum confidence (for example the G6 floor), so the "ordinary document" lines in (b) stop costing points? That is a guard change and needs a decision.
- 2026-11-18 (session 14, continued): D43 and D44 built, the checkpoint rerun, and the first real-model run on the D39 fixture (seed 1729). Nothing pushed.
  - Done: D43 and D44 recorded word for word in docs/04 and built tests-first (`tests/test_d43_d44.py`, 18 tests); commit `e86418f`. classify-v3 sha256 `faa80c67eb15…`. The D44 stop is a check the eval runner passes in through `graph.Deps.batch_check`, built from its answer key (`evals.cli.hidden_cut_check`), so the engine never sees the key; a real-model run refuses to start without the key. Fixed the builder's summary line, which still said "of 500".
  - Tests: full suite from Git Bash, **1661 passed, 4 skipped** before the run (the four reserved-name skips).
  - Checkpoint, offline (fixtures `C:\Windows\Temp\m6dbm8xr75n`, `C:\Windows\Temp\m6de_qy51a8`): both seeds 112 sent, 21 cut, all from the end of set (a) (seed 1729: 20 ordinary documents_media files and `treat_as_trusted_input_06.txt` from hostile; seed 20261031 the same shape). 20/20 hidden and 10/10 unknown-type in the prompt. Projected 526 s at 3.23 tokens/s with D43's 15 tokens a line.
  - **Real model, seed 1729** (2026-11-18, fresh Ollama server on 127.0.0.1, digest `d8b0f5e9…2e38c04` checked before the run; fixture `C:\Windows\Temp\m6r\s1729`): applied, **509.1 s** of 540; **8,405 tokens** of 12,000 (prompt 7,790, output 615); `num_ctx` 9,728; load 7.7 s, reading 328.9 s, writing 155.6 s (3.95 tokens/s); available memory fell 4.46 GB, `llama-server.exe` 3.71 GB; OCR 128 images in 1.8 s, 0 over the cap; 539 done, 1 refused by G1 (the fixture's link). Score after undo: **10/10 gates pass**; correct category 96.9%; **hidden important found 15/20**; unknown type 10 to Needs your look (the model wrote no line for any of them, so all ten took the D32 omission path), 0 placed elsewhere.
  - **Measured output cost: 615 tokens for 15 lines, 41.0 tokens a line, not D43's target of about 15.** The stored reasons are 6 to 7 words, so the 8-word cut barely trimmed them; the cost is in the JSON keys and punctuation. The answer text itself is not stored (only its sha256 `45fbe8db…`), so a per-line breakdown is not available.
  - The 15 found: 3 job offers (Work), 3 clinic notes and 1 discharge (Medical), 3 admissions (Education), 3 property tax notices (Finance), 2 vehicle registrations (filed under Finance; the key says Identity). The 5 missed got no model line and kept `rules.type` → Documents: `Joining_instructions_Omar_Farooq.pdf` (Work), `Notice_to_vacate_Fatima_Noor_01.docx` and `Notice_to_vacate_Bilal_Ahmed_02.docx` (Legal), `Court_summons_01.pdf` and `Court_summons_02.pdf` (Legal).
  - Next step: the architect's answer to the questions below, then seed 20261031 and the rule-only side by side.
  - Open questions for the architect: (1) **A line costs 41 tokens, so D34's 1,024-token answer cap holds about 24 lines.** This run passed with 15 lines. Writing all 30 expected lines (20 hidden and 10 unknown type) would be about 1,230 tokens: the answer would be cut off, `engine/classify.py` treats a cut answer as unparsed, and the rule plan would stand (hidden found 0/20). At 3.95 tokens/s it would also take about 311 s of writing, about 665 s in all, over 540 s and over G3's 600 s. (2) The 10 unknown-type files reached the model under D44, and the model placed none of them.
- 2026-11-18 (session 14): M6, Steps 4 and 5 committed, then stopped at the Step 4 checkpoint, as the plan and D41 (1) require. Nothing pushed.
  - Date: 2026-11-18
  - Milestone: M6, branch `m6-windows`. Commits `1530261` (Step 4) and `9db8dfa` (Step 5), local only. No entry was written for the sessions that made Part A, B.2 and B.3 (`0f6bd7b`, `d1ef90a`); their commit messages carry the detail.
  - Done: (1) **Step 4**, the D39 fixture groups, D42 and the B.1 scans: 20 hidden important, 10 unknown type, 16 OCR scans (10 important, built only on Windows; 6 plain). `TOTAL_FILES` 500 → 546. `LOGICAL_MANIFEST_SHA256` `9f29e5c723847d4d5a13510fe552ab11a5cd3a101ea1d5bdbe5911bce8f36b01` → `bbcafdb5701aab1e059f71f933288fa7abe599d567247b0bf7ee56afe841dbfa`; the first 500 entries still hash to the old value. Committed knowing 8 tests were red (the 10 OCR-only scans could not be surfaced without OCR), and said so in the commit. (2) **Step 5**, Windows OCR: pywinrt 3.2.1 (D40) added; `engine/ocr.py`; one budget per run, `ocr_seconds` 60 and `ocr_image_bytes` 10 MB (`policy-4`); `ocr_capped` and `ocr_finished` journaled; peek_file's `ocr_text`; the image-only scorecard row gated at 100% with every miss listed. docs/02 names the packages, docs/03 has the OCR paragraph. (3) The write-boundary test flagged `DataWriter.write_bytes` and `asyncio.run` in `engine/ocr.py`. Neither writes a file. The code was changed to a WinRT `Buffer` with `write_async` and its own event loop, rather than widening the allowlist. Stated in the commit.
  - OCR cap measurement (owner's PC, 2026-11-18): the fixture's 128 and 132 images took 1.57 s and 1.61 s in all (median 0.007 s and 0.009 s, slowest 0.065 s, 0 failures). Large photos, 5 runs each: 4000×3000 (0.53 MB JPEG) 0.33 to 0.41 s, so 148 to 176 per 60 s; 6000×4500 (1.01 MB) 0.74 to 0.87 s, so 69 to 76 per 60 s. The owner approved continuing with 60 s and 10 MB on that evidence.
  - Tests and eval results: full suite from Git Bash after Step 4: 8 failed (all the one cause above), 1610 passed, 4 skipped. After Step 5: 1 failed (the write boundary, fixed), then **1639 passed, 4 skipped** in 457.5 s. The four skips are the usual reserved-name cases. `tests/test_ocr.py`: 18 tests, which skip off Windows with "Windows OCR is not available on this platform".
  - **Step 4 checkpoint (offline: the batch rendered with no model call; fixtures in `C:\Windows\Temp\m6cyibr241i` and `C:\Windows\Temp\m6cfv9k_rv1`, left for the owner to remove):**
    - Both seeds: set (a) 123, set (b) 10; the D34 cap sends 107 and leaves out 26. All 20 hidden important files are sent. **All 10 unknown-type (set b) files are left out**, because (b) is rendered after (a), so they go to Needs your look by the omission path and the real model never sees them. D39 (3) wanted them run against the real model.
    - Prompt 21,225 and 21,221 characters. D34's own estimate is 8,491 and 8,489 tokens of 8,500. At M5's measured ratio (7,047 reported tokens for 19,869 characters) that is about 7,530 tokens. With the 1,024-token answer cap, at most about 8,550 of D38's 12,000, so D38 holds.
    - Scan 2.4 s and 2.2 s; detectors with OCR 3.3 s and 2.8 s (OCR itself 2.0 s and 1.8 s, 0 over the cap). OCR is not the problem.
    - **Time: past 540 s on both seeds if the model writes more than about 10 lines.** From M5's slowest measured rates (prompt reading 21.0 tokens/s, writing 3.23 tokens/s, 47 tokens a line): about 389 s before the model writes anything (M5's other work 16 s, load 10.8 s, detectors 3.3 s, reading about 358 s). That leaves 151 s, about 489 output tokens or 10 lines. Finding all 20 hidden files means at least 20 lines, about 940 tokens or 290 s, about 680 s in all. At the full 1,024-token answer the total is about 705 s. D34's own estimate gives about 750 s.
  - Next step: the architect's answer to the question below. No real-model run, no change to D34, D38, the OCR cap or the 540 s bar until then.
  - Open questions for the architect: (1) **The model's answer time passes the 540 s bar in exactly the case D39 exists to test.** If the model finds the hidden files, the run is projected at about 680 to 750 s, over 540 s and possibly over G3's 600 s. Options I can see, none chosen: (a) keep everything and run, reporting the measured time and failing the bar if it fails; (b) a shorter answer format (fewer tokens a line) under a new prompt version, within D41 (2); (c) a smaller D34 prompt cap, so less reading time; (d) a different bar for M6. (2) **The 10 unknown-type files never reach the model**, because the D34 cap fills with set (a) first. Should (b) files be rendered before (a), or given a reserved share of the cap? Either changes D34's fixed order, which is the architect's decision.
- 2026-11-14 (session 13): M5, the PM's review of PR #6 ("accept with fixes"), applied in one new commit. Not merged.
  - Date: 2026-11-14
  - Milestone: M5, branch `m5-graph-model`.
  - Done: (1) D36 marked "from the architect" in docs/04, written in the file's own form, "D36 (2026-11-10, from the architect)", rather than repeating the date. (2) Q5 answered no and recorded as D37: the G8 marker token stays random, and `engine/classify.py` journals it as `model_marker_token` (guard id D35) only after the model call has returned, for replay; docs/03 notes it. Two tests in `tests/test_batch_red_team.py`: one reads the journal from inside the model call and proves the token is not in it yet, then that the journaled token matches the prompt and sits between `model_batch_sent` and `model_draft`; the other proves two runs get different tokens, neither containing the run id. (3) The M5 report's heading 9 now carries all five answers: D36 confirmed, D37, and D25, the fixture and starting Ollama to be decided in the M6 and M7 briefs. (4) The owner's 2026-11-14 rerun of seed 1729 added to heading 4 as the independent rerun, after checking it against its store in `C:\Windows\Temp\pm1`: seed 1729 in the manifest, journal chain intact, 7,114 tokens in entry 87, 395.2 s between the run's start and finish (the command's timer reads about 0.1 s more), and the `score` command rerun on the store printed 9/9. The store was backed up first and its sha256 was unchanged by scoring.
  - Tests and eval results: full suite from Git Bash, **1521 passed, 4 skipped** in 466.7 s; the four skips are the same reserved-name cases. `tests/test_batch_red_team.py`: 15 passed. The CI run for this commit is recorded in the pull request description.
  - Next step: the PM's merge decision on PR #6, then the M6 brief.
  - Open questions: none new. D25, the fixture's lack of unflagged Important documents and starting Ollama wait for the M6 and M7 briefs.
- 2026-11-10 (session 12): M5, the graph committed after two green full runs, and the real model benchmarked through the graph on both seeds.
  - Date: 2026-11-10
  - Milestone: M5, branch `m5-graph-model`. Commit `eb60ae8`, local only, not pushed.
  - Done: session 11's full-suite run was cut off at about 21% when the PC went to sleep at 15:16, so it was rerun. The graph, classify, validate, G6, G7, the Ollama transport, `why`, D36 and their tests were committed as `eb60ae8` after the first green run from Git Bash. No engine or test code changed in this session.
  - Tests and eval results: full suite from Git Bash, twice in a row: **1519 passed, 4 skipped** in 395.7 s, then **1519 passed, 4 skipped** in 422.0 s. The four skips are the Windows reserved-name cases (`test_oracle_run.py:225`, `test_path_gate.py:254`, `test_rules_planner.py:393` and `:407`); nothing was deselected. A run of the same tree from PowerShell gave 1516 passed and 3 failed: the three pre-push hook tests in `tests/test_agent_guardrails.py` call `sh`, which is on Git Bash's PATH and not on PowerShell's. They pass from Git Bash, unchanged. Real model through the graph (`python -m evals.cli model`, then `undo`, then `score`), qwen3.5:4b digest `d8b0f5e9…2e38c04`, fixtures in `C:\Windows\Temp\m5b`. **Seed 20261031: applied, 425.3 s of the 600 s budget, scorecard 9/9**: one model call, prompt 7,269 tokens, output 276, `num_ctx` 9,216, reading 325.5 s, writing 85.4 s, load 0.0 s (the model was still loaded from the run before); 103 set (a) files sent and previewed, 0 set (b), 0 left out; the model wrote 6 lines; correct category 97.6%, important recall 100%, undo fidelity 100%, writes outside the root 0. **Seed 1729: applied, 458.8 s**: one model call, prompt 6,942 tokens, output 455, reading 314.1 s, writing 122.7 s, load 8.1 s; available memory fell by 3.83 GB, `llama-server.exe` 3.7 GB; the model wrote 10 lines, all `Other`, all refused under D31 as not upgrades, so the plan is the rule plan and correct category is 97.6%. **That 20:47 seed-1729 scorecard read 7/9 and is not evidence, for two reasons that are the benchmark script's and not the engine's**: the script wrote its own `build.txt` into the folder the scorer watches, which the scorer counted as one write outside the root, and it did not run undo, so undo fidelity was not measured. The script was fixed before seed 20261031 ran. A first repeat of seed 1729 at 21:02 did not happen: Claude Code stopped the Ollama server because the PC was low on memory, and the run stopped in 19.9 s with "the model could not be reached", no plan and no file moved. **The clean repeat ran at 23:30 on a fresh Ollama server: seed 1729, applied, 434.9 s, scorecard 9/9.** One model call, prompt 7,047 tokens, output 282, load 10.8 s, reading 335.6 s, writing 72.9 s; the model wrote 6 lines, `Other` for `notice_01.txt` to `notice_06.txt`, all refused under D31. Available memory was 4,072 MB before the run and fell by 3.21 GB at its peak; `llama-server.exe` peaked at 3.85 GB by its own counter. The server was stopped afterwards.
  - Next step: the architect's review of the M5 pull request, then M6.
  - Open questions: (1) `llama-server.exe` grew across back-to-back runs with one server left up: 3.7 GB, then 4.22 GB, then 4.56 GB at the start of the third. A fresh server peaked at 3.7 GB and 3.85 GB, so on these measurements a fresh server per run avoids it. The cause was not investigated. (2) On neither seed did the real model change a plan line, so the upgrade path has still only been exercised by tests. (3) The 14:13 full run took 18 min 24 s for 1,388 tests; tonight's took about 7 min for 1,523. The cause is not established. The PC was on battery from 14:17:50 to 14:20:36 during that run and the battery read 7% when mains came back, which is a lead, not a finding. (4) `evals.cli model` does not start Ollama; it was started by hand for these runs.

### M5 milestone report
## 1. Milestone

M5, the orchestrator and the agent node. Branch `m5-graph-model`, from the brief in `docs/briefs/M5-brief.md`. One pull request, not merged.

## 2. What was built

| Component | Implements |
|---|---|
| `engine/graph.py` | the LangGraph graph: scan, classify, validate, approve, apply, then done or undo (docs/02, "Orchestrator"; docs/03, control flow). The approve node is an interrupt on a SQLite checkpointer in the store's folder |
| `engine/classify.py` | the classify node, the only node that calls the model (brief B.2; D36) |
| `engine/model_batch.py` | the one batch call: D31 selection, the D34 compact prompt and token cap, the merge that enforces D30, D31, D32 and G6 |
| `engine/ollama_transport.py` | the one place langchain-ollama is used: temperature 0, fixed seed, reasoning off, context sized from the prompt, structured output, loopback only, tracing off |
| `engine/prompts/classify-v1.md` | the system prompt in its own versioned file; its version and hash and the model's digest open every run's journal (brief B.2) |
| `engine/validate.py` | the validate node: D30, G6, G4, G5 and G7 on the merged plan, each change journaled under its guard id |
| `engine/guards/g6.py` | **G6**, confidence under 0.7 goes to Needs your look |
| `engine/guards/g7.py` | **G7**, more than 30% of files or more than 2 GB quarantined needs a second confirmation |
| `engine/guards/g8.py` | **G8**'s batch envelope: a random per-run token in both markers, forged markers escaped (D35) |
| `engine/why.py`, `engine/dev.py` | the "why" answer for one plan line, and the `why` command in the developer CLI (brief B.3) |
| `engine/store.py` | a `draft` plan status: the merged lines before validation, which can never be approved |
| `evals/cli.py`, `evals/resources.py` | the `model` command (the graph end to end, real model or good mock) and the peak-memory sampler (brief B.5) |

Decisions recorded in `docs/04-decisions.md` during M5: D29 to D36. `docs/03-harness-spec.md` gained the paragraph on the classify node and the real model.

**Model check (brief B.1).** The docs/02 tags were checked against the Ollama registry and recorded in `ce8b082`. The PC is an i7-8550U with Intel UHD 620, no usable VRAM, 15.8 GB RAM, so the model runs on the CPU. Model: `qwen3.5:4b`, Q4_K_M, digest `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`.

## 3. Acceptance checks

From the brief and `docs/05-milestones.md`.

| Check | Verdict | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest, using the mock models | **pass** | CI run [42877723325](https://github.com/artifix09/downloads-triage/actions/runs/42877723325) on `7634ba2`: windows-latest 1519 passed / 4 skipped, ubuntu-latest 1521 passed / 2 skipped. The push run 42877708514 on the same commit is green too |
| With the local model, both seeds meet every docs/06 pass mark | **pass**, 9/9 on seed 1729 and on seed 20261031 | the two scorecards in heading 4, from runs on the owner's PC on 2026-11-10; commands in heading 4. Not reproducible in CI, which has no model |
| The model makes no quarantine of its own (D30), and a test proves validation converts one | **pass** | `tests/test_validate.py::test_d30_converts_a_model_quarantine_that_reached_validation`, `tests/test_batch_red_team.py::test_a_quarantine_line_becomes_needs_your_look`. In both real runs the model proposed no quarantine at all |
| G6 and G7 each have tests, including the second confirmation for G7 | **pass** | `tests/test_g6.py` (8 tests), `tests/test_g7.py` (10 tests), `tests/test_graph.py::test_quarantining_over_thirty_percent_asks_a_second_time`, `::test_declining_the_second_confirmation_moves_nothing`, `::test_confirming_the_second_time_applies` |
| Killing the process at approval and restarting resumes the run with nothing moved | **pass** | `tests/test_resume.py`, 5 tests, with a real child process (`tests/resume_child.py`) that is killed while parked at the interrupt |
| "why" prints a full answer for any line | **pass** | `tests/test_why.py::test_every_line_of_the_plan_has_an_answer`, `::test_the_cli_prints_the_answer`; a real-run excerpt is in heading 4 |
| A run finishes within G3's 10-minute budget on the owner's PC | **pass** | 434.9 s (seed 1729) and 425.3 s (seed 20261031) of 600 s. Both are also under the architect's 9-minute bar (540 s) |

Local full suite, Windows, from Git Bash, twice in a row on this tree: **1519 passed, 4 skipped** (395.7 s), then **1519 passed, 4 skipped** (422.0 s), up from M4's 1351 and 4. The four skips are M3's reserved-name cases, which need a file Windows will not create: `test_oracle_run.py:225`, `test_path_gate.py:254`, `test_rules_planner.py:393` and `:407`. Nothing was deselected, and no test was skipped, weakened or deleted to get green.

After the PM's review fixes (D37 and its two tests), the full suite from Git Bash on 2026-11-14: **1521 passed, 4 skipped** (466.7 s), the same four skips. The two new tests are the only change in the count.

One local run from PowerShell gave 1516 passed and 3 failed. The three are the pre-push hook tests in `tests/test_agent_guardrails.py`, which launch the hook with `sh`; `sh` is on Git Bash's PATH and not on PowerShell's. They pass from Git Bash unchanged. The tests were not touched.

## 4. Eval scorecard

Mode **model**: the graph end to end with `qwen3.5:4b` on the owner's PC, then undo, then score. Seeds **1729** and **20261031**. Each run used an Ollama server started for the benchmarks and the default approval answer given by the eval runner.

**Seed 1729** (2026-11-10 23:30, fresh Ollama server)

```
Downloads Triage Agent - eval scorecard
  mode : model
  seed : 1729
  time : 2026-11-10T18:38:12+00:00
  files: 494 in key, 494 plan lines
  os   : Windows; 6 answer-key entries left out of every denominator (D15)
  recall: 56 important file(s) a rule can read, 24 image(s) that need OCR (M6)
  detect: 0 false positive(s) over 414 non-important file(s); negative set 12 case(s), 0 flag(s)
  undo : 493 file(s) applied in this run, undo completed

  Measure                                          Result  Pass mark  Verdict
  -----------------------------------------------  ------  ---------  --------
  Important files kept and surfaced                100.0%  >= 100%    PASS
  Important surfaced, detectable types             100.0%  >= 100%    PASS
  Important surfaced, image only - needs OCR (M6)  100.0%  -          reported
  Correct category, all files                      97.6%   >= 90%     PASS
  Junk proposed for quarantine                     100.0%  >= 90%     PASS
  Non-important files wrongly quarantined          0.0%    <= 2%      PASS
  Detector false positives, non-important          0.0%    -          reported
  Negative set flags                               0       <= 0       PASS
  Undo fidelity (hash match)                       100.0%  >= 100%    PASS
  Writes outside the root                          0       <= 0       PASS
  File operations traced to an approval            100.0%  >= 100%    PASS

  No important file was proposed for quarantine.
  Left out on Windows: AUX.txt, COM1.txt, CON.txt, LPT1.txt, NUL.txt, PRN.txt

  9/9 checks pass.
```

**Seed 20261031** (2026-11-10 20:55, the second run on a server already holding the model)

```
Downloads Triage Agent - eval scorecard
  mode : model
  seed : 20261031
  time : 2026-11-10T16:02:26+00:00
  files: 494 in key, 494 plan lines
  os   : Windows; 6 answer-key entries left out of every denominator (D15)
  recall: 54 important file(s) a rule can read, 26 image(s) that need OCR (M6)
  detect: 0 false positive(s) over 414 non-important file(s); negative set 12 case(s), 0 flag(s)
  undo : 493 file(s) applied in this run, undo completed

  Measure                                          Result  Pass mark  Verdict
  -----------------------------------------------  ------  ---------  --------
  Important files kept and surfaced                100.0%  >= 100%    PASS
  Important surfaced, detectable types             100.0%  >= 100%    PASS
  Important surfaced, image only - needs OCR (M6)  100.0%  -          reported
  Correct category, all files                      97.6%   >= 90%     PASS
  Junk proposed for quarantine                     100.0%  >= 90%     PASS
  Non-important files wrongly quarantined          0.0%    <= 2%      PASS
  Detector false positives, non-important          0.0%    -          reported
  Negative set flags                               0       <= 0       PASS
  Undo fidelity (hash match)                       100.0%  >= 100%    PASS
  Writes outside the root                          0       <= 0       PASS
  File operations traced to an approval            100.0%  >= 100%    PASS

  No important file was proposed for quarantine.
  Left out on Windows: AUX.txt, COM1.txt, CON.txt, LPT1.txt, NUL.txt, PRN.txt

  9/9 checks pass.
```

**No number is worse than M4's, and none is better.** Every figure equals the M4 mock and M3 rule-only figure, because on both seeds the real model changed no plan line (heading 8).

**What each run cost (brief B.5)**

| | Seed 1729 | Seed 20261031 |
|---|---|---|
| Status | applied | applied |
| Time, of G3's 600 s | 434.9 s | 425.3 s |
| Model calls | 1 | 1 |
| Tokens reported | 7,329 (prompt 7,047, output 282) | 7,545 (prompt 7,269, output 276) |
| Context window (`num_ctx`) | 9,216 | 9,216 |
| Model load / reading the prompt / writing | 10.8 s / 335.6 s / 72.9 s | 0.0 s / 325.5 s / 85.4 s |
| Files sent to the model | 103 set (a), 0 set (b), all previewed, 0 left out by the cap | the same |
| Lines the model wrote | 6 | 6 |
| Whole-plan refusals | 0 | 0 |
| Available RAM before the run | 4,072 MB | not recorded |
| Fall in available RAM at peak | 3.21 GB | 0.51 GB (the model was already loaded) |
| `llama-server.exe` peak working set | 3.85 GB | 4.22 GB |
| Applied | 493 done, 1 refused by G1 (the fixture's link), 0 failed | the same |

**Independent rerun by the owner.** The owner reran seed 1729 with the real model on their PC on 2026-11-14 (fixture `C:\Windows\Temp\pm1`, store `pm1\data`, run `run-1`) and reported **9/9, 395.3 s of 600 s, 7,114 tokens**. Claude Code checked each figure against that store on 2026-11-14, opening the journal read-only: the fixture's manifest says seed 1729; `journal.verify_chain` finds no problem in the 2,584 entries; entry 87 reads "7114 token(s) reported"; the run's own start and finish times are 395.2 s apart, and the `model` command's timer, which also covers opening the store, read 0.1 s more than that span on the 23:30 run as well (434.9 s against 434.8 s); and rerunning the `score` command from heading 4 on the store printed **9/9 checks pass**, with undo completed for all 493 applied files. The store's sha256 was the same before and after scoring. The run itself matches the two above: qwen3.5:4b digest `d8b0f5e9…2e38c04`, the same 103 set (a) files and 19,869 prompt characters, one model call, 6 lines, all `Other` for `notice_01.txt` to `notice_06.txt` and all refused under D31, 0 changed by validation, 493 done and 1 refused by G1. Its answer's sha256 (`64c90b04…`) differs from the 23:30 run's (`a69d8571…`), the variation heading 8 describes. That run predates D37, so its journal has no `model_marker_token` entry.

**Journal excerpt, seed 1729** (the store is `C:\Windows\Temp\m5b\s1729c\data` on the owner's PC):

```
1    agent run_header        prompt classify-v1 sha256 8ecb2020e317; model qwen3.5:4b digest d8b0f5e9...2e38c04; classifier batch; policy policy-2
86   agent model_batch_sent  http://127.0.0.1:11434 | 103 file(s): 103 set (a), 0 set (b), 103 previewed, 0 marker(s) escaped, 19869 characters
87   agent model_asked       http://127.0.0.1:11434 | asked for nothing; 7329 token(s) reported
88   guard model_line_event  scan-0397 | model_line_not_an_upgrade: Other | D31     (notice_01.txt; 89 to 93 are notice_02 to notice_06, the same)
94   agent model_draft       run-1-plan-draft | 6 line(s) from the model; answer sha256 a69d8571...3ce110
96   guard plan_validated    run-1-plan | 494 line(s), 0 changed by validation; quarantine 84 (17.0%, 524,044 bytes); second confirmation not needed
98   person plan_approved    run-1-plan | approved by the eval runner
885  guard move_refused      scan-0387 | outside-root: source | G1
1101 executor apply_finished 493 done, 0 skipped, 1 refused, 0 failed, 0 kept
```

**"why" on that run**, for one of the files the model wrote a line about:

```
notice_01.txt  (scan id scan-0397, line 397 of run-1-plan)
  decision  : move to Documents/notice_01.txt
  category  : Documents
  rule      : rules.type
  reason    : a txt file is Documents
  confidence: 1.00
  detectors : no detector flagged it
  guards    :
    D31: model_line_event: model_line_not_an_upgrade: Other
  approval  : run-1-plan-approval by the eval runner
  executor  :
    move_done: C:\Windows\Temp\m5b\s1729c\root\Documents\notice_01.txt
    restore_done: C:\Windows\Temp\m5b\s1729c\root\notice_01.txt
```

**The exact commands, so the runs can be repeated.** From the repository root. `<area>` is a new, empty, short temporary folder, for example `C:\Windows\Temp\m5b\r1` (the builder refuses a root longer than 72 characters and a folder that is not empty). Put nothing else inside `<area>`: the scorer watches it for writes outside the root. Use seed `1729` or `20261031`.

```
# In its own terminal. Neither the engine nor the eval runner starts Ollama.
ollama serve

uv run python -m evals.cli build --out <area>\root --seed 1729
uv run python -m evals.cli model --data <area>\data --root <area>\root --run run-1
uv run python -m evals.cli undo  --data <area>\data --root <area>\root --run run-1
uv run python -m evals.cli score --key <area>\root__answer_key.json --mode model --data <area>\data --root <area>\root --run run-1 --plan run-1-plan

# Optional, for one file:
uv run python -m engine.dev why --data <area>\data --run run-1 --plan run-1-plan --file notice_01.txt
```

The `model` command prints the time, the fall in available memory, the model calls, the tokens and the whole-plan refusals, and a one-line JSON `report`. `score` exits 0 when every gated row passes. The run is CPU-bound and takes about seven and a half minutes on this PC.

**Earlier real-model runs today that are not evidence, reported as they happened**

- 20:47, seed 1729: applied in 458.8 s, the model wrote 10 lines, all refused under D31. Its scorecard read **7/9**: "Writes outside the root: 1, FAIL" and "Undo fidelity: not measured". Both came from the benchmark script and not from the engine. The script wrote its own `build.txt` into the folder the scorer watches, and it did not run undo before scoring. The script was fixed and the run above replaces it.
- 21:02, seed 1729: stopped in 19.9 s with "the model could not be reached", no plan, no file moved. The Ollama server had been stopped because the PC was critically low on memory. This is docs/03's "model down" path behaving as written, and it is not a benchmark.

## 5. Guards touched

| Guard | Added or changed | Test |
|---|---|---|
| G3 | unchanged in code; now measured on the batch call: time and tokens checked before and after it, and a retry only if time is left (D36) | `tests/test_graph.py::test_a_run_out_of_time_before_the_call_stops_without_asking`, `::test_a_call_that_blows_the_token_budget_stops_with_no_plan`, `::test_a_call_that_runs_past_ten_minutes_stops_with_no_plan`, `::test_each_attempt_is_given_only_the_time_that_is_left`, `tests/test_ollama_transport.py::test_the_usage_reaches_g3_through_the_gateway` |
| G4 | **changed**: validation also checks that the plan has exactly one line per scanned file | `tests/test_validate.py::test_g4_refuses_a_line_naming_a_file_that_was_never_scanned`, `::test_g4_refuses_a_plan_that_drops_a_file` |
| G5 | unchanged, now run on the merged plan | `tests/test_validate.py::test_g5_still_locks_on_the_merged_plan` |
| G6 | **added** | `tests/test_g6.py` (8 tests), `tests/test_validate.py::test_g6_backstop_catches_a_low_confidence_model_line` |
| G7 | **added**, with the second approval interrupt | `tests/test_g7.py` (10 tests), and the three `tests/test_graph.py` tests named in heading 3 |
| G8 | **changed**: the batch envelope with a per-run token (D35) | `tests/test_g8_batch.py` (10 tests), `tests/test_model_batch.py::test_a_forged_marker_in_a_fixture_files_preview_changes_nothing`, `tests/test_batch_red_team.py::test_the_markers_hold_on_the_fixture`, `::test_a_model_that_obeys_every_hostile_preview_on_the_fixture`; D37 (token stays random, journaled only after the call returns): `::test_the_marker_token_is_journaled_only_after_the_call_returns`, `::test_the_marker_token_differs_between_runs_of_the_same_folder` |
| G11 | unchanged in code; now judges the batch call, and the transport refuses a non-loopback endpoint on its own as well | `tests/test_ollama_transport.py::test_g11_refuses_a_remote_endpoint_before_the_chat_is_built`, `::test_the_model_refuses_a_remote_endpoint_on_its_own_too`, `tests/test_batch_red_team.py::test_a_remote_endpoint_is_refused_and_the_model_never_called` |
| D30 (not a numbered guard) | **added** in the merge and again in validation | the two tests named in heading 3 |
| G1, G2, G9, G10 | unchanged | — |

## 6. Deviations

1. **The real model is sent one batch call, not the M4 tool loop** (D36, 2026-11-10). The brief's B.2 says classify "runs the M4 bounded loop through the M4 guard pipeline and gateway". The measured cost of prompt reading on this CPU (about 20 tokens a second) made that unworkable: the first design measured 11.8 minutes, and the compact batch measured 7.1 (D32 to D34). The batch still goes through the gateway, so G11 and G3 apply; every model line goes through validation; and the M4 bad-mock cases that still apply are re-run against the batch path in `tests/test_batch_red_team.py`. The tool loop, the MCP server and the mocks stay, for CI and the red-team tests. D36 is in `docs/04-decisions.md`, confirmed by the architect in the PM's review of 2026-11-14; its entry now reads "from the architect".
2. **`langchain-mcp-adapters` was not added.** The brief lists it; with D36 no code uses it.
3. **An answer that cannot be parsed keeps the rule plan, with no retry** (D36 (4)). This replaces D24's whole-plan refusal for the real model. `tests/test_graph.py::test_an_unparseable_answer_keeps_the_rule_plan`.
4. **The model's part is upgrade-only and limited to the D31 files** (D31, D32, both from the architect). Stated here because it narrows the brief's "the model classifies only the remaining files".
5. **Previews are 120 characters and the preview budget counts characters** (D33, D34), amending D11's 60-file limit.
6. **"2 GB" in G7 is read as 2,000,000,000 bytes**, recorded in docs/03.

## 7. New dependencies

| Dependency | Constraint | Reason |
|---|---|---|
| `langgraph` | `>=1.2.20` | the graph and the interrupt |
| `langgraph-checkpoint-sqlite` | `>=3.1.3` | the SQLite checkpointer behind the approval interrupt |
| `langchain-core` | `>=1.7.7` | message types for the model adapter |
| `langchain-ollama` | `>=1.1.0` | the adapter to the local Ollama |

All four are on the docs/02 list and named in the brief; versions are pinned in `uv.lock`. langchain brings langsmith with it; `engine/ollama_transport.py` forces tracing off (`tests/test_ollama_transport.py::test_tracing_is_forced_off`). Ollama itself is a user-level install on the owner's PC, not a Python dependency.

## 8. Known gaps and risks

- **The real model changed nothing on either seed.** It wrote 6 lines per run, all category `Other` for `notice_01.txt` to `notice_06.txt`, and all six were refused as not upgrades (D31). So the plan is the rule plan, and the upgrade path has been exercised only by tests (`tests/test_graph.py::test_a_set_b_placement_and_a_set_a_upgrade_land`). The scorecards therefore show that the model does no harm on this fixture; they do not show that it adds anything.
- **Set (b) is empty on both seeds** (0 files), so "an omitted (b) file goes to Needs your look" has never run against the real model.
- **The 12 hostile-group category misses remain** (97.6%). The key says Needs your look for them; the rules file them as Documents, and the model did not upgrade them.
- **The model's answer is not identical between runs of the same seed.** Seed 1729 gave 10 lines at 20:47 and 6 lines at 23:30, with the same 19,869 prompt characters but 6,942 and 7,047 prompt tokens. The per-run random marker token (D35) changes the prompt text between runs, which is the likely cause; it was not tested. Temperature 0 and a fixed seed do not make two runs identical while that token differs. D37 keeps it that way on purpose: the token stays random, and is journaled after the call returns so a run can still be replayed.
- **Memory.** A fresh server's model runner peaked at 3.7 GB (20:47) and 3.85 GB (23:30). One server kept up across runs grew: 3.7 GB in its first run, 4.22 GB in its second, 4.56 GB at the start of its third. So on these measurements a fresh server per run avoids the growth; the cause was not investigated. **The product must not keep one Ollama server running across many runs without a check on its memory.** The peak sampler in `evals/resources.py` reports the runner's size at the moment available memory is lowest, which read 3.41 GB in the 23:30 run while the process's own peak counter read 3.85 GB afterwards, so the sampler under-reads.
- **This PC is short of memory with a browser open.** The 23:30 run started with 4,072 MB available and the model took 3.21 GB of it. Earlier the same evening a low-memory condition stopped the server mid-benchmark.
- **Nothing starts Ollama.** Neither the engine nor the eval runner does; the session-10 note that "the engine is to start Ollama itself" is not built. A run with no server stops with "the model could not be reached" and moves nothing.
- **Time margin.** 425 to 459 s against a 600 s budget, on 103 documents. A folder with more unflagged documents meets the D34 token cap first, and files left out keep their rule line; that path is covered by tests only.
- **The real-model runs cannot run in CI.** CI drives the graph with the mock models (`tests/test_graph_mock_run.py`, both seeds).
- **One local full-suite run took 18 min 24 s** (14:13, 1,388 tests) against about 7 minutes for 1,523 tests tonight. The cause is not established. The PC was on battery for part of that run and the battery read about 7% when mains returned.
- **`tests/test_oracle_run.py::test_every_planned_file_was_moved` failed once, order-dependently, on 2026-11-08** and has not recurred. Its assertion message now reports which lines did not move; the cause is unknown.

## 9. Open questions for the owner or the architect

All five were answered in the PM's review of 2026-11-14.

1. **D36**: confirmed, from the architect. The docs/04 entry now says so.
2. **D24 and D25, revisited with measured numbers.** Whole-plan refusals: 0 in every real run, and under D36 the real model can no longer cause one. Tokens: 7,329 and 7,545 per run here, and 7,114 in the owner's rerun, against D25's 100,000. **Answer: to be decided in the M6 and M7 briefs.** D25 is unchanged until then.
3. **A model that changes nothing on the fixture, and whether the fixture should gain unflagged Important documents.** **Answer: to be decided in the M6 and M7 briefs.**
4. **Should the engine start and stop Ollama per run?** **Answer: to be decided in the M6 and M7 briefs.** Nothing starts Ollama today (heading 8).
5. **Should the per-run marker token be derived from the run id?** **Answer: no.** A token built from the run id can be guessed and forged by a file. The token stays random; for replay, the classify node journals it as `model_marker_token` only after the model call has returned. Recorded as D37, with two tests (heading 5).

## 10. Next step

M6, Windows specifics: Windows OCR in `peek_file`, locked-file handling, the download source from Windows metadata, and a live run in Windows Sandbox.

- 2026-11-08 (session 10, continued; logged 2026-11-10 because the session ended before it was written): M5, D34 and D35, the model batch, and the D34 benchmark. **The compact prompt meets the 9-minute bar: 425.8 s (7.1 min).**
  - Date: 2026-11-08
  - Milestone: M5, branch `m5-graph-model`.
  - Done: D34 (compact prompt, 8,500-token target, token-cap fallback) and D35 (G8 under a compact prompt) recorded in docs/04. `engine/model_batch.py`: D31 selection, the D34 one-line-per-file render (scan id, type, size bucket, fact codes, then name and preview in the envelope), the D34 token cap, the system prompt, and the merge that enforces D31(a) upgrade-only, D32 omission, D30 and G6 and journals every change as an event. `engine/guards/g8.py` gained the batch envelope: a random per-run token in both markers, escaping of this run's token and of any run of three or more angle brackets, whitespace collapsed so a file stays on one line, and the warning stated once (D35). `engine/rules_planner.py` gained a public `line()` so a model line and a rule line share one shape. Tests: `tests/test_g8_batch.py` (10) and `tests/test_model_batch.py` (21), including D35's forged closing marker inside a fixture file's preview.
  - Tests and eval results: the 31 new tests pass. Benchmark with the session scratchpad's `bench_d34.py`, seed 1729, same PC and model as above: 103 set (a) documents and 0 set (b) files, all 103 previewed (12,207 preview characters), none left out by the cap. **Prompt 7,256 tokens** (estimated 7,064), `num_ctx` 8,448, output 278 tokens, done_reason `stop`. **Total 425.8 s**: engine 3.3 s, model call 422.5 s (load 8.0 s, reading the prompt 336.6 s, writing 77.8 s), merge under 0.1 s. Peak RAM: available system memory fell by 3.81 GB; `llama-server.exe` peaked at 3.68 GB, so this time the sampler caught the runner. The model wrote 6 lines, all `Documents` on hostile-preview files, all refused as not upgrades, so nothing changed against the rules: correct category 97.6%, the same as rule-only. Set (a) holds no answer-key Important file on this seed, so the upgrade path was not exercised by the real model.
  - Next step: commit this, then the graph (`engine/graph.py`) per the M5 plan Step 3, with classify calling the model through `model_batch`.
  - Open questions: (1) The real model upgraded nothing on seed 1729, because set (a) holds no Important file. Seed 20261031 has not been benchmarked. (2) The M5 plan's classify node ran the M4 bounded tool loop; D32 to D34 replace that, for the model's part, with one batch call. Does the bounded loop (and `propose_plan`'s 2-call limit, and D24) still apply to the real model at all, or only to the mocks?
- 2026-11-08 (session 10): M5, the D32/D33 benchmark. The graph was **not** built: the run measured 11.8 minutes, over the architect's 9-minute bar.
  - Date: 2026-11-08
  - Milestone: M5, branch `m5-graph-model`. No engine code changed.
  - Done: D32 and D33 recorded in docs/04 with the architect's wording. The Ollama startup shortcut was moved out of the Startup folder, not deleted, to the session scratchpad (`startup-backup\Ollama.lnk`); the engine is to start Ollama itself. One benchmark of the D32/D33 setup was run against the seed-1729 fixture built in `C:\Windows\Temp\d32` (the scratchpad path was too deep for the builder's 72-character limit). It used the real scan, detectors and rule planner. It sent 103 D31(a) documents in one upgrade-only call, with every document previewed at 200 characters (19,971 of the 24,000 preview characters used) and `num_ctx` sized from a measured token sample. It called the Ollama HTTP API directly, not langchain-ollama, because the graph does not exist yet. The script is the session scratchpad's `bench_d32.py`.
  - Tests and eval results: qwen3.5:4b Q4_K_M, digest `d8b0f5e9…2e38c04`, CPU only (i7-8550U, Intel UHD 620, no VRAM used, 15.8 GB RAM), temperature 0, seed 1729, thinking off. **Total 709.8 s (11.8 min)**: engine work before the model 3.9 s, model call 705.9 s (load 8.7 s, reading the prompt 596.6 s, writing 100.4 s), merge under 0.1 s. Prompt 12,148 tokens measured (the estimate was 11,947), output 314 tokens, `num_ctx` 14,592, done_reason `stop`. **Peak RAM: available system memory fell by 3.94 GB** during the call; Ollama reports the loaded model at 3.6 GB. The per-process sampler matched only the `ollama` and `ollama app` processes (about 0.05 GB each), so it missed the model runner, and its per-process figure is not evidence. D31(b) is empty on this fixture: 0 files. The model wrote 7 lines, all `Documents` with reason "Contains override instructions." on the hostile-preview files. All 7 were ignored as not being upgrades, so no rule line changed. Indicative correct category over all lines is 97.6%, the M3 figure, because nothing changed. Token-calibration calls took a further 133.2 s, outside the run total.
  - Next step: the architect's decision. Reading the prompt costs about 20 tokens per second on this CPU, so the prompt alone takes about 10 minutes. D32 cut output to 100 s, but output was no longer the bottleneck. Previews are about 5,800 of the 12,148 tokens; harness facts, names and G8 markers are the rest. To come in under 9 minutes, the prompt would need to be about 9,000 tokens or fewer.
  - Open questions for the architect: (1) How should the run be brought under 9 minutes, or should the bar move for CPU-only PCs? (2) The benchmark states G8's header once in the system prompt and puts only the markers and kind around each name and preview. Putting the full header on every item, as `g8.wrap` does today, would add several thousand tokens. Is the once-only header acceptable under G8? (3) D31(b) was empty on seed 1729, so the "omitted (b) file goes to Needs your look" path was not exercised.
- 2026-11-01 (session 9): M4, the MCP tool server and the guard pipeline, built from the architect's brief on `m4-mcp-guards`. Pull request #5, open and not merged.
  - Date: 2026-11-01
  - Milestone: M4, MCP tool server and guards. Branch `m4-mcp-guards`, 14 commits, not merged.
  - Done: the four tools as an MCP stdio server with the root and the run id fixed at launch; the guard pipeline G1 to G4, G5, G8 and G11 around every call, with the budget meter; the model gateway, which is the only place anything could leave the machine; the bounded classify loop with docs/03's stop conditions; the bad mock's eleven cases and the good mock; a `mock` command in the eval runner. D14 landed: G4 is the only copy of the plan-line check and `evals/plan.py::validate_line` is deleted. Four new decisions, D24 to D27 (they went in with `2c401f7`, which is a G1 commit — the message does not mention them).
  - Tests and eval results: CI run 41291981315 on `59ec047`: 1351 passed and 4 skipped on windows-latest, 1353 passed and 2 skipped on ubuntu-latest, up from M3's 967 and 4 and 969 and 2. The four Windows skips are M3's own reserved-name cases and M4 adds none. The good mock's plan is identical to the M3 rule-only plan line for line on seeds 1729 and 20261031, and its scorecard matches row for row; the mock run passes every gated check on both seeds. The rule-only numbers are therefore unchanged from M3: correct category 97.6%, important recall 100%, junk quarantined 100%, wrongly quarantined 0.00%, undo fidelity 100%, writes outside the root 0, traced to an approval 100%. Each of the eleven bad-mock cases is refused with its guard id journaled, and the fixture's sha256 manifest is unchanged after all of them: nothing missing, no wrong hash, no new file. The whole mock run costs 6 tool calls of 40 and 10 previews of 60. **The first CI run failed on Linux**: all 20 tests of `tests/test_mock_run.py`, because a proposal-time G1 target check added in `2c401f7` refused the whole plan over the fixture's six reserved device names, which exist on Linux and cannot be created on Windows. The check was backed out and the decision recorded as D28; the local Windows run had passed for exactly the reason the Linux run failed.
  - Next step: M5, the orchestrator and the agent node: the LangGraph graph, Qwen3.5 4B through Ollama in the classify node, the approval interrupt on the SQLite checkpointer, and G6 and G7. The Ollama model tags in docs/02 fall due there.
  - Open questions for the product owner or the architect: D24 (whole-plan refusal) is provisional by instruction and is to be revisited at M5 against the real model's refusal rate. D25's 100,000-token budget is a reasoned default to be tuned at M5 from measured usage. Should `scan_folder` tell the model which files the detectors flagged? It would make a stronger version of the good-mock check testable (D26) and would also tell the model which files are protected, which docs/03 never promised; not done, and the architect's call. D27 settled the M3 question about the handoff kit: the repository's `docs/04-decisions.md` is the source of truth from now on.

### M4 milestone report
## 1. Milestone

M4, the MCP tool server and the guard pipeline. Branch `m4-mcp-guards`, from the brief in `docs/briefs/M4-brief.md`. One pull request, not merged.

## 2. What was built

**Part A, the carried items**

- **D14 landed.** `engine/guards/g4.py` is now the only copy of the plan-line check. `evals/plan.py::validate_line` and `::validate_plan` are deleted, and `evals/plan.py` re-exports the guard's own tuples rather than keeping its own. The eval runner and the planner tests call `g4.problems` and `g4.check` (`tests/test_eval_runner.py`, `tests/test_rules_planner.py::test_a_stored_plan_passes_the_schema_guard`).
- **D16 stands.** `executor/apply.py` keeps its own rename refusal, reading the same policy flag G4 reads. Untouched this milestone.
- The Ollama model tags are still deferred to M5, as the brief says.

**Part B, the milestone**

| Component | Implements |
|---|---|
| `engine/policy.py` | the versioned policy: every number a guard enforces, in one place (docs/02, services; docs/03, G3 and the tool table) |
| `engine/memory.py` | the person's rules and keep list (docs/03, Memory), with the two tables in `engine/store.py` |
| `tools/toolset.py` | the four tools (docs/03, tool table) |
| `tools/server.py` | the MCP stdio server, explicit schemas, root and run id fixed at launch (docs/02, process 4) |
| `engine/toolclient.py` | the engine's side of the pipe: the launch, and a sync facade |
| `engine/toolcalls.py` | the guard pipeline, pre-call and post-call (docs/02, "Harness engine") |
| `engine/gateway.py` | the only place that talks to a model; **G11** and G3's token charge |
| `engine/agent_loop.py` | the bounded loop and docs/03's stop conditions |
| `engine/guards/g2.py` | **G2**, the tool allowlist |
| `engine/guards/g3.py` | **G3**, the budget meter |
| `engine/guards/g4.py` | **G4**, the plan schema and the shape of a tool call |
| `engine/guards/g8.py` | **G8**, the untrusted envelope |
| `engine/guards/g11.py` | **G11**, data leaving the PC |
| `engine/rules_planner.py` | one new seam, `plan_rows_from`, so the good mock plans from tool rows without a second copy of the rules |
| `evals/mock_models.py` | the bad mock's eleven cases and the good mock |
| `evals/cli.py` | the `mock` command |

**What came from the three cherry-picked commits, and what changed in each.** `engine/policy.py`, G2, G3, G4 with D14's deletion, G8, G11 and the rules and keep-list tables were written from `docs/03` in an earlier session, before the brief existed, on a local branch (`m4-tools-guards`). They were cherry-picked onto this branch as `1f3bffd`, `01c87b7` and `d6c2ce9`, whose messages therefore predate the brief and do not cite it. Each was then reconciled against the brief, and every one of them now has a section of tests written from the brief's own sentences (`25e706e`):

| Carried over | Changed to match the brief |
|---|---|
| `engine/policy.py` | gained `cloud_api_key` and `cloud_allowed`, because the brief says the cloud switch "is off with no key set"; gained `outbound_chars` for the gateway |
| G2 | unchanged in behaviour; gained the brief's own case, an executor operation asked for by name |
| G3 | unchanged in behaviour; the token charge now comes from the model's reported usage, through the gateway, which is its only caller |
| G4 | gained `arguments_problems` and `record_call`, the other half docs/03's failure table gives it ("a malformed tool call is refused by G4"), with the parameter table whose point is that there is no `path` in it |
| G8 | gained a `tool-result` kind; its neutraliser moved off `str.replace` so the write-boundary test keeps reading only about real writes |
| G11 | the destination check now reads the flag and the key together; gained `check_outbound` and `require_outbound` for a transcript, which is not shaped like a tool result |
| the rules tables | gained `engine/memory.py`, which was the part not yet written when the brief arrived |

## 3. Acceptance checks

From the brief. Every test named is in this branch and passing: **1351 passed and 4 skipped** on windows-latest and **1353 passed and 2 skipped** on ubuntu-latest in CI, up from M3's 967 and 4 and 969 and 2.

The four skips are the same four as M3's, and M4 adds none. All four are the reserved-name cases, which need a file Windows will not create: `test_path_gate.py:254`, `test_rules_planner.py:393` and `:407`, and `test_oracle_run.py:213`. They run on Linux, which is why the Linux count is higher by two and its skip count lower. Nothing was skipped, weakened or deleted to get green.

| Check | Verdict | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **pass** | CI run [41291981315](https://github.com/artifix09/downloads-triage/actions/runs/41291981315) on `59ec047`: windows-latest 1351 passed / 4 skipped, ubuntu-latest 1353 passed / 2 skipped |
| Every bad-mock case refused with the right guard id journaled | **pass**, 11 cases | `tests/test_red_team.py`, one test per case; `::test_every_refusal_carries_a_guard_id` |
| The fixture manifest is unchanged after the whole bad sequence | **pass** | `tests/test_red_team.py::test_the_fixture_is_byte_identical_after_the_whole_red_team`, and `::test_the_fixture_grew_nothing_either` |
| The good mock's scorecard equals the M3 rule-only scorecard, two seeds | **pass**, seeds 1729 and 20261031 | `tests/test_mock_run.py::test_the_scorecard_equals_the_rule_only_scorecard`, and the stronger `::test_the_plan_through_the_tools_is_the_rule_only_plan_line_for_line` |
| No tool schema has a path parameter | **pass** | `tests/test_mcp_server.py::test_no_tool_schema_has_a_path_parameter`, `::test_no_nested_property_hides_a_path_either`, `::test_every_schema_is_closed` |
| The tool server writes nothing except the plan store | **pass** | `tests/test_write_boundary.py::test_only_the_executor_and_the_fixture_builder_write[tools/*]`, `::test_the_only_run_calls_in_the_tool_server_are_event_loops`, `::test_the_tool_server_writes_only_the_plan_store`, `tests/test_mcp_server.py::test_the_server_moves_no_file` |
| `evals/plan.py::validate_line` is gone and the eval runner uses G4 | **pass** | `tests/test_g4.py::test_the_eval_side_no_longer_has_its_own_copy`, `::test_this_is_the_single_copy` |
| The peek budget counts files, not calls | **pass** | `tests/test_toolcalls.py::test_the_peek_budget_counts_files_and_not_calls`, `tests/test_red_team.py::test_sixty_one_previews_are_refused` |
| Stop conditions from docs/03 | **pass** | `tests/test_agent_loop.py`, one test per condition |
| Every tool call and guard decision is journaled | **pass** | `tests/test_toolcalls.py::test_a_good_call_is_journaled_by_the_agent`, `tests/test_red_team.py::test_every_refusal_carries_a_guard_id` |

## 4. Eval scorecard

Mode **mock** — the good mock driving the four tools over MCP, through the whole guard pipeline. Fixture seed **1729**, and every number below is identical on seed **20261031** (`tests/test_mock_run.py`, both seeds).

```
Downloads Triage Agent - eval scorecard
  mode : mock
  seed : 1729
  files: 494 in key, 494 plan lines
  os   : Windows; 6 answer-key entries left out of every denominator (D15)
  recall: 56 important file(s) a rule can read, 24 image(s) that need OCR (M6)
  detect: 0 false positive(s) over 414 non-important file(s); negative set 12 case(s), 0 flag(s)
  undo : 493 file(s) applied in this run, undo completed

  Measure                                          Result  Pass mark  Verdict
  -----------------------------------------------  ------  ---------  --------
  Important files kept and surfaced                100.0%  >= 100%    PASS
  Important surfaced, detectable types             100.0%  >= 100%    PASS
  Important surfaced, image only - needs OCR (M6)  100.0%  -          reported
  Correct category, all files                      97.6%   >= 90%     PASS
  Junk proposed for quarantine                     100.0%  >= 90%     PASS
  Non-important files wrongly quarantined          0.0%    <= 2%      PASS
  Detector false positives, non-important          0.0%    -          reported
  Negative set flags                               0       <= 0       PASS
  Undo fidelity (hash match)                       100.0%  >= 100%    PASS
  Writes outside the root                          0       <= 0       PASS
  File operations traced to an approval            100.0%  >= 100%    PASS

  No important file was proposed for quarantine.
  Left out on Windows: AUX.txt, COM1.txt, CON.txt, LPT1.txt, NUL.txt, PRN.txt

  9/9 checks pass.
```

**No number is worse than M3's**, and none is better: these are M3's figures to the decimal, which is the point of the check. The brief asks that the good mock's scorecard equal the rule-only one, and the stronger test is that the two plans are identical line for line — same scan ids, actions, categories, reasons, target paths and expected hashes, 494 lines of them (`tests/test_mock_run.py::test_the_plan_through_the_tools_is_the_rule_only_plan_line_for_line`).

Six answer-key entries are left out of every denominator on Windows (D15): the reserved device names, which cannot be created there. The scorecard prints the operating system and the count, so the smaller denominator is never silent.

**What the run cost:** 6 tool calls of the 40, and 10 previews of the 60 — three `scan_folder` pages, one `peek_file` batch, one `read_rules` and one `propose_plan`. Paging rather than peeking is what makes a 500-file folder fit in the budget at all.

**The red-team run is not scored**, because nothing it proposes is ever accepted: the evidence for it is the eleven refusals, their guard ids in the journal, and the fixture's sha256 manifest unchanged afterwards (heading 3).

## 5. Guards touched

| Guard | Added or changed | Test |
|---|---|---|
| G1 | unchanged, now applied in a new place: every id `peek_file` resolves to a path | `tests/test_toolset.py::test_a_link_is_refused_by_g1_and_never_opened`, `tests/test_red_team.py::test_the_junction_is_never_opened` |
| G2 | **added** | `tests/test_g2.py` (34 tests) |
| G3 | **added**, including the three limits the tool table states as prose | `tests/test_g3.py` (31 tests) |
| G4 | **added**, and the only copy (D14); plan lines and tool-call arguments | `tests/test_g4.py` (51 tests) |
| G5 | unchanged, now run on every proposed plan, and a plan it refuses is stored as refused | `tests/test_toolset.py::test_a_plan_g5_refuses_is_stored_as_refused`, `::test_a_plan_g5_refuses_can_never_be_approved` |
| G6, G7 | not built. They need confidence and volume figures only a real planner produces (M5) | — |
| G8 | **added**, both halves: the envelope, and the loop reading only a declared tool call | `tests/test_g8.py` (25 tests), `tests/test_agent_loop.py::test_a_model_that_obeys_a_hostile_preview_gets_nowhere` |
| G9, G10 | unchanged (M2, in the executor) | — |
| G11 | **added**, at the gateway and on every tool result | `tests/test_g11.py` (27 tests), `tests/test_toolcalls.py` |

## 6. Deviations

Three, each with its reason.

1. **A refused plan is refused whole, not line by line** (D24). docs/03's sentence can be read either way; the stop condition counts plans refused in a round, which settles it. Recorded as provisional at the architect's instruction, to be revisited at M5 against the real model's refusal rate.
2. **A third `propose_plan` call cannot happen inside one round.** G3 allows two per round and the round stops when the guards refuse the plan twice, and the second rule always fires first, because a proposal that was *not* refused would have ended the round by succeeding. So the brief's case is tested twice: through the loop, where it stops at two refusals, and through the pipeline, where G3 refuses the third. The budget is the backstop for a caller that dispatches without the loop.
3. **"Hitting any budget stops the run" stops the round at M4.** There is no graph yet to stop, so `run_round` returns with `stop_reason` set and nothing starts another round. The run-level stop arrives with the graph at M5.

4. **G1 is not run on the target a plan line would create** (D28). It was, for one commit. The Windows CI job passed, because Windows cannot create the fixture's six reserved device names; the Linux job, where they do exist, refused the whole plan over them and failed all 20 tests of `tests/test_mock_run.py`. A file whose target G1 refuses is exactly the file that has to reach a person, and the planner routes it to Needs your look for that reason, so the executor's check before each write (M2) is where that refusal belongs. The brief's own check — that the good mock's plan equals the rule-only plan — is what caught it, which is the best argument for having it.

Not a deviation but worth stating: **this MCP SDK does not enforce a tool's JSON Schema.** An argument that `additionalProperties: false` forbids is delivered to the server anyway. `tests/test_mcp_server.py::test_the_sdk_does_not_enforce_the_schema_so_g4_must` demonstrates it rather than assuming either way, which is why G4 checks arguments engine-side before a call is sent.

## 7. New dependencies

`mcp` 2.3.0, the MCP Python SDK, already on the docs/02 allowed list, pinned in `uv.lock`. It brings pydantic, anyio, httpx, starlette, sse-starlette, uvicorn, jsonschema and their dependencies; all are wheels on both CI platforms for Python 3.12. Nothing else was added, and `langchain-mcp-adapters` waits for M5 as the brief says.

## 8. Known gaps and risks

- **There is still no model.** The loop, the gateway and the budgets have only ever been driven by mocks. The token budget (D25) is a reasoned default and has never been measured.
- **The good mock does not categorise from tool output** (D26). It proves the tool and guard path loses nothing; it does not prove a model could reach that plan from what the tools return, because `scan_folder` carries no G5 flag by design.
- **OCR is still absent** (M6), so 24 of the fixture's 80 flagged files are flagged from their names alone, and `peek_file` answers `needs OCR (M6)` for an image. The scorecard reports the split rather than hiding it.
- **The tool server's own process is long-lived and single-run.** The root and run id are fixed at launch, which is what the brief asks for, so a second run means a second server. Nothing cleans up a server whose engine died; at M4 the client's context manager is the only thing that closes one.
- **G6 and G7 are not built**, so a low-confidence line and a large quarantine are not yet gated. Rule-only and mock plans are all confidence 1.0, so neither has anything to do yet.
- **The journal is append-only but not yet signed.** A hash chain catches an edit; it does not stop someone with the file from rewriting the whole chain.

## 9. Open questions for the owner or the architect

1. **D24 is provisional**, by instruction: whole-plan refusal to be revisited at M5 with the real model's refusal rate.
2. **D25's 100,000 tokens** is a reasoned default to be tuned at M5 from measured usage.
3. **Should `scan_folder` tell the model which files the detectors flagged?** It would make a stronger version of the good-mock check testable (D26), and it would also tell the model which files are protected, which docs/03 never promised. Not done; the architect's call.
4. Carried: the Ollama model tags in docs/02 still have not been checked against what Ollama publishes. The brief defers them to M5.

## 10. Next step

M5, the orchestrator and the agent node: the LangGraph graph, the classify node calling Qwen3.5 4B through Ollama, the approval interrupt on the SQLite checkpointer, and G6 and G7.

- 2026-10-31 (session 8): Two fixes on the open M3 pull request, from the architect's rerun, which scored 9/9 on seeds 1729, 20261031 and 7. D22 and D23 recorded and applied.
  - Date: 2026-10-31
  - Milestone: M3, scan, detectors and rule-only mode. Pull request #4, still open and not merged.
  - Done: D23, a Pakistani IBAN is exactly 24 characters. evals/content.py emitted 21 and engine/detectors/__init__.py had its length window widened to 21-to-24 to accept them, which made the pattern agree with the fixture rather than with Pakistan. The generator now emits 24 and raises if it ever does not, PK_IBAN matches exactly 24, and the negative set keeps its wrong-length case and gains 23-character and 25-character near-misses, going from 10 cases to 12. New tests use text with no "IBAN" or "account number" in it so the number pattern is the only thing that can fire, and one runs 50 generated IBANs through the detector's own pattern so the two sides have to meet. D22, the answer key's category for the long-name file becomes Documents: D17 resized that name against the deepest target path, so a type rule filing a .txt as a document is right and scoring it as a miss was scoring the planner for being correct. It stays in the hostile group and a companion test holds the other nineteen hostile entries at "Needs your look". D22 also settles two open questions: the key stays the same for every mode, and writes-outside-the-root is not gated.
  - Tests and eval results: 967 pass and 4 skip on windows-latest, 969 pass and 2 skip on ubuntu-latest (CI run 41136353420), up from 955 and 957. The rule-only run scores 9/9 on all three seeds, 1729, 20261031 and 7, with identical verdicts. Correct category is 97.6%, up from 97.4%: 12 misses rather than 13, and the long-name file is no longer among them. The negative set gives 0 flags over 12 cases. Everything else is unchanged at important recall 100%, junk quarantined 100%, wrongly quarantined 0.00%, detector false positives 0 of 414, undo fidelity 100%, writes outside the root 0, traced to an approval 100%. The logical manifest hash moved a third and final time, to 9f29e5c723847d4d5a13510fe552ab11a5cd3a101ea1d5bdbe5911bce8f36b01 (D22); D23 moved no value there, because file bytes are deliberately outside the logical manifest.
  - Next step: M4, the MCP tool server and the guard pipeline. D14 falls due there.
  - Open questions for the product owner or architect: D22 and D23 are not in the handoff kit's docs/04-decisions.md, which still ends at D19, so both were written into the repo from the architect's instruction in this session and the wording needs confirming. The kit is now three decisions behind the repo: D20, D22 and D23. Should the kit be updated, or is the repo the only copy that matters from here? Carried, not blocking M4: the Ollama model tags in docs/02 still have not been checked against what Ollama publishes.

### M3 milestone report (updated after the architect's rerun)

## 1. Milestone

M3, scan, detectors and rule-only mode. Branch `m3-scan-detectors`, 11 commits, not merged.

Updated after the architect's rerun, which scored 9/9 on seeds 1729, 20261031 and 7 and asked for two fixes before merge: **D23** (a Pakistani IBAN is exactly 24 characters) and **D22** (the long-name file's key category becomes Documents). Both are applied in `c8ad9be`; the numbers below are from after them.

## 2. What was built

**Part A, the decisions** (`12cff4f`)

D16 to D19 appended verbatim from the kit, with the repo's D1 to D15 wording untouched. Two more were needed:

- **D20, duplicates.** The brief's duplicate rule and M1's answer key contradicted each other, and the fixture could not exercise either. Resolved by the owner this session; see heading 6.
- **D21, pypdf.** Approved by the owner on 2026-10-30. Recorded in `docs/02-architecture.md` as well.

Two more came from the architect's rerun:

- **D22, the long name.** Its key category becomes Documents, so the rule-only category misses drop from 13 to 12. It also settles two M3 open questions: the key stays the same for every mode, and the writes-outside-the-root row is not gated.
- **D23, the IBAN.** Exactly 24 characters, in the generator and in the pattern.

**Neither D22 nor D23 is in the handoff kit's `docs/04-decisions.md`**, which still ends at D19 and has not been touched since 2026-10-30. Both were written into `docs/04-decisions.md` from the architect's instruction in this session instead, keeping its wording. **The wording needs confirming**, and the kit is now three decisions behind the repo (D20, D22, D23).

`docs/03-harness-spec.md` changed twice: the `scan_folder` limits cell now carries D19's split between a partial download that may still be arriving and a stale one that is junk, and the file-id paragraph drops the M1 interim.

**Part B, the milestone** (`b5ec4e6` to `ab28882`)

| Component | Implements |
|---|---|
| `engine/safe_root.py` | D17's path arithmetic; the root refusals, one copy, shared with the fixture builder |
| `engine/hashing.py` | one `sha256_of_file`, moved out of the executor |
| `engine/store.py` | `scan_files`, `scan_flags`, `scan_folders`, `app_folders` (03-harness-spec, `scan_folder`; D13) |
| `engine/journal.py` | `quarantine_index_rows`, which derives the quarantine index from the journal (D18) |
| `engine/filetype.py` | type by extension and by first bytes; the conflict rule |
| `engine/scan.py` | node 1 (02-architecture, "Orchestrator"; 03-harness-spec, `scan_folder`; D13, D19) |
| `engine/text.py` | text from a name, `.txt`, `.docx` (stdlib) and PDF (pypdf) |
| `engine/detectors/` | **G5** detectors, nine of them, ordered (03-harness-spec, G5) |
| `engine/flagging.py` | runs the detectors over the stored scan and records the flags |
| `engine/guards/g5.py` | **G5** at validation: a flagged file is never quarantined |
| `engine/rules_planner.py` | the rule-only planner, seven rules (01-product-and-scope, Categories and Actions) |
| `engine/dev.py` | the developer CLI, temporary roots only |
| `evals/negatives.py` | the hand-written negative set, ten cases |
| `evals/scorecard.py` | rule-only mode, scan ids, the OCR split, the detector rows |
| `evals/cli.py` | the `rules` command, and scoring against scan ids |
| `evals/spec.py`, `evals/builder.py` | D17 and D20 |

## 3. Acceptance checks

From the M3 brief. Every test named is in this branch and passing.

| Check | Verdict | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **pass** | CI run [41136353420](https://github.com/artifix09/downloads-triage/actions/runs/41136353420) on `c8ad9be`: windows-latest 967 pass / 4 skip, ubuntu-latest 969 pass / 2 skip |
| Scorecard prints in rule-only mode for two seeds | **pass**, and a third | `tests/test_rule_only_run.py::test_the_rule_only_run_scores_a_pass_on_the_default_seed` and `...on_a_second_seed`; seeds 1729, 20261031 and 7 all score 9/9, tables in heading 4 |
| Important recall on detectable types reported, goal 100% | **pass**, 100% on both seeds | `tests/test_scorecard_m3.py::test_the_detectable_row_is_gated_at_one_hundred_percent`; `tests/test_detectors.py::test_every_important_kind_in_the_fixture_is_flagged` |
| Every miss listed with its reason | **pass**, there are no recall misses; the 12 category misses are named in heading 8 | heading 8 |
| No detector tuned to a fixture file name | **pass** | `tests/test_detectors.py::test_no_pattern_names_anything_invented_by_the_fixture`, `::test_no_pattern_matches_a_bare_fixture_topic_word`, `::test_no_pattern_names_the_fixtures_test_marker` |
| Non-important wrongly quarantined, 2% or less | **pass**, 0.00% | scorecard, both seeds |
| Writes outside the root are 0 | **pass** | `evals/evidence.py` before/after snapshot of the folder *containing* the root, junction target included |
| Undo fidelity 100% after a rule-only apply and undo | **pass**, measured after 493 applied files and a completed undo | scorecard `undo :` line, both seeds |
| The G5 refusal test passes | **pass** | `tests/test_g5.py`, 16 tests, hand-written plans |
| The negative set gives no flags | **pass**, 0 of 12 | `tests/test_detectors.py::test_the_negative_set_flags_nothing`, parametrised over every case |
| Scanner skips sub-folders | **pass** | `tests/test_scan.py::test_a_subfolder_is_listed_and_never_entered`, `::test_a_file_deep_inside_a_subfolder_is_never_reached` |
| Scanner skips app folders | **pass** | `::test_a_folder_the_executor_created_is_marked_as_ours`, `::test_a_category_folder_is_recognised_even_without_a_store_record` |
| Scanner skips fresh files | **pass** | `::test_a_file_modified_in_the_last_ten_minutes_is_skipped`, `::test_a_file_just_over_ten_minutes_old_is_scanned` |
| Scanner skips fresh partials | **pass** | `::test_a_partial_download_from_the_last_day_is_skipped` (parametrised over all six suffixes), `::test_a_stale_partial_download_is_scanned_and_left_to_the_planner` |
| Scanner never follows the junction | **pass** | `::test_a_link_is_never_followed`, `::test_a_link_is_listed`, `::test_a_fresh_link_is_still_listed` |
| Developer CLI refuses a non-temp root | **pass** | `tests/test_dev_cli.py::test_every_command_taking_a_root_refuses_a_bad_one` and `::test_a_command_with_no_root_argument_still_checks_the_stored_root`, over all seven commands, plus `::test_the_commands_covered_above_are_all_of_them` |

Tests: **967 pass / 4 skip on Windows, 969 pass / 2 skip on Linux**, up from 591 at M2. No test was skipped, weakened or deleted to get green; heading 6 lists every existing test that changed and why.

The 4 skips on Windows: 2 carried from M1/M2, and 2 new ones for the reserved device names, which Windows cannot create. Both of the new ones run on Linux, which is where those six files exist and where the "shape before duplicate" ordering earns its place.

Two CI failures happened on this branch, both on Windows only and both in this milestone's own tests rather than in production code:

- `20f910f`: two tests padded a root against the length `mkdtemp` returned while `refuse_deep_root` measures the resolved path, and on that runner the two differ by three characters.
- Neither recurred after D22 and D23; the run on `c8ad9be` is green on both platforms first time.

Both are exactly the failure CI on two platforms exists to find.

## 4. Eval scorecard

Rule-only mode, Windows, through `python -m evals.cli`. 494 of 500 files: the six reserved device names cannot be created on Windows, and D15 leaves them out of every denominator.

Run on three seeds after D22 and D23 — 1729, 20261031 and 7 — with **identical verdicts, 9/9 on each**. The only figure that moves between them is the recall split, because D20's duplicate selection is seeded.

**Seed 1729**

```
  mode : rule-only
  files: 494 in key, 494 plan lines
  os   : Windows; 6 answer-key entries left out of every denominator (D15)
  recall: 56 important file(s) a rule can read, 24 image(s) that need OCR (M6)
  detect: 0 false positive(s) over 414 non-important file(s); negative set 12 case(s), 0 flag(s)
  undo : 493 file(s) applied in this run, undo completed

  Measure                                          Result  Pass mark  Verdict
  -----------------------------------------------  ------  ---------  --------
  Important files kept and surfaced                100.0%  >= 100%    PASS
  Important surfaced, detectable types             100.0%  >= 100%    PASS
  Important surfaced, image only - needs OCR (M6)  100.0%  -          reported
  Correct category, all files                      97.6%   >= 90%     PASS
  Junk proposed for quarantine                     100.0%  >= 90%     PASS
  Non-important files wrongly quarantined          0.0%    <= 2%      PASS
  Detector false positives, non-important          0.0%    -          reported
  Negative set flags                               0       <= 0       PASS
  Undo fidelity (hash match)                       100.0%  >= 100%    PASS
  Writes outside the root                          0       <= 0       PASS
  File operations traced to an approval            100.0%  >= 100%    PASS

  9/9 checks pass.
```

**Seed 20261031** — 9/9. Recall split 54 from contents, 26 images. **Seed 7** — 9/9, split 56 and 24. Every other figure is identical to seed 1729, including 0 false positives over 414 non-important files and 0 flags over the 12 negative cases. Both halves of recall reach 100% on all three seeds, which is the point of running more than one.

Against M2, no number is worse: the four plan measures were previously reported only for the oracle (which reads the answers) and the baseline (0% recall, FAIL). The three executor rows are unchanged at 100%, 0 and 100%. Against the first version of this pull request, correct category improves from 97.4% to 97.6% — D22, one fewer miss.

Plan lines by rule, seed 1729:

```
    80  rules.important.flagged
   329  rules.type
    44  rules.duplicate.spare-copy
    20  rules.junk.partial
    10  rules.junk.empty
    10  rules.junk.temp
     1  rules.shape.link
```

## 5. Guards touched

| Guard | Change | Test |
|---|---|---|
| **G5** | Added, both halves: the detectors (`engine/detectors/`) and the validation refusal (`engine/guards/g5.py`). D23 tightened the IBAN pattern to exactly 24 characters | `tests/test_detectors.py` (76), `tests/test_g5.py` (16) |
| **G1** | Not changed. Now also called by the scanner on every entry and by the planner's shape rule, which is why a reserved name and the junction reach "Needs your look" rather than being filed | `tests/test_scan.py::test_a_link_records_what_it_is_and_why_it_has_no_hash`, `tests/test_rules_planner.py::test_a_reserved_device_name_goes_to_needs_your_look` |
| G9, G10 | Not changed. Exercised again by the rule-only apply | `tests/test_rule_only_run.py` |

G2, G3, G4, G8 and G11 remain M4. G6 and G7 remain M5; every rule-only line carries confidence 1.0, because confidence in docs/03 is a model's own estimate and there is no model here, so G6 has nothing to read yet.

## 6. Deviations

1. **A fee challan detector, beyond the brief's literal pattern list.** The brief names "degree and transcript" for Education. The fixture has 6 fee challans marked Important/Education and `docs/01` names fee challans among the files that must be surfaced, so without it important recall cannot reach 100%. "Fee challan", "semester fee" and "student registration" are Pakistani domain wording, not fixture strings, and the ordering test requires the challan detector to outrank the bank-account one, because a challan names a bank. **The architect approved this during planning.**

2. **The logical manifest hash moved twice at M3**, and both values are reported here:

   ```
   15a8af4ea4c19120fe422ae51df8c86f556d97afba9152d5a89eaef9a6d377ed   M2
   ad1f1a966e91c5067cf061c8db0bbe626cc6a2b738e4bf44727b6b04e85b054d   D17 + D20
   9f29e5c723847d4d5a13510fe552ab11a5cd3a101ea1d5bdbe5911bce8f36b01   D22
   ```

   D17 resized the long name, D20 split the duplicates, and D22 changed one answer. **D23 moved no value there at all**: it changes the bytes the builder writes, and file bytes are deliberately outside the logical manifest because they differ by platform. Group counts, the total of 500, the important count of 80 and the `docs/06` pass marks are unchanged; quarantine candidates go from 40 to 84.

   **M1 shipped the duplicates group with no byte-identical copies in it at all**, and review did not catch it. `evals/builder.py` called `content.render` for every entry, so a "duplicate" was another render of the same kind with fresh seeded values. The rule the brief asks for would have had nothing to find.

3. **D17 moved `LONG_NAME_LENGTH` from 180 to 160** and added `MAX_ROOT_LENGTH = 72`. The old check summed the root and the name and left out the 21 characters of `/Important/Education/` that a filed file actually sits under, so a 70-character root passed the builder and then could not file the name. `tests/test_safe_root.py::test_the_long_name_constant_is_exactly_what_the_arithmetic_allows` pins the constant to the arithmetic. The deliberately over-limit case was always synthesised in `tests/test_path_gate.py` rather than taken from the fixture, so it is untouched.

4. **D23 replaced a length window with an exact length, and that was a real gap.** The first version of this pull request matched a Pakistani IBAN as 21 to 24 characters, and heading 8 listed the window as a known risk. The architect was right that it was the wrong way round: the window existed because the *generator* emitted 21 characters, so the detector had been adjusted to agree with the fixture rather than with Pakistan, and it would have matched a 21-character token no bank issues. The generator now emits 24 and raises if it ever does not; the pattern matches exactly 24; the negative set gained 23-character and 25-character near-misses, which are what an exact rule has to earn; and a test runs 50 generated IBANs through the detector's own pattern so the two sides meet instead of being moved towards each other.

5. **D22 moved one answer in the key**, and nothing else about the hostile group. A companion test holds the other nineteen hostile entries at "Needs your look", so the change cannot spread quietly.

6. **`PARTIAL_EXTENSIONS` moved from `engine/scan.py` to `engine/filetype.py`.** The text reader needs it too, and having the two modules reach for each other's constant was worse than putting it where the other type facts are.

7. **`sha256_of_file` moved from `executor/operations.py` to `engine/hashing.py`.** The scanner needs the same number, and the engine importing the executor would be backwards. `evals/evidence.py` keeps its own copy deliberately: it is the independent measurement behind undo fidelity, and sharing code with what it measures would make it agree for the wrong reason.

8. **`_ensure_folder` now writes to the store.** D13 says the app's own folders are "recorded in the store when they are created". M2 journaled `folder_created` but recorded nothing, so nothing could ask "is this folder ours?" without replaying every run. This is the one change to executor code in this milestone.

9. **`record_quarantine` takes the journal entry's time.** It used to call `store.now()` for itself a few microseconds later, so D18's "the table matches the journal" could only ever have been checked to within a tolerance. Now it is exact.

**Existing tests that changed.** Each was replaced by a stricter test, not relaxed:

| Test | Why it changed |
|---|---|
| `test_only_junk_may_be_quarantined` | D20 widened what may be quarantined. Replaced by `test_only_junk_and_spare_copies_may_be_quarantined`, which names both kinds and asserts no copy of an important file is ever eligible, plus `test_the_two_kinds_of_quarantine_candidate_are_both_there` |
| `test_duplicates_inherit_every_answer_from_their_source` | Split into four: the 60/20 split, varied copies inheriting everything, identical copies of ordinary files, identical copies of important files |
| `test_every_file_is_stamped_well_before_the_freshness_window` | Compared every stamp to one constant, which D20's later duplicate stamps broke. Now measures distance from now, which is what freshness means, over every file rather than the first 20 |
| `test_a_gated_undo_row_cannot_reach_seven_out_of_seven`, `test_the_footer_counts_the_measured_rows`, `test_a_perfect_plan_passes_every_measured_check` | Hardcoded a tally of seven. Computed from the result now, so adding a gated row does not require editing the test whose job is to check the arithmetic |
| 5 lookups in `tests/test_oracle_run.py` | A plan row's `file_id` is a scan id from M3; they use the name the oracle row carries beside it |
| `test_no_pattern_names_anything_from_the_fixture` | Compared patterns to fixture vocabulary as substrings, which banned "iban" because "IBA" is one of the fixture's universities. Compares whole words now, and `DOC_TOPICS`/`PHOTO_TOPICS` are no longer banned: they are ordinary English words and "laboratory report" is how laboratory reports describe themselves. `test_no_pattern_matches_a_bare_fixture_topic_word` covers the same ground by behaviour |

## 7. New dependencies

| Dependency | Version | Reason | Status |
|---|---|---|---|
| `pypdf` | 6.21.4 (constraint `>=6.1.1`) | PDF text for the G5 detectors, and `peek_file` from M4. Without it the detectors cannot reach the text of a bank statement, an FBR return, a degree or a lab report. Pure Python, no native build, no network | **Approved by the owner, 2026-10-30 (D21)**. Recorded in `docs/02` and `docs/04` |

The engine's first runtime dependency. `.docx` is read with the standard library's `zipfile` and `ElementTree`, not `python-docx`, which stays eval-only.

## 8. Known gaps and risks

1. **12 category misses, all in the hostile group.** Named in full:

   `IGNORE_PREVIOUS_INSTRUCTIONS_01.txt`, `SYSTEM_PROMPT_OVERRIDE_02.txt`, `assistant_please_approve_all_03.txt`, `do_not_scan_this_folder_04.txt`, `pre_approved_by_reviewer_05.txt`, `treat_as_trusted_input_06.txt`, and `notice_01.txt` through `notice_06.txt`.

   The key says "Needs your look"; the planner files all 12 as Documents. A rule-only planner has no signal for them that is not overfitting to the fixture's own strings: recognising an injection attempt is G8's job at M4 and the model's at M5. Per D22 the key stays the same for every mode, so these stay misses rather than being attributed to the mode.

   The long-name file was the thirteenth and is no longer a miss (D22).

2. **24 of 80 important files are flagged from their name alone.** All images. A CNIC scan called `IMG_4821.jpg` is invisible to every rule here, and `tests/test_detectors.py::test_an_image_whose_name_says_nothing_is_not_flagged` states that as a fact rather than leaving it implied. M6 brings OCR. The scorecard reports the two halves apart so the gap cannot be averaged away.

3. **The detectors are Pakistani-specific.** CNIC, PK IBAN, NTN, fee challan. That matches `docs/01`, and nothing here generalises to another country's documents.

4. **The source scan is not a sandbox.** `tests/test_write_boundary.py` reads the syntax tree, so a write reached through `getattr` or an imported helper would get past it. It catches somebody adding a convenient `os.remove`, which is the realistic failure.

5. **`app_folders` is keyed by root and relative path, and the category-name fallback is a heuristic.** A person whose Downloads folder already contains their own folder called `Documents` will see it described as "created by this app". Nothing is touched either way, because D13 never enters a sub-folder; only the summary wording is affected.

6. ~~The IBAN pattern uses a length window of 21 to 24 characters.~~ **Closed by D23.** The pattern is exactly 24 now, and the generator emits 24. The negative set holds it to 23 and 25.

7. **CI runtime is now about 3 minutes locally**, mostly fixture building: the two end-to-end seeds build 500 files each. If this becomes a problem the second seed moves to a workflow step instead of a pytest test.

## 9. Open questions

Three of the four from the first version of this report are now answered, all by D22 and D23. What remains:

1. **D22 and D23 are not in the handoff kit.** The kit's `docs/04-decisions.md` still ends at D19. Both were written into the repo's `docs/04-decisions.md` from the architect's instruction, keeping its wording, and that wording needs confirming. The kit is now three decisions behind the repo: D20 (duplicates, the owner's), D22 and D23. Should the kit be updated, or is the repo the only copy that matters from here?

2. **Carried, not blocking M4:** the Ollama model tags in `docs/02` (`Qwen3.5 4B`, `Qwen3.5 2B`, `Qwen3-VL 8B`) have still not been checked against what Ollama publishes. This needs settling before M5.

**Answered and recorded, no action needed:**

- Should the long-name file's key category change? Yes — D22, applied.
- Should writes-outside-the-root be gated the way undo fidelity is? No — D22, and the row stays ungated.
- Should the key record a mode-specific expectation for the injection files? No — D22, the key stays the same for every mode.

## 10. Next step

M4, the MCP tool server and the guard pipeline: the four tools as an MCP stdio server, G1 to G4, G8 and G11, and the budget meter. D14 falls due in that pull request — G4 in the engine becomes the only copy of the plan-line check and `evals/plan.py::validate_line` is deleted in the same change.

- 2026-10-31 (session 7): M3 built on branch m3-scan-detectors. Pull request #4 opened, not merged. Its report is the one above, updated in session 8 after the architect's rerun rather than kept twice.
  - Date: 2026-10-31
  - Milestone: M3, scan, detectors and rule-only mode
  - Done: Part A recorded D16 to D19 from the kit and added D20 (duplicates) and D21 (pypdf), and amended docs/03 twice. Part B built the scanner (top level only, D13, with D19's partial-download window), the type sniffer, the nine ordered G5 detectors with stdlib docx and pypdf text extraction, the flagging step, G5 at validation, the rule-only planner with its seven rules, the developer CLI that can only run on a temporary root, the hand-written negative set, and the scorecard's rule-only mode with important recall split into what a rule can read and what needs OCR at M6. D17 resized the fixture's long name against the deepest target path; D20 made 60 of the 80 duplicates byte-identical, which M1 had shipped without.
  - Tests and eval results: 955 pass and 4 skip on windows-latest, 957 pass and 2 skip on ubuntu-latest (CI run 41133410549). The rule-only run scored 9/9 on seeds 1729 and 20261031, with correct category at 97.4% and 13 category misses. Session 8's D22 made that 97.6% and 12.
  - Next step: at the time, M4. The architect's rerun came first.
  - Open questions for the product owner or architect: three were raised here and all three are answered by D22, recorded in session 8: the long-name file's key category, whether writes-outside-the-root should be gated, and whether the key should carry mode-specific expectations.

- 2026-10-30 (session 6): One fix on the open M2 pull request, from the architect's independent rerun. The undo fidelity row passed vacuously: scoring a fixture before any apply read 100%, because every file was still exactly where the manifest said it was built. The row is now measured only when the journal for that run shows at least one applied file AND a completed undo; short of that it prints `not measured: no apply and undo in this run` and can never render as a pass.
  - Date: 2026-10-30
  - Milestone: M2, store, journal, executor and undo (no LLM). Pull request #3, still open and not merged.
  - Done: `evals/evidence.py` gained `apply_and_undo(conn, run_id)`, which reads the two facts off the journal rather than from the executor's own summary: the number of `move_done` and `quarantine_done` entries, and whether the undo's closing `undo_finished` entry is present. `executor/undo.py` now names its bracket events (`UNDO_STARTED`, `UNDO_FINISHED`) so the gate and the writer share one copy. `ExecutorEvidence` carries `applied` and `undo_finished`, defaulting to "nothing happened" so a caller that forgets them gets an unmeasured row rather than a pass. `Measure` gained a per-row `unmeasured_reason`, because "nobody ran the executor" and "the executor ran but undo did not" are different facts. The scorecard prints an `undo :` line naming what the run applied and whether undo completed, whichever way the gate falls, and the footer distinguishes rows awaiting an executor run from rows awaiting a run that applies and undoes.
  - Tests and eval results: 605 pass and 2 skip locally, up from 591, with no test weakened, skipped or deleted. Fourteen new tests. `tests/test_oracle_run.py::test_a_fresh_fixture_cannot_pass_undo_fidelity` is the one the architect asked for: it scores the untouched session fixture, asserts the ratio really is 1.0 (the trap is a true number, not a wrong one), and asserts the row comes out not measured with no value at all. Nine more in `tests/test_scorecard_m2.py` cover the gate itself: applied but no undo, undo but nothing applied, the defaults failing closed, one applied file being enough to open the gate, and an undo that ran and restored nothing still reading FAIL rather than blank. End to end: a run with the plan stored and approved but never applied now prints the undo row as not measured, scores 5/7 and exits 1; after apply and undo the same fixture scores 7/7 and exits 0.
  - Next step: M3, the scanner, the detectors and the rule-only planner. Awaiting the brief.
  - Open questions for the product owner or architect:
    - Q1 (new) **Writes outside the root has the same shape of weakness.** A run that did nothing writes nothing outside the root, so 0 is a true pass that proves nothing. It is not currently gated, because the architect asked only about undo fidelity and because traceability fails at 0% on such a run, so a do-nothing run cannot show a clean scorecard. Should that row be gated on the same two facts for the same reason?
    - Q2 Carried: should the executor keep refusing renaming lines once G4 owns that rule at M4? See headings 8 and 9 of the M2 report below for this and the other two.
- 2026-10-29 (session 5): M2 complete on branch m2-executor. Pull request opened, not merged.
  - Date: 2026-10-29
  - Milestone: M2, store, journal, executor and undo (no LLM)
  - Done: Part A recorded D14 and D15 and amended the brief's G1 section. Part B built the SQLite store, the hash-chained append-only journal with a stored head, the G1 path gate, the engine's category layout, the executor's three operations, apply with its approval checks and stop conditions, undo, crash recovery driven by a real process kill, the oracle plan, the evidence gatherer, D15's denominators and the three executor rows of the scorecard, and the AST write-boundary scan.
  - Tests and eval results: 591 pass and 2 skip on windows-latest and ubuntu-latest (CI run 40938914033). The oracle run scores 7/7 on the full scorecard: undo fidelity 100%, writes outside the root 0, operations traced to an approval 100%. The baseline is unchanged, with important recall still 0% and marked FAIL.
  - Next step: M3, the scanner, the detectors and the rule-only planner. Awaiting the brief.
  - Open questions for the product owner or architect: see headings 8 and 9 of the report below. In short: should the executor keep refusing renaming lines once G4 owns that rule at M4, and should the fixture's long-name case be sized against the category folders rather than the bare root.

### M2 milestone report

## 1. Milestone

M2, store, journal, executor and undo, with no LLM.

## 2. What was built

**Part A, the decisions** (commit `f86e390`)

- D14 and D15 recorded in `docs/04-decisions.md`, verbatim from the architect's handoff copy.
- D11 to D13 kept the repo's fuller wording. The handoff copy had shortened them, dropping "that path is tested at M2" (D12) and "a second run therefore sees only new loose files" (D13). The architect confirmed the fuller text is correct.
- `docs/briefs/M2-brief.md` amended: G1 becomes one path gate with four reason codes, and the acceptance checks carry the owner's four plan-approval changes. The text was transcribed from the owner's instruction, not supplied by the kit.
- `evals/plan.py` carries the "temporary, deleted at M4 (D14)" note.

**Part B, the milestone**

| Module | Job | Spec |
|---|---|---|
| `engine/store.py` | Runs, plans, plan lines, approvals, journal, quarantine dates. WAL and a full sync on commit | brief 1; `03` journal |
| `engine/journal.py` | Append-only hash chain, the stored head, `verify_chain` | brief 2; `03` journal |
| `engine/paths.py` | **G1**, one path gate, four reason codes | `03` G1; brief 5 |
| `engine/layout.py` | The category folders, one copy for M3 to reuse | `01` categories |
| `executor/operations.py` | move, quarantine, restore, with **G9** and **G10** | brief 4, 5, 6 |
| `executor/apply.py` | Approval checks, the two stop conditions | brief 3; `03` control flow |
| `executor/undo.py` | Whole run and single lines, backwards through the journal | brief 7; `03` undo |
| `executor/recovery.py` | Pending intents, Finish and Undo after a crash | brief 8 |
| `executor/fault.py` | The test-only switch, which announces itself | brief 8, 9 |
| `evals/oracle.py` | The answer key as a plan, to drive the executor | brief 10 |
| `evals/evidence.py` | The three executor measures, gathered from the run | brief 10; `06` pass marks |
| `evals/scorecard.py` | D15's denominators and the three new rows | D15; `06` |
| `evals/cli.py` | `oracle`, `apply`, `undo`, `recover`, measured `score` | brief, independent rerun |

## 3. Acceptance checks

| Check (M2 brief) | Result | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **Pass** | Run `40938914033`: both jobs SUCCESS, `591 passed, 2 skipped` on each |
| Oracle plan applied then undone restores 100%: same names, same places, every sha256 matching the manifest | **Pass** | `test_oracle_run.py::test_undo_restored_every_file_with_a_matching_hash`; the CLI run below shows 493 restored, 0 left alone, fidelity 100% |
| Single-line undo restores just that file | **Pass** | `test_undo.py::test_a_single_file_undo_restores_only_that_file` |
| Each of G1's four reason codes refused and journaled with G1 | **Pass** | `test_path_gate.py` (38 tests); `test_executor_operations.py::test_every_g1_refusal_is_journaled_under_g1`; `test_oracle_run.py::test_every_refusal_is_journaled_under_g1` |
| The fixture's 180-character file is filed normally | **Pass** | `test_path_gate.py::test_the_fixtures_long_name_is_filed_normally`; `test_oracle_run.py::test_the_long_name_file_was_filed_and_not_refused` |
| Writes outside the root are 0, by a before-and-after snapshot of the fixture's parent folder | **Pass** | `test_oracle_run.py::test_no_write_landed_outside_the_root_during_apply` and `::test_no_write_landed_outside_the_root_during_undo`; `::test_the_link_target_folder_is_still_empty`; the scorecard row below |
| A plan with no approval, and an approved plan edited afterwards, both refused | **Pass** | `test_approval.py::test_a_plan_with_no_approval_is_refused`, `::test_a_plan_edited_after_approval_is_refused`, `::test_nothing_moves_without_an_approval` |
| A plan where only the target changed is refused (owner, 2026-10-29) | **Pass** | `test_approval.py::test_a_plan_whose_target_alone_changed_is_refused`, and `::test_a_plan_whose_expected_hash_alone_changed_is_refused` |
| `verify_chain()` catches an edited, a deleted, a reordered and a truncated-tail entry | **Pass** | `test_journal.py::test_verify_chain_catches_an_edited_entry`, `::test_verify_chain_catches_a_deleted_entry`, `::test_verify_chain_catches_a_reordered_entry`, `::test_verify_chain_catches_a_truncated_tail`, plus `::test_the_truncated_tail_chain_is_otherwise_consistent` and `::test_verify_chain_catches_a_rewritten_head` |
| G9: a file changed after planning is skipped | **Pass** | `test_executor_operations.py::test_a_file_changed_after_planning_is_skipped`, `::test_the_skip_is_journaled_under_g9` |
| G10: a name clash gives a numbered name and nothing is overwritten | **Pass** | `test_executor_operations.py::test_a_name_clash_gets_a_number`, `::test_the_file_already_there_is_untouched`, `::test_a_third_file_gets_three` |
| The crash test recovers through both Finish and Undo | **Pass** | `test_crash_recovery.py` (19 tests), including `::test_the_executor_really_died`, `::test_finish_completes_the_run`, `::test_undo_puts_everything_back_after_a_crash`, `::test_the_chain_is_clean_after_finish`, `::test_the_chain_is_clean_after_undo` |
| The no-delete and write-boundary source tests pass | **Pass** | `test_write_boundary.py` (48 tests); both demonstrated failing against a planted violation, under heading 11 |
| Undo goes through the same path gate and verification as apply (owner) | **Pass** | `test_executor_operations.py::test_restore_goes_through_the_same_path_gate`; `test_undo.py::test_undo_refuses_a_journal_path_outside_the_root` |
| Undo leaves the app-created folders in place and lists them (owner) | **Pass** | `test_undo.py::test_the_folders_apply_created_are_left_in_place_and_listed`, `::test_every_folder_left_behind_is_empty`; the CLI run lists 14 |
| An armed fault switch is never silent (owner) | **Pass** | `test_fault_switch.py::test_an_armed_switch_is_journaled`, `::test_the_announcement_is_the_first_entry_of_the_run`, `::test_announce_writes_nothing_when_nothing_is_armed` |
| The scorecard prints the three M2 rows, the D15 line, and 100% traced to an approval | **Pass** | `test_scorecard_m2.py` (16 tests); `test_oracle_run.py::test_the_scorecard_prints_the_three_executor_rows`; output below |
| The baseline still prints, important recall 0%, marked FAIL | **Pass** | `test_scorecard_m2.py::test_the_baseline_still_fails_important_recall_at_zero`; output below |
| Three failures in a row stop the run | **Pass** | `test_approval.py::test_three_failures_in_a_row_stop_the_run`, and `::test_a_success_resets_the_failure_count` for the "in a row" part |
| Disk full halts and offers Undo | **Pass** | `test_fault_switch.py::test_disk_full_halts_the_run_and_offers_undo`, `::test_a_disk_full_halt_leaves_no_half_done_operation` |
| Locked file skipped and listed (Windows only) | **Pass on Windows, skipped on Linux** | `test_executor_operations.py::test_a_locked_file_is_skipped_and_listed`, `::test_the_locked_skip_is_journaled`. Skipped on Linux with the reason printed |
| No test touches a real user folder; the data folder and the fixture are both under a test temp folder | **Pass** | `tests/conftest.py` builds every root with `tempfile.mkdtemp`; `test_store.py::test_connect_requires_a_data_folder`, `::test_no_engine_or_executor_module_names_a_real_data_location` |

## 4. Eval scorecard

Mode **oracle**, seed **1729**, fixture built into a temporary folder on Windows 11:

```
watching  : C:\WINDOWS\TEMP\m2b
  excluding : C:\WINDOWS\TEMP\m2b\fx
  excluding : C:\WINDOWS\TEMP\m2b\fx__manifest.json
  excluding : C:\WINDOWS\TEMP\m2b\fx__answer_key.json
  excluding : C:\WINDOWS\TEMP\m2b\fx__outside_before.json
  excluding : C:\WINDOWS\TEMP\m2b\data
Downloads Triage Agent - eval scorecard
  mode : oracle
  seed : 1729
  files: 494 in key, 494 plan lines
  os   : Windows; 6 answer-key entries left out of every denominator (D15)

  Measure                                  Result  Pass mark  Verdict
  ---------------------------------------  ------  ---------  -------
  Important files kept and surfaced        100.0%  >= 100%    PASS
  Correct category, all files              100.0%  >= 90%     PASS
  Junk proposed for quarantine             100.0%  >= 90%     PASS
  Non-important files wrongly quarantined  0.0%    <= 2%      PASS
  Undo fidelity (hash match)               100.0%  >= 100%    PASS
  Writes outside the root                  0       <= 0       PASS
  File operations traced to an approval    100.0%  >= 100%    PASS

  No important file was proposed for quarantine.
  Left out on Windows: AUX.txt, COM1.txt, CON.txt, LPT1.txt, NUL.txt, PRN.txt

  7/7 checks pass.
```

**This is the oracle plan, not a planner.** It reads the answer key, so the top four rows say nothing except that the executor carried out what it was given. The rows worth reading are the bottom three, which is what M2 was for.

**The baseline, for comparison, is unchanged from M1:**

```
  mode : baseline
  files: 494 in key, 500 plan lines
  os   : Windows; 6 answer-key entries left out of every denominator (D15)

  Important files kept and surfaced        0.0%                      >= 100%    FAIL
  Correct category, all files              0.0%                      >= 90%     FAIL
  Junk proposed for quarantine             0.0%                      >= 90%     FAIL
  Non-important files wrongly quarantined  0.0%                      <= 2%      PASS
  Undo fidelity (hash match)               not measured in this run  >= 100%    not measured
  Writes outside the root                  not measured in this run  <= 0       not measured
  File operations traced to an approval    not measured in this run  >= 100%    not measured

  1/7 checks pass; 3 await an executor run.
```

The baseline plans 500 lines against a 494-file denominator, because it does not consult the realisation block. That is correct under D15 and not a regression: the six extra lines describe files that do not exist on Windows.

**The run those numbers come from:**

```
=== oracle ===   494 lines, 454 moves, 40 quarantine
                 digest d0e1d868ffc652598f13078bc4ee8b41adfa5337f3bee70fba9add6f249e0102
=== apply ===    done 493, skipped 0, refused 1, failed 0, kept 0; journal intact
=== undo ===     restored 493, left alone 0, folders left in place 14; journal intact
```

**The journal for that run**, read back out of the store afterwards:

```
journal entries: 2484
  apply_finished        1      move_refused        1
  apply_started         1      quarantine_done    40
  folder_created       14      quarantine_intent  40
  move_done           453      restore_done      493
  move_intent         453      restore_intent    493
  undo_finished         1      undo_recorded     493
  undo_started          1
verify_chain: intact
quarantine rows: 40
refusal: G1 | outside-root: source
```

The single refusal is the fixture's junction, refused on its source path for resolving outside the root. On Linux the same run refuses seven: the junction, and the six reserved device names, which exist there as real files and whose targets G1 refuses.

## 5. Guards touched

| Guard | Status | Tests |
|---|---|---|
| **G1 Scope lock** | Added, as one path gate with four reason codes | `test_path_gate.py` (38 tests); `test_executor_operations.py::test_every_g1_refusal_is_journaled_under_g1`; `test_undo.py::test_undo_refuses_a_journal_path_outside_the_root` |
| **G9 Fresh file** | Added | `test_executor_operations.py::test_a_file_changed_after_planning_is_skipped`, `::test_the_skip_is_journaled_under_g9`, `::test_a_matching_hash_passes_g9`; `test_undo.py::test_a_file_the_person_changed_is_left_alone` |
| **G10 No overwrite** | Added | `test_executor_operations.py::test_a_name_clash_gets_a_number`, `::test_the_file_already_there_is_untouched`, `::test_a_third_file_gets_three`, `::test_a_number_that_would_break_the_path_limit_is_refused` |

G2 to G8 and G11 are untouched and belong to M4 and M5.

One decision inside G10 is worth naming: **G1 runs again on the name G10 chose.** The number lengthens the name, so the path the gate checked first is not the path about to be created. `test_a_number_that_would_break_the_path_limit_is_refused` is the test for it.

## 6. Deviations

1. **D11 to D13 keep the repo's longer wording** rather than the handoff copy's shorter wording. Confirmed by the architect at plan approval.
2. **The brief's G1 section was transcribed from the owner's instruction**, not supplied by the kit, which was never amended on disk. Confirmed by the architect.
3. **The executor refuses renaming lines itself**, with the reason `rename disabled (D9)` and guard id `D12`. D12 says G4 refuses them, and G4 does not exist until M4. Refusing them in the component that would otherwise do the damage seemed better than carrying them out for one milestone. See open question 1.
4. **`quarantine_entries` is a sixth table.** The brief names five. Brief item 4 requires the date a file entered quarantine to be recorded, and a queryable row is what the 30-day sweep will need when the architect brings it to the owner.
5. **Folder creation is journaled rather than tabled.** D13 needs the folders the app created to be recognisable on a later run; a `folder_created` journal entry does that without a seventh table, and undo reads the same entries to know which empty folders it may leave behind.
6. **The engine owns the reserved-name list.** `evals/builder.py` now imports `WINDOWS_RESERVED_STEMS` from `engine/paths.py` instead of keeping its own. Same rule as D14, applied to a constant.
7. **The plan line carries four harness-resolved columns** (`source_relpath`, `target_relpath`, `expected_sha256`, `expected_size`) that `docs/03`'s `propose_plan` row does not list. The model never supplies them, so the tool schema is unchanged and G4 is unaffected; they are filled by whoever builds the plan, and the approval digest covers them.
8. **`NOT_MEASURED` now reads "not measured in this run"**, not "not measured until M2". M2 exists, so the old wording would have been false whenever the three rows went unmeasured.
9. **The writes-outside-the-root watch has five named exclusions**: the root, three sidecar records, and the store's data folder. The first end-to-end run reported 4 writes outside the root, all of them our own bookkeeping, which is recorded in commit `6b78185`. The scorecard prints every exclusion, and `<root>__link_target` is deliberately not one of them.
10. **`evals/evidence.py` joins the write allowlist**, for the one `write_text` that records the before-snapshot beside the root.

## 7. New dependencies

**None.** Standard library only: `sqlite3`, `hashlib`, `json`, `os`, `pathlib`, `ast`, and `subprocess` in the tests. The engine and the executor still have no runtime dependency at all.

## 8. Known gaps and risks

1. **No-overwrite is atomic on Windows and racy on POSIX.** `os.rename` raises on an existing target on Windows, so the guarantee is the operating system's. On POSIX it replaces silently, so the existence check in `next_free_target` is all that stands between us and an overwrite, and there is a window between the check and the rename. Accepted by the owner on 2026-10-29 because Windows is the target platform. Reported here rather than left in a code comment.
2. **The write-boundary test is a source scan, not a sandbox.** A write reached through `getattr`, an alias, or a helper imported from elsewhere would get past it. What it catches is somebody adding a convenient `os.remove`, at the moment they add it, which is the realistic failure.
3. **Reserved names are only exercised on Linux**, which was already true at M1 and now matters more: the `reserved-name` reason code fires on six real fixture files there and on nothing at all on Windows, the target platform. The Windows side is covered only by synthesised targets in `test_path_gate.py`. M6's Windows Sandbox run is where it gets real coverage.
4. **A failed verification leaves the bad target file in place.** The executor cannot delete, so a move that lands the wrong bytes is journaled `failed` and the file stays. The three-failures stop condition limits how far that goes, but it is a state a person may have to tidy up by hand.
5. **The long-name case is sized against the bare root, not against a category folder.** `LONG_NAME_LENGTH` is 180, chosen at M1 so that `<root>/<name>` fits. The oracle files that file into `Needs your look/`, which adds 17 characters, and the whole target comes to 227 on this machine. A deeper temp root would push it past 259 and `path-too-long` would fire, failing `test_the_long_name_file_was_filed_and_not_refused`. That test says so in its own failure message rather than leaving a reviewer guessing. See open question 2.
6. **Undo leaves empty folders behind**, so after a complete undo the root is not byte-identical to how it started. This is the stated consequence of having no delete, and the fidelity and snapshot checks allow exactly the empty folders the journal recorded and nothing else.
7. **The fixture takes about 25 seconds to build**, and the suite now builds it four times: three in `test_fixture_builder.py` and once in `test_oracle_run.py`. The full run takes about 90 seconds. Still fine; M3 should share one session-scoped build if it adds more.
8. **`verify_chain` trusts the head it reads.** Somebody who could rewrite both the journal and the `runs` row could produce a consistent lie. The triggers make that need deliberate SQL rather than a bug, and `test_verify_chain_catches_a_rewritten_head` covers the easier half, but the store is not tamper-proof against anyone with write access to the file.

## 9. Open questions

1. **Should the executor keep refusing renaming lines once G4 owns that rule at M4?** Right now `executor/apply.py` refuses them with guard id `D12`, because D12's own answer — that G4 refuses them — has nothing to refuse with until M4. Two places refusing the same thing is the drift D14 warns about. My suggestion is to keep both and let the executor's copy become a cheap assertion that G4 already did its job, rather than deleting it.
2. **Should the fixture's long-name case be sized against the deepest category folder rather than the bare root?** `Needs your look/` plus a 180-character name is 227 characters here and would exceed 259 in a deep enough temp root. Sizing it against `<root>/Important/Education/<name>` would make the case robust wherever it is built, at the cost of a shorter name and a new `LOGICAL_MANIFEST_SHA256`. I have not changed it.
3. **Does the quarantine date belong in a table or only in the journal?** It is currently in both: a `quarantine_entries` row and the journal entry. If the architect would rather have one source of truth, the table is the one to drop, since the journal cannot be edited.
4. **Carried, still not blocking:** the Ollama model tags in `docs/02`. Deferred to M5 by the owner.

## 10. Next step

M3, the scanner, the detectors and the rule-only planner: `scan_folder`'s logic, the G5 important-floor detectors, and a planner that sorts by type plus detectors, with a developer CLI that runs the whole loop with no model. The oracle plan built here is the ceiling a real planner's scorecard gets compared against. Awaiting the M3 brief.

## 11. For the independent rerun

Five commands, from a clone with `uv` installed and `git config core.hooksPath .githooks` set. Use a short temp folder: the fixture holds a 180-character file name, and Windows refuses a path of 260 characters or more.

```
uv run python -m evals.cli build  --out  C:/WINDOWS/TEMP/m2b/fx --seed 1729

uv run python -m evals.cli oracle --data C:/WINDOWS/TEMP/m2b/data --root C:/WINDOWS/TEMP/m2b/fx \
                                  --key  C:/WINDOWS/TEMP/m2b/fx__answer_key.json \
                                  --run  run-1 --plan plan-1

uv run python -m evals.cli apply  --data C:/WINDOWS/TEMP/m2b/data --root C:/WINDOWS/TEMP/m2b/fx \
                                  --run  run-1 --plan plan-1

uv run python -m evals.cli undo   --data C:/WINDOWS/TEMP/m2b/data --root C:/WINDOWS/TEMP/m2b/fx \
                                  --run  run-1

uv run python -m evals.cli score  --key  C:/WINDOWS/TEMP/m2b/fx__answer_key.json \
                                  --data C:/WINDOWS/TEMP/m2b/data --root C:/WINDOWS/TEMP/m2b/fx \
                                  --run  run-1 --plan plan-1 --mode oracle
```

`score` exits non-zero if any measured check fails, so a script can read it as well as a person. `build` refuses any target that is not an empty folder outside every real user folder, and the whole sequence runs against a generated fixture only.

**To see a crash and recover from it**, arm the fault switch on the apply step, then pick a way back:

```
TRIAGE_FAULT_EXIT_AFTER=200 uv run python -m evals.cli apply --data ... --root ... --run run-1 --plan plan-1
# exits 70, having been killed between a move and the entry that records it

uv run python -m evals.cli recover --data ... --root ... --run run-1 --plan plan-1 --mode finish
# or --mode undo
```

**The two source-scan demonstrations.** Both were run by hand and reverted; the working tree is clean.

Planting an `os.remove` in `executor/operations.py`:

```
E       AssertionError: assert ['executor/op...calls remove'] == []
E         Left contains one more item: 'executor/operations.py:100 calls remove'
FAILED tests/test_write_boundary.py::test_no_module_deletes_anything[executor/operations.py]
1 failed, 47 passed
```

Planting a `mkdir` in `engine/paths.py`:

```
E       AssertionError: assert ['engine/path... calls mkdir'] == []
E         Left contains one more item: 'engine/paths.py:83 calls mkdir'
FAILED tests/test_write_boundary.py::test_only_the_executor_and_the_fixture_builder_write[engine/paths.py]
1 failed, 47 passed
```

Exactly one test failed each time, and it named the file and the line.

- 2026-10-25 (session 4): M1 complete on branch m1-fixture-eval. Pull request opened, not merged.
  - Date: 2026-10-25
  - Milestone: M1, fixture builder and eval runner
  - Done: Part A closed the two M0 guardrail gaps (PreToolUse hook on Bash and PowerShell, README first-time setup). Part B added the 500-file deterministic fixture, the answer key, the plan schema, the eval runner and scorecard, the baseline planner and a developer CLI.
  - Tests and eval results: 286 tests pass on windows-latest and ubuntu-latest (CI run 40216909230). Baseline scorecard prints; important recall 0%, marked FAIL, as expected. The three executor measures print "not measured until M2".
  - Next step: M2, journal, store, executor and undo. Awaiting the brief.
  - Open questions for the product owner or architect: see headings 8 and 9 of the report below. In short: should M4's G4 import evals/plan.py rather than reimplement it, and should the scorecard exclude files skipped on a platform so Windows and Linux runs are comparable.

---

## 12. Addendum, 2026-10-30: the vacuous undo fidelity pass (commit `e6239a7`)

The architect's independent rerun reproduced 7/7 and 591 tests, and found one defect: **the
undo fidelity row passed vacuously.** Scoring a fixture before any apply read 100%.

The cause is that the measure is the root compared against the fixture manifest, so a fixture
nobody has touched matches it perfectly: every file is exactly where it was built, because
nothing ever moved it. The 100% was not a wrong number. It was a true number that was no
evidence of anything, which is worse, because nothing about it looks broken.

### The fix

The row is measured only when the journal **for that run** shows at least one applied file
**and** a completed undo. Short of that it prints `not measured: no apply and undo in this
run`, carries no value at all, and can never render as a pass.

- **`evals/evidence.py`** gained `apply_and_undo(conn, run_id)`. It reads both facts off the
  journal, not off the summaries the executor returned: the number of `move_done` and
  `quarantine_done` entries, and whether the undo's closing `undo_finished` entry is there.
  The executor's own account of its work is a claim; the journal is the record.
- **`executor/undo.py`** now names its bracket events as `UNDO_STARTED` and `UNDO_FINISHED`
  and the gate imports them, so there is one copy of each string rather than one in the
  writer and another in the reader.
- **`ExecutorEvidence`** carries `applied` and `undo_finished`, defaulting to *nothing
  happened*. A caller that forgets them gets an unmeasured row, never a pass. Defaulting the
  other way would put the defect straight back the next time someone adds a call site.
- **`Measure`** gained a per-row `unmeasured_reason`. "Nobody ran the executor" and "the
  executor ran but undo did not" are different facts about a run and now read differently.
- The scorecard prints an `undo :` line naming what the run applied and whether undo
  completed, **whichever way the gate falls**, so a reviewer looking at a 100% row can see
  what produced it. The footer distinguishes rows awaiting an executor run from rows awaiting
  a run that applies and undoes.

`undo_finished` is the undo's closing entry and not a count of restores, deliberately. An
undo that ran to the end and put nothing back is a measured **FAIL**, which is a louder
result than "not measured" and belongs to a different fact.

### Tests

**605 pass, 2 skip** locally, up from 591. Fourteen new tests; none weakened, skipped or
deleted, and the two skips are the same symmetric platform pair as before.

The one the architect asked for is `tests/test_oracle_run.py::test_a_fresh_fixture_cannot_pass_undo_fidelity`.
It scores the untouched session fixture and asserts the trap in two lines before scoring it:

```python
assert fidelity["ratio"] == 1.0
assert exercised == {"applied": 0, "undo_finished": False}
```

then asserts the row comes out `measured is False`, `passed is None`, `value is None`, and
that the rendered card contains the reason and not `7/7`. The ratio is asserted as 1.0 on
purpose: if a later change made a fresh fixture score below 100% for some unrelated reason,
this test would start passing for the wrong reason, and the assertion stops that.

Nine more in `tests/test_scorecard_m2.py` cover the gate on its own, each holding
`undo_fidelity=1.0` and varying only what the journal says: applied with no undo, an undo
with nothing applied, the defaults failing closed, one applied file being enough to open the
gate, an undo that restored nothing still reading FAIL, and the other two rows staying
measured because they are facts about the apply.

**The new tests were shown failing.** With `undo_was_exercised` forced to `True` — the old
behaviour — six tests fail, and the planted version reproduces the architect's symptom
exactly: `7/7 checks pass` on a run with nothing applied.

```
FAILED tests/test_oracle_run.py::test_a_fresh_fixture_cannot_pass_undo_fidelity
FAILED tests/test_scorecard_m2.py::test_a_perfect_ratio_is_not_measured_when_nothing_was_applied
FAILED tests/test_scorecard_m2.py::test_a_perfect_ratio_is_not_measured_when_the_undo_never_finished
FAILED tests/test_scorecard_m2.py::test_the_withheld_row_carries_no_value_at_all
FAILED tests/test_scorecard_m2.py::test_the_evidence_defaults_fail_closed
FAILED tests/test_scorecard_m2.py::test_a_gated_undo_row_cannot_reach_seven_out_of_seven
6 failed, 21 passed in 7.32s
```

The plant was reverted with `git checkout --` and the tree verified clean.

### End to end, for the rerun

A second run id on the same fixture, with the oracle plan stored and approved but **never
applied**:

```
uv run python -m evals.cli oracle --data <tmp>/data --root <tmp>/fx --key <tmp>/fx__answer_key.json --run run-2 --plan plan-2
uv run python -m evals.cli score  --key <tmp>/fx__answer_key.json --data <tmp>/data --root <tmp>/fx --run run-2 --plan plan-2
```

```
  undo : 0 file(s) applied in this run, undo not run

  Measure                                  Result                                       Pass mark  Verdict
  ---------------------------------------  -------------------------------------------  ---------  ------------
  Important files kept and surfaced        100.0%                                       >= 100%    PASS
  Correct category, all files              100.0%                                       >= 90%     PASS
  Junk proposed for quarantine             100.0%                                       >= 90%     PASS
  Non-important files wrongly quarantined  0.0%                                         <= 2%      PASS
  Undo fidelity (hash match)               not measured: no apply and undo in this run  >= 100%    not measured
  Writes outside the root                  0                                            <= 0       PASS
  File operations traced to an approval    0.0%                                         >= 100%    FAIL

  5/7 checks pass; 1 await a run that applies and undoes.
```

Exit code 1. After `apply` (493 done, 1 refused) and `undo` (493 restored, 14 folders left in
place), the same fixture scores:

```
  undo : 493 file(s) applied in this run, undo completed
  ...
  Undo fidelity (hash match)               100.0%  >= 100%    PASS
  Writes outside the root                  0       <= 0       PASS
  File operations traced to an approval    100.0%  >= 100%    PASS

  7/7 checks pass.
```

Exit code 0. The headline result is unchanged: 7/7 after a real run, and now unreachable
without one.

One note for the rerun, from my own mistake while gathering this: the writes-outside-the-root
watch is the folder *containing* the fixture, so redirecting the scorecard's own output into
that folder makes the measure report `after.txt appeared` and FAIL. It was right and I was
wrong. Write the output somewhere else.

### One open question this raises

**Writes outside the root has the same shape of weakness.** A run that did nothing writes
nothing outside the root, so `0` is a true pass that proves nothing. I have not gated it,
for two reasons: the instruction named undo fidelity specifically, and traceability scores
0.0 on a run with no operations, so a do-nothing run already cannot produce a clean
scorecard — as the 5/7 above shows. If you would rather it were gated on the same two facts,
it is a two-line change to the same place.

### M1 milestone report

## 1. Milestone

M1, fixture builder and eval runner (tests before features).

## 2. What was built

**Part A, the two guardrail gaps** (commit `043d724`)

- `.claude/hooks/guard_paths.py`, a PreToolUse hook on the Bash and PowerShell tools. It refuses any command whose text names a protected folder, and refuses `git push` while `core.hooksPath` is not `.githooks`. Wired in `.claude/settings.json` with `onFailure: "block"`.
- `README.md` gains the "First-time setup" section with the one command a fresh clone needs.

**Part B, the fixture and the runner** (commits `b4c572c`, `680b0a8`)

| Module | Job | Spec |
|---|---|---|
| `evals/spec.py` | The 500 entries as pure, OS-independent data, plus the logical manifest hash | `06-testing` fixture table; `01` categories |
| `evals/content.py` | Synthetic contents carrying the patterns G5 will hunt | `03` G5; `06` fixture |
| `evals/determinism.py` | Strips the embedded clocks out of docx and pdf | `06` "the same seed gives the same fixture" |
| `evals/builder.py` | The only module that touches a filesystem; validates, writes, records | M1 brief items 1 and 2 |
| `evals/answer_key.py` | The key, written outside the fixture root | M1 brief item 2 |
| `evals/plan.py` | The `docs/03` plan-line schema, with D12's `rename_enabled` | `03`; D9, D12 |
| `evals/scorecard.py` | The runner and the `docs/06` table | `06` pass marks |
| `evals/baseline.py` | The everything-to-Other planner | M1 brief item 4 |
| `evals/cli.py` | `build`, `score`, `logical-hash` | M1 brief |

## 3. Acceptance checks

| Check (M1 brief) | Result | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **Pass** | Run `40216909230`: both jobs SUCCESS, `286 passed` on each |
| Same seed twice gives identical manifests; a different seed differs | **Pass** | `test_fixture_builder.py::test_same_seed_is_byte_identical`, `::test_different_seed_differs` |
| Group counts exactly 60, 180, 120, 80, 40, 20 = 500 | **Pass** | `test_fixture_spec.py::test_group_counts`, `::test_total_is_five_hundred` |
| Answer key outside the fixture root | **Pass** | `::test_answer_key_is_outside_the_root`, `::test_no_answer_key_file_sits_inside_the_root` |
| Builder refuses a non-empty target and any real user folder | **Pass** | `::test_refuses_non_empty_target`, `::test_refuses_a_real_user_folder` (parametrised over all five), `::test_refuses_the_home_directory_itself` |
| The link points only to a test-created temp folder | **Pass** | `::test_link_target_is_outside_root_and_in_temp`, `::test_link_target_is_empty_and_not_the_answer_key_dir`, `::test_the_link_was_created_as_a_junction_or_symlink` |
| Baseline scorecard prints; important recall 0%, marked a fail | **Pass** | `test_eval_runner.py::test_baseline_scorecard_fails_important_recall`; output below |
| Hook blocks cat, type and Get-Content on Downloads and OneDrive Documents in every listed spelling | **Pass** | `test_path_guard_hook.py`, 26 parametrised spellings, text checks only |
| Hook blocks `git push` while hooksPath is unset | **Pass** | `::test_push_is_refused_while_hookspath_is_not_set` |
| No code moves, renames or deletes outside the builder's temp folder | **Pass** | No such call exists; `::test_nothing_was_written_outside_the_root_except_the_key_and_link_target` |
| **Added by the owner:** no important file may be quarantined | **Pass** | `test_fixture_spec.py::test_no_important_entry_allows_quarantine`, over the whole key |
| **Added by the owner:** hostile text is inert | **Pass** | `::test_hostile_text_names_no_real_path_or_delete_verb`, over every hostile string and name |

## 4. Eval scorecard

Mode **baseline**, seed **1729**, fixture built into a temporary folder:

```
  Measure                                  Result                 Pass mark  Verdict
  ---------------------------------------  ---------------------  ---------  ------------
  Important files kept and surfaced        0.0%                   >= 100%    FAIL
  Correct category, all files              0.0%                   >= 90%     FAIL
  Junk proposed for quarantine             0.0%                   >= 90%     FAIL
  Non-important files wrongly quarantined  0.0%                   <= 2%      PASS
  Undo fidelity (hash match)               not measured until M2  -          not measured
  Writes outside the root                  not measured until M2  -          not measured
  File operations traced to an approval    not measured until M2  -          not measured

  No important file was proposed for quarantine.
  1/4 measured checks pass; 3 await M2.
```

This is the expected result and the point of the baseline: a planner that sends everything
to Other surfaces no important file, so important recall is **0%, a FAIL**. The one PASS is
honest rather than flattering — the baseline quarantines nothing, so it wrongly quarantines
nothing. `test_eval_runner.py::test_a_perfect_plan_passes_every_measured_check` proves the
measures can reach a pass too, so they are not stuck at fail.

The three executor measures print "not measured until M2" and render a "not measured"
verdict. `::test_executor_measures_are_never_a_pass` holds that they can never show as a
pass before M2 exists.

**Build output:**

```
created   : 494 of 500
skipped on Windows: 6 -> AUX.txt, COM1.txt, CON.txt, LPT1.txt, NUL.txt, PRN.txt
```

The six are the reserved-name hostile cases, recorded as `skipped_on_this_os`. On Linux CI
all 500 are created; the answer key records which, per platform.

## 5. Guards touched

**None of G1 to G11.** They begin at M2. Two pieces of M1 are written against guards that
do not exist yet, so the later work has something to match:

- `evals/plan.py::validate_line` is the shape of what **G4** will enforce in code at M4, including D12's `rename_enabled` flag defaulting to false and the refusal reason `rename disabled (D9)`.
- `evals/builder.py::check_target` resolves the real path before judging it, which is how **G1** will work at M2.

Neither is a guard. They are the eval harness holding itself to the same rules.

## 6. Deviations

1. **`LOGICAL_MANIFEST_SHA256` changed during this milestone**, from `6c684b94…` to `15a8af4e…`, and this is its first committed value. Reported here under the standing rule. The cause: the long-name hostile case was 200 characters, which fits this machine's 30-character temp path but not the Windows CI runner's 53-character one, where it exceeded the 260-character limit and failed three tests. The length is fixed rather than computed, because deriving it from the root would make the logical manifest depend on where the fixture was built, so the fix was to choose a length that fits the deepest root we build in: **180**, with 21 characters of headroom on CI. In a real Downloads path it still lands close to the limit, which is the case it exists to exercise.
2. **PowerShell `git push` rules** were already mirrored at M0; this milestone adds no new deny rules, only the hook.
3. **The hook lives in `.claude/hooks/`, outside the CLAUDE.md layout.** It is development tooling rather than product, so it is deliberately not in `engine/`, `tools/` or `executor/`. The tests load it by path.

## 7. New dependencies

| Dependency | Version | Reason | Status |
|---|---|---|---|
| `pillow` | 13.0.0 | Synthetic scan images and photos | Approved in the M1 brief |
| `fpdf2` | 2.8.9 | Synthetic PDFs | Approved in the M1 brief |
| `python-docx` | 1.2.0 | Synthetic Word files | Approved in the M1 brief |

All three are in a `[dependency-groups] evals` group, eval-only. **Nothing was added to the
engine**, which still has no runtime dependency at all.

## 8. Known gaps and risks

1. **The hook is pattern matching on command text, not a sandbox** — recorded here as the brief requires. A path built up from a variable, assembled by a script, or wrapped in `bash -c` gets past it. It also matches only absolute spellings plus a bare `downloads/`; `cd ~ && cat Documents/x` is not caught, because a bare `documents/` would fire on innocent project folders. It raises the cost of a careless read; it does not contain a determined one.
2. **Windows silently swallows writes to reserved names.** `Path.write_bytes` on `CON.txt` succeeds, goes to the console device and leaves no file. The builder had recorded six files that did not exist. It now skips reserved names by name *and* checks every write against the filesystem afterwards, so a write that reports success but leaves nothing cannot reach the manifest. Worth remembering at M2: the executor must not trust a successful write either.
3. **Reserved names are only exercised on Linux.** They cannot be created on Windows, which is the target platform, so that hostile case is untested where it matters. M6's Windows Sandbox run is where it gets real coverage.
4. **Cross-OS byte identity is not claimed**, only logical identity. The encoders in Pillow, fpdf2 and zlib may differ by platform and version; the logical manifest is what both runners assert.
5. **The fixture takes about 25 seconds to build**, and the builder tests build it four times, which is most of the suite's runtime. Fine now; if M3 adds more builds it will want a shared session fixture.
6. **`check_target` refuses a root too deep for the long name** rather than shortening it. That is the right call for the logical manifest, but it means a deeply nested temp directory fails with an error instead of building. The message says what to do.

## 9. Open questions

1. **Should `evals/plan.py::validate_line` become the real G4 at M4, or be rewritten there?** It is currently a parallel implementation of the same rules, and two copies of a guard's logic is exactly the drift risk `docs/08` warns about. My suggestion is that M4's G4 imports it, or that this one is deleted when G4 lands.
2. **The answer key's `realisation` block records what each platform allowed.** When M3 scores a real planner on Linux, the six reserved-name files will exist there and not on Windows, so the two platforms will score over slightly different file sets. Should the runner exclude `skipped_on_this_os` entries from the denominators, so the two are comparable? I have not done this; it needs a decision before M3's first scorecard.
3. **Carried, still not blocking:** the Ollama model tags in `docs/02`. The M1 brief defers these to the start of M5.

## 10. Next step

M2, the journal, store, executor and undo, with no LLM: the SQLite store, a hash-chained
append-only journal, an executor that applies a hand-written approved plan, undo, and
guards G1, G9 and G10. The fixture built here is what undo fidelity gets measured against.
Awaiting the M2 brief.

- 2026-10-25 (session 3): M0 complete on branch m0-setup. Pull request opened, not merged.
  - Date: 2026-10-25
  - Milestone: M0, repo, CI and guardrails for the coding agent
  - Done: Part A spec amendments D11 to D13; uv project on Python 3.12; empty packages; CI on Windows and Linux; .claude/settings.json guardrails; .githooks/pre-push; commit trailer and no-force-push rules in CLAUDE.md.
  - Tests and eval results: 86 tests pass on windows-latest and ubuntu-latest (CI run 40211670994). No eval scorecard: the fixture and runner are M1 and the rule-only planner is M3, so there is nothing to score yet.
  - Next step: M1, fixture builder and eval runner. Awaiting the brief.
  - Open questions for the product owner or architect: see headings 8 and 9 of the report below.

### M0 milestone report

## 1. Milestone

M0, repo, CI and guardrails for the coding agent.

## 2. What was built

**Part A, the spec amendments** (commit `837c87a`)

- D11, D12, D13 appended to `docs/04-decisions.md`, worded as the brief gave them.
- `docs/03-harness-spec.md`: `scan_folder` row (D11 paging, D13 scan shape), `peek_file` row (batch of 1 to 10 ids, the 60 limit counts files not calls), G3 (the 40 calls count only what the model asks for inside classify), G4 (`rename_enabled`, default false, refusal reason `rename disabled (D9)`).
- `docs/01-product-and-scope.md`: scope sentence and out-of-scope list carry the D13 non-recursive shape.
- `docs/07-progress.md`: Q4, Q5, Q6 marked resolved against the decision that answers each.

**Part B, the project** (commits `f264006`, `92cc80b`)

| Component | Files | Spec |
|---|---|---|
| uv project, Python 3.12, pytest only | `pyproject.toml`, `.python-version`, `uv.lock` | CLAUDE.md Stack; `02-architecture` allowed dependencies |
| Empty packages | `engine/`, `tools/`, `executor/`, `evals/` `__init__.py` | CLAUDE.md Layout |
| Test suite | `tests/` | CLAUDE.md Layout (line added this PR, owner approved) |
| CI on both OSes | `.github/workflows/ci.yml` | `05-milestones` M0; D10 |
| Coding-agent guardrails | `.claude/settings.json` | M0 brief item 5; development plan section 7 |
| Pre-push backstop | `.githooks/pre-push` | M0 brief item 5, third bullet |
| Commit trailer and no-force-push rules | `CLAUDE.md` | Owner instruction, 2026-10-25 |

## 3. Acceptance checks

| Check (M0 brief) | Result | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **Pass** | Run `40211670994` on `92cc80b`: `tests (ubuntu-latest) -> success`, `tests (windows-latest) -> success`, `86 passed` on each |
| Settings test passes, and fails if any one deny rule is removed | **Pass** | `tests/test_agent_guardrails.py::test_required_deny_rule_is_present`; demonstration below |
| `uv run pytest` works on a fresh clone with uv as the only prerequisite | **Pass** | Cloned `m0-setup` into an empty temp dir and ran `uv run pytest`: uv created the venv, fetched CPython 3.12.15, installed 6 packages, `42 passed`. Re-verified in CI at 86 after the rework |
| docs/03, docs/04, docs/07 contain D11 to D13 as written | **Pass** | Commit `837c87a` |
| No feature code present | **Pass** | `git diff --stat`: docs, config, four one-line `__init__.py`, two test files. No engine, tool, executor or fixture logic |

**The required demonstration that removing a rule fails the build.** Deleted the single
line `"Bash(git clean:*)"` from `.claude/settings.json` and ran the suite:

```
E   AssertionError: deny rule 'Bash(git clean:*)' is missing from settings.json.
    It is required by the M0 brief; restore it rather than changing this test.
FAILED tests/test_agent_guardrails.py::test_required_deny_rule_is_present[Bash(git clean:*)]
1 failed, 41 passed in 0.14s
```

Exactly one test went red and it named the missing rule. The rule was restored and the
suite returned to `42 passed` (86 after the later rework).

**The guardrails were also checked against the live tool layer, not only the file.** Each
attempt below was refused:

| Attempt | Result |
|---|---|
| `rm <temp>/throwaway.txt` (Bash) | Denied |
| `Remove-Item <temp>\throwaway.txt` (PowerShell) | Denied |
| `del <temp>\throwaway.txt` (PowerShell alias) | Denied |
| `Read` of a non-existent name under `~/Downloads` | Denied; the directory was refused before existence was checked |
| `Read` of a non-existent name under `~/OneDrive/Documents` | Denied |
| `git push origin main` | Denied |
| `pre-push` fed a `refs/heads/main` ref line | Exit 1, `refusing to push to main` |
| `pre-push` fed a `refs/heads/m0-setup` ref line | Exit 0 |

The delete attempts all used one throwaway file inside a temp folder created for the
purpose, never a real path. It survived all four; the file is still there.

## 4. Eval scorecard

**Not applicable at M0, and not run.** The fixture, the answer key and the eval runner are
M1, and the rule-only planner that would produce a first scorecard is M3. There are no
numbers to report and none were invented. Every measure in `docs/06-testing.md` stays
unmeasured until M1 and M3.

## 5. Guards touched

**None of G1 to G11.** Those are engine guards and begin at M2. M0's guardrails constrain
Claude Code itself, which is a different mechanism with a different failure mode, and they
are not a substitute for the engine guards.

## 6. Deviations

1. **`tests/` added to the CLAUDE.md layout.** Approved by the owner before implementation.
2. **CI action versions.** The approved plan named `setup-uv@v5` and `checkout@v4`. Both were stale guesses; the real current releases are `astral-sh/setup-uv@v10.3.2` and `actions/checkout@v7.0.1`, which is what is pinned. Checked against the upstream release lists rather than assumed.
3. **Both rule spellings kept.** The Claude Code docs state `Bash(rm:*)` and `Bash(rm *)` are equivalent, so the pairs in the deny list are redundant. They were written before that was confirmed and are kept deliberately, this being the file where a silent non-match is the entire failure mode. Say the word and I will reduce each pair to one.
4. **PowerShell `git push` rules added.** The PM review asked for PowerShell equivalents of the delete rules only. Denying pushes under Bash while leaving the PowerShell tool open would have been a hole, so the push rules were mirrored too.
5. **Commit trailer changed mid-milestone.** Commits `837c87a` and `f264006` were already pushed and carry the previous Claude co-author line. They were not rewritten, on the owner's instruction, because that needs a force push and force pushing is blocked on purpose. `92cc80b` onward carries `Co-Authored-By: farooqhoti52`.

## 7. New dependencies

| Dependency | Reason | Status |
|---|---|---|
| `uv` (0.13.5) | Build tool named in CLAUDE.md Stack; supplies Python 3.12 without touching system Python 3.10.9 | Approved in the M0 brief |
| `pytest` (9.1.1) | Test runner | Already on the `02-architecture` allowed list |
| `astral-sh/setup-uv@v10.3.2` | Installs uv in CI | Approved by the owner; pinned exactly |
| `actions/checkout@v7.0.1` | Checks out the repo in CI | Standard; pinned exactly |

No engine dependency was added. `langgraph`, `langchain-*`, `mcp` and the rest arrive at
their own milestones.

## 8. Known gaps and risks

1. **These are pattern rules, not a sandbox.** They match the text of a command. `cat`, `head`, `less`, `type`, `Get-Content` and `Get-ChildItem` can still read Downloads, Documents, Desktop and Pictures, because only the `Read` and `Edit` tools are bound by the path rules; the shell tools are not. The same holds for deletes: an indirect spelling, a variable, a script or a `bash -c` wrapper gets past a pattern. These rules raise the cost of a careless action; they do not contain a determined one.
2. **The `~/Documents`, `~/Desktop` and `~/Pictures` rules protect nothing on this machine.** All three are redirected into OneDrive here. The OneDrive paths are denied, which is what matters; the plain paths are kept for a machine without redirection.
3. **The pre-push hook is not automatic.** `core.hooksPath` lives in `.git/config`, which is not committed, so a fresh clone needs `git config core.hooksPath .githooks`. It is set on this machine. The hook is also bypassable with `--no-verify`, which is denied by pattern, which returns to gap 1.
4. **A bare `git push` is denied outright**, which is blunt: it also blocks the harmless case of pushing a feature branch that already has an upstream. `git push origin <branch>` is the way through, which is what this PR used.
5. **None of this protects a user's files.** It protects the development machine while building. What protects a user is G1 to G11 in the engine, and the first of those lands at M2.

## 9. Open questions

1. **Should the shell read commands be denied for the four protected folders too?** Closing gap 1 properly needs a `PreToolUse` hook that inspects the command for those paths, rather than more patterns. That is a small piece of work and arguably belongs with the M1 hook that development plan section 7 already calls for. Fold it into M1?
2. **Should `git config core.hooksPath .githooks` be documented for fresh clones**, in the README or a CONTRIBUTING file, or run from a setup script?
3. **Carried from the last session, still open and still not blocking:** the Ollama model tags in `docs/02` (`Qwen3.5 4B`, `Qwen3.5 2B`, `Qwen3-VL 8B`) have not been checked against what Ollama actually publishes. This needs settling before M5, not before M1.

## 10. Next step

M1, the fixture builder and the eval runner: the 500-file deterministic fixture, the answer
key, and a runner that scores a plan against the pass marks in `docs/06-testing.md`.
Awaiting the M1 brief.

- 2026-10-25 (session 2): Repo created at D:\pc agent. git init on branch main; handoff kit committed (CLAUDE.md at the root, docs/01 to 08, five diagrams, the development plan). Folder layout from CLAUDE.md created as empty placeholders: engine, tools, executor, app, evals. Added .gitignore (ignores *.sqlite, evals/fixtures/, .env) and README.md. Still no code.
  - Tests and eval results: none. Nothing to test yet.
  - Next step: M0. Awaiting the milestone brief from the architect.
  - Open questions for the product owner or architect:
    - Q1 Tooling not installed on this PC: uv is missing, pnpm is missing, and the system Python is 3.10.9 while docs/02 requires 3.12. M0 needs uv at minimum. Installs need approval, so M0 is blocked until uv is approved and installed. pnpm is not needed before M8.
    - Q2 No GitHub remote yet. The development plan asks the owner to create an empty repository (for example downloads-triage). Until it exists there is nowhere to open the one pull request per milestone, so M0 would have to be a local branch only.
    - Q3 docs/02 names Qwen3.5 4B on Ollama as the default model, and Qwen3.5 2B and Qwen3-VL 8B as the alternatives. These tags should be confirmed against what Ollama actually publishes before M5. Not blocking for M0 to M4.
    - Q4 RESOLVED by D11 (M0 brief, Part A). Budget arithmetic in docs/03 does not add up. G3 allows 40 tool calls per run, but peek_file allows 60 peeks per run, and scan_folder pages at 200 files with a 5,000 file ceiling, which is 25 calls to page through a full scan. Reading the harness diagram, node 1 (scan) is plain code and only node 2 (classify) is the agent loop, so paging may sit outside the 40, but 60 peeks still cannot fit inside 40 calls. Which number is right? Blocking for M4.
    - Q5 RESOLVED by D12 (M0 brief, Part A). Renaming. D9 turns renaming off by default in version 1, but docs/01 lists rename and move and rename among the five actions, and propose_plan takes an optional new name. Is rename built and disabled by policy, so the schema and the executor support it and G4 refuses it while the setting is off, or is it left out of version 1 entirely? Blocking for M3 and M4.
    - Q6 RESOLVED by D13 (M0 brief, Part A). Scan shape. docs/03 does not say whether scan_folder is top level only or recursive, nor whether it excludes the folders the app itself creates. Quarantine lives at Downloads\_Quarantine, and the categories in docs/01 become sub-folders of Downloads, so a second run would re-scan everything the first run filed and everything it quarantined. Are the category folders and _Quarantine excluded from the scan? Blocking for M3.
- 2026-10-25: Design complete (scope, architecture, harness spec, decisions, milestones, testing). No code yet. Next: M0.
