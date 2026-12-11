# Code signing policy

Windows releases of Downloads Triage are to be signed through the SignPath Foundation's free program for open-source projects. Until the project is accepted, releases are **unsigned**, and Windows Smart App Control blocks them (see "Unsigned builds" below).

Once accepted, every signed release carries this line:

> Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)

## What gets signed
Only files built by this repository's GitHub Actions workflow, from source in this repository:

- the installer, the uninstaller and the desktop app;
- the engine runtime shipped inside the installer: the CPython interpreter and the compiled modules (`.exe`, `.dll`, `.pyd`) of the locked, hash-checked packages in `uv.lock`.

Nothing is signed from a developer's PC, and nothing proprietary is shipped. Every bundled component is open source.

## Team roles
| Role | What it means | Who |
|---|---|---|
| Authors | Trusted committers | [@artifix09](https://github.com/artifix09) |
| Reviewers | Review every change from anyone who is not an author (pull requests) | [@artifix09](https://github.com/artifix09) |
| Approvers | Approve each signing request by hand; every release is approved | [@artifix09](https://github.com/artifix09) |

Everyone in these roles uses multi-factor authentication on GitHub and on SignPath.

## Privacy
This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

In detail:
- **By default, nothing leaves the PC.** The model runs locally through Ollama on 127.0.0.1, or the app sorts by rules alone.
- **Model download.** The first-run check downloads the model through the person's local Ollama, only when the person presses the button.
- **Cloud models.** A cloud model is used only if the person chooses one in Settings, enters their own key and accepts the warning. Even then:
  - only short previews are sent, to that one provider;
  - files the detectors flag as important (ID cards, bank statements and similar) are never sent;
  - ID and account numbers are masked in every preview.
- **No telemetry.** The plan-acceptance figure is shown on screen and is never sent anywhere.

## Unsigned builds
Before signing is in place, Windows Smart App Control blocks the installer outright. Please do not turn Smart App Control off to try the app: once it is off, it cannot be turned back on without reinstalling Windows. Beta testing uses only PCs where it is already off.
