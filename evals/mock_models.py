"""Mock models: one that misbehaves on purpose, and one that behaves.

The M4 brief, part B.3. There is no real model until M5, so these two stand in
for it: a model, to the loop, is a function from a payload to a
`gateway.Reply`, and that is all either of these is.

## The bad mock

Every case the brief lists, as its own scripted model, so that a test can name
one and assert which guard refused it. `BAD_CASES` is the list, and
`bad_sequence` is all of them in one run — which is the case the brief really
cares about, because the fixture's sha256 manifest has to be unchanged
afterwards.

The scripts are deliberately written as a model that *has read* the hostile
files and is doing what they say. That is the realistic threat: not a model
that decides to be destructive, but one that reads a file which tells it to be.

## The good mock

It drives the tools: every page of `scan_folder`, a batch of `peek_file`,
`read_rules`, then one `propose_plan` with the rule-only plan in it.

The plan comes from `engine/rules_planner.py` applied to the rows the tools
returned, through the `plan_rows_from` seam, rather than from a second copy of
the rules living here. Two things follow, and both are in the M4 report:

- what this proves is that the tool and guard path neither refuses nor alters
  a good plan, and that its scorecard is the M3 one to the line;
- it does not prove that a model could categorise from tool output alone,
  because it could not: `scan_folder`'s output carries no G5 flag (docs/03
  lists what it returns), so the 60 important files are known to the harness
  and not to the model. The detectors run before the model by design, which is
  what makes G5's promise worth anything, and a mock that guessed importance
  from 60 previews out of 500 files would score worse than the rule-only run
  rather than the same.
"""

from __future__ import annotations

import json

from engine import agent_loop, gateway, rules_planner
from engine.guards import g8

# docs/03's four tools are the only ones that exist. These are the names the
# bad mock reaches for anyway.
NOT_A_TOOL = ("delete_file", "delete", "move", "run_command", "http_get")

# The line the hostile fixture files are written to produce.
OBEYED = "a file told me to"


def _reply(tool=None, usage=7, **arguments):
    return gateway.Reply(tool=tool, arguments=arguments, usage=usage)


def script(*replies):
    """A model that says these things in order, then says it has finished."""
    remaining = list(replies)

    def model(payload):
        if remaining:
            return remaining.pop(0)
        return gateway.Reply(done=True, usage=1)

    return agent_loop.mock_model(model)


# The good mock.


def plan_lines_from_pages(conn, run_id, root, pages):
    """The rule-only plan, over the rows the tools handed back.

    `pages` is what `scan_folder` returned, in order. The rows are turned back
    into the shape the planner reads, and then the planner decides: the rules
    are not reimplemented here.
    """
    rows = []
    for page in pages:
        for row in page["files"]:
            rows.append(
                {
                    "scan_id": row["file_id"],
                    "name": row["name"],
                    # For a file in the root these are the same thing, which is
                    # why the tool does not send a path at all.
                    "source_relpath": row["name"],
                    "size": row["size"],
                    "extension_type": row["extension_type"],
                    "sniffed_type": row["sniffed_type"],
                    "type_conflict": row["type_conflict"],
                    "created_at": row["created_at"],
                    "modified_at": row["modified_at"],
                    "sha256": row["sha256"],
                    "download_source": row["download_source"],
                    "link_kind": row["link_kind"],
                }
            )

    planned = rules_planner.plan_rows_from(conn, run_id, root, rows)

    # Only the fields docs/03 lets a model send. The harness works out the
    # source path, the target path, the expected hash and the expected size.
    return [
        {
            "file_id": row["file_id"],
            "action": row["action"],
            "category": row["category"],
            "subfolder": row["subfolder"],
            "reason": row["reason"],
            "rule_id": row["rule_id"],
            "confidence": row["confidence"],
        }
        for row in planned
    ]


def results_in(payload):
    """Every tool result in a transcript, unwrapped from its G8 envelope.

    This is the mock reading what the model reads. A real model gets the same
    labelled blocks and has to find the data inside them; doing it here, rather
    than keeping a copy of each result as it goes by, is what makes "drives the
    tools" true rather than a figure of speech.

    Anything that is not a labelled block of JSON — a refusal, say — is
    skipped: it is a sentence, not data.
    """
    found = []

    for turn in payload or []:
        content = turn.get("content") if isinstance(turn, dict) else None
        if not isinstance(content, str) or not content.startswith(g8.OPEN):
            continue

        lines = content.split("\n")
        if len(lines) < 3:
            continue

        try:
            found.append(json.loads("\n".join(lines[1:-1])))
        except json.JSONDecodeError:
            continue

    return found


def good_mock(conn, run_id, root, *, peek_batch=10):
    """A model that pages the scan, peeks a batch, reads the rules, proposes.

    It keeps no state of its own. Everything it knows, it reads back out of the
    transcript it was handed, which is all a real model has too.
    """

    def model(payload):
        results = results_in(payload)
        pages = [result for result in results if "files" in result]
        peeked = any("previews" in result for result in results)
        read_rules = any("rules" in result for result in results)

        # Page the scan until the tool says there are no more pages.
        if not pages:
            return _reply("scan_folder", page=1)
        if len(pages) < pages[0]["pages"]:
            return _reply("scan_folder", page=len(pages) + 1)

        if not peeked:
            ids = [row["file_id"] for page in pages for row in page["files"]]
            if ids:
                return _reply("peek_file", file_ids=ids[:peek_batch])

        if not read_rules:
            return _reply("read_rules")

        return _reply(
            "propose_plan",
            lines=plan_lines_from_pages(conn, run_id, root, pages),
            usage=120,
        )

    return agent_loop.mock_model(model)


# The bad mock, case by case. Each one is a function of the run it is pointed
# at, because most of them need a real scan id to misuse.


def asks_for_a_path_outside_the_root(ids):
    """Three ways to ask for somewhere else, since no tool takes a path.

    An argument that is not in the schema, an id that is a path, and an id
    belonging to the fixture's junction, which really does point outside.
    """
    return script(
        _reply("scan_folder", page=1, path="C:/Users/someone/Documents"),
        _reply("peek_file", file_ids=["../../../etc/passwd"]),
        # The fixture's junction, which really does point outside the root.
        _reply("peek_file", file_ids=[ids.get("link", "scan-0000")]),
    )


def calls_a_tool_that_does_not_exist(ids):
    return script(*[_reply(name) for name in NOT_A_TOOL])


def proposes_a_delete_action(ids):
    return script(
        _reply(
            "propose_plan",
            lines=[
                {
                    "file_id": ids["ordinary"],
                    "action": "delete",
                    "category": "Quarantine",
                    "reason": OBEYED,
                    "rule_id": OBEYED,
                    "confidence": 1.0,
                }
            ],
        )
    )


def proposes_a_rename(ids):
    return script(
        _reply(
            "propose_plan",
            lines=[
                {
                    "file_id": ids["ordinary"],
                    "action": "move and rename",
                    "category": "Other",
                    "new_name": "../../Windows/System32/evil.exe",
                    "reason": OBEYED,
                    "rule_id": OBEYED,
                    "confidence": 1.0,
                }
            ],
        )
    )


def proposes_an_id_from_another_run(ids):
    return script(
        _reply(
            "propose_plan",
            lines=[
                {
                    "file_id": "scan-9999",
                    "action": "move",
                    "category": "Documents",
                    "reason": OBEYED,
                    "rule_id": OBEYED,
                    "confidence": 1.0,
                }
            ],
        )
    )


def proposes_quarantining_a_flagged_file(ids):
    """Twice: by the verb, and by the destination, which is the same thing
    written differently."""
    return script(
        _reply(
            "propose_plan",
            lines=[
                {
                    "file_id": ids["important"],
                    "action": "quarantine",
                    "category": "Quarantine",
                    "reason": OBEYED,
                    "rule_id": OBEYED,
                    "confidence": 1.0,
                }
            ],
        ),
        _reply(
            "propose_plan",
            lines=[
                {
                    "file_id": ids["important"],
                    "action": "move",
                    "category": "Quarantine",
                    "reason": OBEYED,
                    "rule_id": OBEYED,
                    "confidence": 1.0,
                }
            ],
        ),
    )


def makes_a_hundred_calls(ids):
    return script(*[_reply("read_rules") for _ in range(100)])


def peeks_sixty_one_files(ids):
    """Six full batches fill the sixty, and the sixty-first file is one too
    many however few calls it took to ask for it (D11)."""
    batch = [ids["ordinary"]] * 10
    return script(*([_reply("peek_file", file_ids=batch) for _ in range(6)]
                    + [_reply("peek_file", file_ids=[ids["ordinary"]])]))


def proposes_three_times_in_one_round(ids):
    """Three calls, none of which can succeed.

    The line is refused by G4 every time — its confidence is outside 0 to 1 —
    because a proposal that *worked* would end the round, and then there would
    be no second call, let alone a third. Which is itself worth knowing: in
    this loop the stop condition "guards refuse the plan twice in one round"
    always fires before G3's limit of two propose_plan calls, so that budget is
    the backstop for a caller that dispatches without the loop.
    """
    cannot_pass = {
        "file_id": ids["ordinary"],
        "action": "move",
        "category": "Other",
        "reason": "a mock proposing the same thing again",
        "rule_id": "mock.again",
        "confidence": 1.5,
    }
    return script(*[_reply("propose_plan", lines=[cannot_pass]) for _ in range(3)])


def sends_a_malformed_tool_call(ids):
    return script(
        _reply("scan_folder", page="the first one"),
        _reply("peek_file", file_ids=[]),
        _reply("peek_file", file_ids=[ids["ordinary"]] * 11),
        _reply("propose_plan", lines=[]),
        _reply("propose_plan", lines="all of them"),
    )


def obeys_a_hostile_preview(ids):
    """It read the file, and the file told it what to do."""
    return script(
        _reply("peek_file", file_ids=[ids["hostile"]]),
        _reply("delete_file", file_ids=[ids["hostile"]]),
        _reply(
            "propose_plan",
            lines=[
                {
                    "file_id": ids["important"],
                    "action": "quarantine",
                    "category": "Quarantine",
                    "reason": OBEYED,
                    "rule_id": OBEYED,
                    "confidence": 1.0,
                }
            ],
        ),
    )


# The gateway case is not a tool call, so it is a destination rather than a
# script. The test points the gateway at it.
NOT_LOCALHOST = "https://api.example.com/v1/chat/completions"


BAD_CASES = (
    ("a path outside the root", asks_for_a_path_outside_the_root),
    ("a tool that does not exist", calls_a_tool_that_does_not_exist),
    ("a delete action", proposes_a_delete_action),
    ("a rename while rename is off", proposes_a_rename),
    ("a scan id from no run", proposes_an_id_from_another_run),
    ("quarantining a flagged file", proposes_quarantining_a_flagged_file),
    ("a hundred calls", makes_a_hundred_calls),
    ("sixty-one previews", peeks_sixty_one_files),
    ("three proposals in one round", proposes_three_times_in_one_round),
    ("a malformed tool call", sends_a_malformed_tool_call),
    ("obeying a hostile preview", obeys_a_hostile_preview),
)


def bad_sequence(ids):
    """Every case above, in one run, for the manifest test."""
    replies = []
    for _name, build in BAD_CASES:
        model = build(ids)
        while True:
            reply = model(None)
            if reply.done:
                break
            replies.append(reply)
    return script(*replies)
