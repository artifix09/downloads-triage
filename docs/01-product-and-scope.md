# 01 Product and scope

## The problem
People's Downloads folders become a junkyard. Important files such as ID card (CNIC) scans, bank statements, degrees, fee challans and contracts are buried among installers, duplicates and half-finished downloads. Finding them is legwork.

## Who it is for
- Version 1: non-technical Windows users. They get a GUI, one button, a plan to review, and Undo.
- Later: technical users through a CLI on the same engine, and small businesses and IT teams through policy packs.

## Scope (one sentence)
The agent sorts and surfaces the files lying directly in one person's Downloads folder on Windows. It never deletes, never runs commands, never reads or writes outside Downloads, and never acts without an approved plan.

The scan is not recursive (D13). Only the loose files in the Downloads root are considered. Sub-folders are never entered and never moved; they are listed in the summary as "folders left as they are". The folders the app itself creates, the category folders and _Quarantine, are recorded when they are created and are always skipped, so a second run sees only new loose files.

## Out of scope for version 1
Other folders, cloud drives, sub-folders of Downloads and their contents, uninstalling apps, disk cleanup, background or scheduled runs, reading whole files (previews only), any network action apart from the model call. The model call stays on this PC unless the person chooses a cloud model in Settings, with their own key, after a warning (D75).

## Categories
Important (with sub-folders Identity, Finance, Education, Legal, Medical, Work), Documents, Images, Video and Audio, Installers, Archives, Other, Needs your look, Quarantine.

## Actions
keep, move, rename, move and rename, quarantine. Nothing else exists.

## What good looks like
- Every important file is found and surfaced (100% recall on the test set).
- Undo restores every file with a matching hash (100%).
- Zero writes outside Downloads, including under hostile file names.
- Real users accept 85% or more of plan lines without edits.
