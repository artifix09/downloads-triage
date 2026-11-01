"""The four tools, as plain functions. The MCP server is wiring around these.

docs/03's tool table is the specification and the M4 brief is the detail. Every
one of them is read-only except `propose_plan`, which writes rows to the plan
store and nothing else: no tool in here opens a file for writing, moves
anything, or deletes anything, and `tests/test_write_boundary.py` reads this
package's syntax tree to keep it that way.

## No tool takes a path

The root is fixed by the engine when it launches the server. A file is named by
the scan id it was given, a page by its number, and a plan line by a category
whose folder `engine/layout.py` decides. There is no parameter anywhere in here
that a location could arrive in, which is a stronger statement than refusing a
bad one — and `tests/test_mcp_server.py` checks the published schemas for it.

## What each one is careful about

**scan_folder** reads the pages node 1 stored and never looks at the disk
(D11). A file that appeared since the scan is not in this run, which is what
makes the scan's hashes worth having.

**peek_file** is the only tool that turns an id into a path, so it is the only
one that runs G1. The fixture's junction is listed by the scan and refused
here: the scan already recorded that it leaves the root, and opening it is what
G1 exists to prevent. One bad id does not spoil the batch — the rest are
served, because a model given nothing has no way forward, and every refusal is
journaled.

**read_rules** reads the person's own rules and keep list. They are empty by
default, and they carry no absolute path, because they are bound for a model.

**propose_plan** takes lines and gives back a plan id or refusals. G4 judges
each line's shape before anything is stored, because a line whose action is not
an action is not a plan line yet. Then the rows are written, and G5 runs on the
stored plan: a plan G5 refuses is kept, marked refused, and can never be
approved. That ordering is the architect's, and the reason is that a plan which
would have quarantined somebody's CNIC should be on the record rather than
quietly absent.

The harness fills in every field the model is not allowed to choose: the source
path, the target path, the expected hash and the expected size all come from
the scan row. A hash the model supplied would be a hash it could choose, and
G9 compares against it at apply time.
"""

from __future__ import annotations

from pathlib import Path

from engine import journal, layout, memory, paths, scan as scan_module, store, text
from engine.guards import g4, g5

# What a preview says when the only thing that could read the file is OCR,
# which arrives at M6 (the M4 brief, B.1).
NEEDS_OCR = "needs OCR (M6)"

# The scan fields the model is given. `source_relpath` is deliberately absent:
# for a file in the root it is the name again, and the harness is what needs a
# path.
SCAN_FIELDS = (
    "file_id",
    "name",
    "size",
    "extension_type",
    "sniffed_type",
    "type_conflict",
    "created_at",
    "modified_at",
    "sha256",
    "download_source",
    "link_kind",
)

# The journal event for a preview G1 turned down. Its own name, because a
# refused preview and a refused plan line are different facts about a run.
PEEK_REFUSED = "peek_refused"

# The journal event for a plan line whose target G1 would refuse: a path that
# could not be created, found before the person is shown the plan rather than
# when the executor comes to carry it out.
PLAN_TARGET_REFUSED = "plan_target_refused"


def scan_folder(session, page=1):
    """One page of what node 1 stored. It never rescans (D11)."""
    rows = store.scan_files(session.conn, session.run_id, page_no=page)
    total = len(store.scan_files(session.conn, session.run_id))

    files = []
    for row in rows:
        files.append(
            {
                "file_id": row["scan_id"],
                "name": row["name"],
                "size": row["size"],
                "extension_type": row["extension_type"],
                "sniffed_type": row["sniffed_type"],
                "type_conflict": bool(row["type_conflict"]),
                "created_at": row["created_at"],
                "modified_at": row["modified_at"],
                "sha256": row["sha256"],
                "download_source": row["download_source"],
                "link_kind": row["link_kind"],
            }
        )

    return {
        "page": page,
        "pages": store.scan_page_count(session.conn, session.run_id),
        "total": total,
        "count": len(files),
        "files": files,
    }


def _preview_one(session, scan_id):
    """One file's preview, or a refusal. Never raises."""
    row = store.scan_file(session.conn, session.run_id, scan_id)
    if row is None:
        return {
            "file_id": scan_id,
            "refused": "no such scan id in this run",
        }

    # G1, on every id this tool resolves to a path (the M4 brief, B.2).
    #
    # A link is refused whatever it points at, on the record the scan already
    # made, and the message says so rather than borrowing one of G1's four
    # reason codes: "outside the root" would be a guess about the far end, and
    # the rule is that a link is not followed at all.
    path = Path(session.root) / row["name"]

    if row["link_kind"] is not None:
        refusal = (
            f"{paths.GUARD_ID}: {scan_module.LINK_NOT_FOLLOWED}"
            f" ({row['link_kind']} {row['name']!r})"
        )
    else:
        reason = paths.check_source(session.root, path)
        refusal = None if reason is None else paths.refusal(reason, row["name"])

    if refusal is not None:
        journal.append(
            session.conn,
            session.run_id,
            actor="guard",
            event=PEEK_REFUSED,
            rule_or_guard_id=paths.GUARD_ID,
            input_=scan_id,
            output_=refusal,
            path_before=row["name"],
        )
        return {"file_id": scan_id, "refused": refusal, "text": None}

    extracted = text.extract(
        path,
        name=row["name"],
        extension_type=row["extension_type"],
        sniffed_type=row["sniffed_type"],
    )
    limit = session.policy.peek_chars

    return {
        "file_id": scan_id,
        "text": extracted.text[:limit],
        "truncated": len(extracted.text) > limit,
        "source": extracted.source,
        "error": extracted.error,
        "page_count": text.page_count(
            path,
            name=row["name"],
            extension_type=row["extension_type"],
            sniffed_type=row["sniffed_type"],
        ),
        # Both wait for M6. The fields exist because docs/03 lists them, and
        # they are empty rather than guessed at.
        "ocr_text": None,
        "caption": None,
        "needs_ocr": bool(extracted.needs_ocr),
        "note": NEEDS_OCR if extracted.needs_ocr else None,
    }


def peek_file(session, file_ids):
    """Up to ten files' previews. G1 runs on every id it resolves."""
    return {"previews": [_preview_one(session, scan_id) for scan_id in file_ids]}


def read_rules(session):
    """The person's saved rules and keep list. Empty by default."""
    return memory.saved(session.conn, session.root)


def _plan_id_for(session):
    """This proposal's plan id. The model never chooses one."""
    existing = set(store.plan_ids_for_run(session.conn, session.run_id))
    if session.plan_id not in existing:
        return session.plan_id
    return f"{session.plan_id}-r{len(existing) + 1}"


def _stored_line(session, line, scanned):
    """One plan line, with every harness-owned field filled in from the scan."""
    action = line.get("action")
    category = line.get("category")
    subfolder = line.get("subfolder")
    name = line.get("new_name") or scanned["name"]

    target = (
        None
        if action == "keep"
        else layout.target_relpath(category, name, subfolder=subfolder)
    )

    return {
        "file_id": scanned["scan_id"],
        "action": action,
        "category": category,
        "new_name": line.get("new_name"),
        "reason": line.get("reason"),
        "rule_id": line.get("rule_id"),
        "confidence": line.get("confidence"),
        "source_relpath": scanned["source_relpath"],
        "target_relpath": target,
        "expected_sha256": scanned["sha256"],
        "expected_size": scanned["size"],
    }


def propose_plan(session, lines):
    """Store a plan and return its id, or return the refused lines."""
    known = {
        row["scan_id"]: row
        for row in store.scan_files(session.conn, session.run_id)
    }

    # G4 first, on the lines as they arrived. A line whose action is not an
    # action is not a plan line yet, so nothing is stored for it.
    refusals = g4.check(
        lines, policy_=session.policy, known_file_ids=set(known)
    )
    if refusals:
        g4.record(session.conn, session.run_id, refusals)
        return {
            "refused": [
                {
                    "line_no": refusal.line_no,
                    "file_id": refusal.file_id,
                    "guard_id": g4.GUARD_ID,
                    "problems": list(refusal.problems),
                }
                for refusal in refusals
            ]
        }

    # G1 on the other place a tool turns an id into a path: the target this
    # line would create. The executor checks it too, before every move (M2),
    # but catching it here means a person is never shown a plan with a line in
    # it that could not be carried out. The fixture's 180-character name is
    # the case that matters: it is filable, and one category deeper it would
    # not be.
    # Each line is built once, here, and the same object is both checked and
    # stored: a guard that judged one value and a store that wrote another
    # would be the most embarrassing kind of gap.
    prepared = [_stored_line(session, line, known[line["file_id"]]) for line in lines]

    unfilable = []
    for line_no, row in enumerate(prepared, start=1):
        target = row["target_relpath"]
        if target is None:
            continue
        reason = paths.check_target(session.root, Path(session.root) / target)
        if reason is not None:
            unfilable.append((line_no, row["file_id"], paths.refusal(reason, target)))

    if unfilable:
        for line_no, file_id, refusal in unfilable:
            journal.append(
                session.conn,
                session.run_id,
                actor="guard",
                event=PLAN_TARGET_REFUSED,
                rule_or_guard_id=paths.GUARD_ID,
                input_=file_id,
                output_=f"line {line_no}: {refusal}",
            )
        return {
            "refused": [
                {
                    "line_no": line_no,
                    "file_id": file_id,
                    "guard_id": paths.GUARD_ID,
                    "problems": [refusal],
                }
                for line_no, file_id, refusal in unfilable
            ]
        }

    plan_id = _plan_id_for(session)
    store.create_plan(
        session.conn,
        plan_id,
        session.run_id,
        rename_enabled=session.policy.rename_enabled,
    )

    for line_no, row in enumerate(prepared, start=1):
        store.add_plan_line(session.conn, plan_id, line_no, **row)

    # G5 on the stored plan, which is the only shape it reads. A plan it
    # refuses stays in the store, marked, and can never be approved.
    flagged = g5.check(session.conn, session.run_id, plan_id)
    if flagged:
        store.set_plan_status(session.conn, plan_id, store.PLAN_REFUSED)
        return {
            "plan_id_refused": plan_id,
            "refused": [
                {
                    "line_no": refusal.line_no,
                    "file_id": refusal.file_id,
                    "guard_id": g5.GUARD_ID,
                    "problems": [refusal.reason],
                    "detectors": list(refusal.detector_ids),
                }
                for refusal in flagged
            ],
        }

    return {"plan_id": plan_id, "lines": len(lines)}


# The table the MCP server registers from, and the transport the fast tests
# use. Keyed in `engine/guards/g2.py`'s order, so a tool in one and not the
# other is a failing test rather than a surprise at run time.
HANDLERS = {
    "scan_folder": scan_folder,
    "peek_file": peek_file,
    "read_rules": read_rules,
    "propose_plan": propose_plan,
}


def in_process(session, tool, arguments):
    """Call a tool directly, as a transport for `engine.toolcalls.dispatch`.

    The MCP server is the real transport. This one exists so the guard tests
    do not each pay for a subprocess, and so a failure in them is a failure in
    a guard rather than in a pipe.
    """
    return HANDLERS[tool](session, **arguments)
