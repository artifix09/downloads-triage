# M10 brief: model choice (local model or a cloud API)

Written by Claude Code at the owner's direction (2026-12-10): "you have to give the choice to user whether to use an API like Grok, Gemini etc. or local LLM", with no money spent by the project ("use all the free tiers and services only"). Decisions D74 to D79. Branch `m10-cloud-model`, cut from `m9-packaging`.

## Goal
The person chooses in Settings: the local model (the default), rule-only, or a cloud model from a fixed list of providers, using their own key, on any plan the provider offers, free tiers included. Nothing leaves the PC until the person has chosen a provider, entered a key and accepted a warning that names the company.

## In scope
- `engine/cloud_providers.py`: the fixed list (D78).
- `engine/cloud.py`: the transport, the model list, the key store and the settings (D78, D79).
- `engine/redact.py`: preview masking (D76).
- G11 tightened (D77).
- `engine/api`: `GET`/`PUT /cloud`, `PUT`/`DELETE /cloud/key`, `POST /cloud/models`; the `cloud` mode.
- The app: the host commands, the bridge, and a Cloud model section in Settings.
- docs/01, 02, 03 and 05 updated.

## Acceptance checks
1. The cloud is off by default, and a run in `cloud` mode with no provider, no key or no consent is rule-only, with the reason.
2. G11 refuses any destination that is not loopback or the chosen provider's own HTTPS host, even with the cloud on.
3. A key put through the API is never returned by any route. It is never in the store, the journal or an event, and on Windows it is stored only DPAPI-encrypted.
4. A cloud batch never holds a file the rules or detectors decided (the important floor), and every preview in it is masked.
5. The transport sends to exactly the provider's URL. It uses no proxy, follows no redirect, never relays the provider's error text, and never puts the key in an exception or the journal.
6. A cloud-mode run through the API, against a fake provider, plans, applies and undoes the fixture with the docs/06 pass marks.
7. The app's page can set and remove the key but never read it. The host checks every field before sending, and the permission tests still pass.

## Out of scope
A custom endpoint URL; streaming; any provider not on the list; a paid service of any kind for the project; a real-provider eval run (it needs the owner's own free key, and is the owner's to run).

## Open questions
- Free tiers change often. The warning states what is generally true (free plans may store, read and train on what is sent) rather than each provider's current terms.
- Some free tiers cap tokens per minute below one batch of about 8,500 tokens. The person sees "the provider's free limit was reached" and the run is rule-only.
