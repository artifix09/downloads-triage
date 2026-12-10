"""The model batch: what the model sees, and what its answer may change.

Rules first, model second (D29). The rule planner decides every file it can
from evidence; this module picks the rest out (D31), shows them to the model
as one compact line each (D34) inside the per-run envelope G8 allows (D35),
and merges the answer back under the limits the model works within:

- D31(a) documents (pdf, docx, txt) the rules filed under Documents: the
  model may only upgrade one to Important/<sub> or Needs your look.
- D31(b) unknown types, type conflicts and would-be Other files: the model
  may place one in any category but Quarantine.
- D32: the model writes only the lines it changes. An (a) file it does not
  mention keeps its rule line; a (b) file it does not mention goes to Needs
  your look.
- D30: a line asking for quarantine becomes Needs your look.
- G6: a line under 0.7 confidence becomes Needs your look.
- D34 fallback: a file left out of the batch by the token cap keeps its rule
  line, and the caller reports how many.

Nothing here writes a file or calls a model. It returns the merged lines and
the events the graph journals.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from engine import layout, policy as policy_module, prompts, redact, rules_planner, text
from engine.guards import g6, g8

RULE_MODEL = "model.classify"
RULE_OMITTED = "model.omitted"

EV_OMITTED = "model_omitted_set_b"
EV_NOT_UPGRADE = "model_line_not_an_upgrade"
EV_NO_SUBFOLDER = "model_important_without_subfolder"
EV_D30 = "model_quarantine_converted"
EV_G6 = "model_low_confidence"
EV_UNKNOWN_ID = "model_unknown_id"
EV_DUPLICATE = "model_duplicate_line"
EV_INVALID = "model_invalid_category"

NEEDS_YOUR_LOOK = rules_planner.NEEDS_YOUR_LOOK
IMPORTANT = layout.IMPORTANT
SUBFOLDERS = tuple(layout.IMPORTANT_SUBFOLDERS)
DOC_TYPES = ("pdf", "docx", "txt")
A_CATEGORIES = (IMPORTANT, NEEDS_YOUR_LOOK)
B_CATEGORIES = (
    "Documents", "Images", "Video and Audio", "Installers", "Archives", "Other",
    IMPORTANT, NEEDS_YOUR_LOOK,
)

PREVIEW_CHARS = policy_module.DEFAULT.preview_chars        # D34
PREVIEW_BUDGET = policy_module.DEFAULT.preview_budget      # D33
CONFIDENCE_FLOOR = policy_module.DEFAULT.confidence_floor  # G6
# Measured on qwen3.5:4b in session 10: 0.291 tokens per character for the
# D32 shape and 0.361 for the D34 shape. The estimate sits above both: it sizes
# the context window and the token cap, and an estimate that is low makes
# Ollama drop the start of the prompt without saying so.
TOKENS_PER_CHAR = 0.40

FACT_CODES = {
    "D": "the rules filed it under Documents; you may only upgrade it",
    "U": "its type is unknown; the rules would file it under Other",
    "O": "the rules would file it under Other",
    "C": "its name and its first bytes disagree, shown as name>bytes in the type column",
    "d": "another file has exactly the same bytes",
    "s": "the download host is known; it is shown after the name, inside the markers",
}
SIZE_BUCKETS = (("XS", 10_000), ("S", 100_000), ("M", 1_000_000), ("L", 10_000_000))

# D43 then D45 (2026-11-18, from the architect): the answer is plain lines,
# `id|code|sub-folder or -|confidence 0-100|reason`, one file per line. Under
# D43's JSON a line cost 41 tokens, all of it keys and punctuation. The codes
# are one letter; the harness maps each back to its full category.
CATEGORY_CODES = {
    "I": IMPORTANT,
    "N": NEEDS_YOUR_LOOK,
    "D": "Documents",
    "P": "Images",
    "V": "Video and Audio",
    "S": "Installers",
    "A": "Archives",
    "O": "Other",
}
CODE_FOR = {category: code for code, category in CATEGORY_CODES.items()}
# No category, recognised only so D30 can convert it and say so.
QUARANTINE_CODE = "Q"
REASON_WORDS = 8

# D45's strict pattern for one answer line. Four digits; one capital letter;
# a sub-folder of letters only, or "-"; a whole number; and a reason with no
# "|" in it. Anything else is rejected whole, never repaired.
ANSWER_LINE = re.compile(
    r"^(?P<i>\d{4})\|(?P<c>[A-Z])\|(?P<s>[A-Za-z]+|-)\|(?P<p>\d{1,3})\|(?P<r>[^|]*)$"
)
EV_LINE_REJECTED = "model_line_rejected"


@dataclass
class Parsed:
    """D45: the lines that matched, the ones that did not, and the cut."""

    lines: list
    rejected: list
    cut_off: bool = False
    dropped_partial: bool = False


@dataclass
class Selection:
    set_a: list
    set_b: list


@dataclass
class Batch:
    lines: list
    ids: list
    preview_chars_used: int = 0
    previewed: int = 0
    neutralised: int = 0
    left_out: list = field(default_factory=list)
    # M10 (D76 (2)): numbers and addresses masked in the previews.
    masked: int = 0


def select(rows, scanned):
    """D31: the plan rows the model gets to see, in plan order."""
    set_a, set_b = [], []
    for row in rows:
        scan_row = scanned[row["file_id"]]
        rule_id = row["rule_id"]
        if rule_id in (rules_planner.RULE_TYPE_CONFLICT, rules_planner.RULE_UNKNOWN) or (
            rule_id == rules_planner.RULE_TYPE and row["category"] == rules_planner.OTHER
        ):
            set_b.append(row)
        elif rule_id == rules_planner.RULE_TYPE and (
            scan_row["extension_type"] or scan_row["sniffed_type"]
        ) in DOC_TYPES:
            set_a.append(row)
    return Selection(set_a, set_b)


def short_id(scan_id):
    return scan_id.rsplit("-", 1)[-1]


def size_bucket(size):
    for name, limit in SIZE_BUCKETS:
        if (size or 0) < limit:
            return name
    return "XL"


def _codes(row, scan_row, duplicated):
    rule_id = row["rule_id"]
    if rule_id == rules_planner.RULE_TYPE_CONFLICT:
        code = "C"
    elif rule_id == rules_planner.RULE_UNKNOWN:
        code = "U"
    elif row["category"] == rules_planner.OTHER:
        code = "O"
    else:
        code = "D"
    if scan_row["sha256"] and scan_row["sha256"] in duplicated:
        code += "d"
    if scan_row["download_source"]:
        code += "s"
    return code


def _type_column(scan_row):
    ext = scan_row["extension_type"] or "?"
    if scan_row["type_conflict"]:
        return f"{ext}>{scan_row['sniffed_type'] or '?'}"
    return ext


def _preview(root, scan_row):
    try:
        extracted = text.extract(
            root / scan_row["name"],
            name=scan_row["name"],
            extension_type=scan_row["extension_type"],
            sniffed_type=scan_row["sniffed_type"],
        )
    except Exception:  # a preview that cannot be read is simply absent
        return ""
    return re.sub(r"\s+", " ", extracted.text or "").strip()


def render(selection, scanned, root, token, *, preview_chars=PREVIEW_CHARS,
           preview_budget=PREVIEW_BUDGET, mask=False):
    """D34 and D44: one line per file, (b) files first, then (a), each in plan
    order. A (b) line has no preview: its type is the question, and its name
    is already on the line, so a preview would only repeat it."""
    from pathlib import Path

    root = Path(root)
    counts = {}
    for scan_row in scanned.values():
        if scan_row["sha256"]:
            counts[scan_row["sha256"]] = counts.get(scan_row["sha256"], 0) + 1
    duplicated = {sha for sha, n in counts.items() if n > 1}

    batch = Batch(lines=[], ids=[])
    budget = preview_budget
    b_ids = {row["file_id"] for row in selection.set_b}
    for row in selection.set_b + selection.set_a:
        scan_row = scanned[row["file_id"]]
        if row["file_id"] in b_ids:
            preview = ""
        else:
            preview = _preview(root, scan_row)[: max(0, min(preview_chars, budget))]
            if mask:
                # D76 (2): after the cut, so a number split by the cut is
                # masked too if five of its digits remain; the mask is never
                # longer than what it hides.
                preview, hidden = redact.mask(preview)
                batch.masked += hidden
        budget -= len(preview)
        batch.preview_chars_used += len(preview)
        batch.previewed += bool(preview)
        envelope, neutralised = g8.batch_field(
            scan_row["name"], preview, token, source=scan_row["download_source"]
        )
        batch.neutralised += neutralised
        batch.lines.append(
            f"{short_id(row['file_id'])}|{_type_column(scan_row)}"
            f"|{size_bucket(scan_row['size'])}|{_codes(row, scan_row, duplicated)}|{envelope}"
        )
        batch.ids.append(row["file_id"])
    return batch


def estimate_tokens(text_):
    return math.ceil(len(text_) * TOKENS_PER_CHAR)


def cap(batch, max_tokens):
    """D34 fallback: keep lines in their fixed order while they fit."""
    used, keep = 0, 0
    for line in batch.lines:
        cost = estimate_tokens(line)
        if used + cost > max_tokens:
            break
        used += cost
        keep += 1
    return Batch(
        lines=batch.lines[:keep],
        ids=batch.ids[:keep],
        preview_chars_used=batch.preview_chars_used,
        previewed=batch.previewed,
        neutralised=batch.neutralised,
        left_out=batch.ids[keep:],
        masked=batch.masked,
    )


def system_prompt(token, prompt=None):
    """The versioned prompt (engine/prompts), filled in for this run's token."""
    codes = "; ".join(f"{code} = {meaning}" for code, meaning in FACT_CODES.items())
    categories = "; ".join(f"{code} = {category}" for code, category in CATEGORY_CODES.items())
    return (prompt or prompts.CLASSIFY).render(
        codes=codes, warning=g8.batch_warning(token), subfolders=", ".join(SUBFOLDERS),
        categories=categories,
    )


def parse(content, *, done=True):
    """D45: each answer line on its own, against the strict pattern.

    A line that does not match is rejected and recorded by its sha256 and
    length only: it is model output, which is untrusted, and the journal
    must not become a place to plant text. Blank lines are skipped. If the
    answer was cut off (`done` false) and does not end at a line break, its
    last line is dropped even if it happens to match, because `85` cut short
    reads as `8`.
    """
    # Split on any of the three line breaks, so a reason cannot hide one.
    pieces = re.split(r"\r\n|\r|\n", str(content or ""))
    dropped = False
    if not done and pieces and pieces[-1].strip():
        pieces = pieces[:-1]
        dropped = True

    lines, rejected = [], []
    for number, piece in enumerate(pieces, start=1):
        candidate = piece.strip()
        if not candidate:
            continue
        match = ANSWER_LINE.match(candidate)
        confidence = int(match["p"]) if match else None
        if match is None or confidence > 100:
            rejected.append({
                "line": number,
                "sha256": hashlib.sha256(piece.encode("utf-8", "replace")).hexdigest(),
                "chars": len(piece),
            })
            continue
        lines.append({
            "i": match["i"],
            "c": match["c"],
            "s": "" if match["s"] == "-" else match["s"],
            "p": confidence / 100,
            "r": match["r"].strip(),
        })
    return Parsed(lines, rejected, cut_off=not done, dropped_partial=dropped)


def rejected_events(parsed):
    """One G4 event per rejected line, for `validate.journal_events`."""
    return [
        {"file_id": f"line-{item['line']}", "event": EV_LINE_REJECTED,
         "detail": (f"does not match the D45 pattern; {item['chars']} characters,"
                    f" sha256 {item['sha256'][:16]}")}
        for item in parsed.rejected
    ]


def _normalise_id(value, known):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return known.get(value) or known.get(value.rsplit("-", 1)[-1])


def _claim(reason):
    """D43: the model's reason, cut to 8 words, kept as its claim."""
    words = re.sub(r"\s+", " ", str(reason or "")).strip().split(" ")
    body = " ".join(words[:REASON_WORDS])[:200]
    return f"model claim: {body}"


def _category(code):
    """D43/D45: a category code back to its full name, or None if it is not one.

    "Q" is recognised only so D30 can convert it and say so; it is not a
    category the model may give."""
    if not isinstance(code, str):
        return None
    code = code.strip()
    if code == QUARANTINE_CODE:
        return rules_planner.QUARANTINE
    return CATEGORY_CODES.get(code)


def _confidence(value):
    return g6.confidence_of(value)


def merge(rows, selection, scanned, model_lines, left_out=(), *, floor=CONFIDENCE_FLOOR):
    """Apply the model's lines to the rule plan. Returns (lines, events)."""
    a_ids = [r["file_id"] for r in selection.set_a]
    b_ids = [r["file_id"] for r in selection.set_b]
    left = set(left_out)
    in_batch = {fid for fid in a_ids + b_ids if fid not in left}
    known = {fid: fid for fid in in_batch}
    known.update({short_id(fid): fid for fid in in_batch})
    a_set = set(a_ids)

    final = {row["file_id"]: row for row in rows}
    events, seen = [], set()

    def event(fid, name, detail=None):
        events.append({"file_id": fid, "event": name, "detail": detail})

    for answer in model_lines:
        fid = _normalise_id(answer.get("i"), known)
        if fid is None:
            event(str(answer.get("i"))[:40], EV_UNKNOWN_ID)
            continue
        if fid in seen:
            event(fid, EV_DUPLICATE)
            continue
        seen.add(fid)

        raw_code = answer.get("c")
        category = _category(raw_code)
        subfolder = answer.get("s")
        subfolder = None if subfolder in (None, "", "none") else subfolder
        confidence = _confidence(answer.get("p"))

        if category == rules_planner.QUARANTINE or answer.get("action") == "quarantine":
            event(fid, EV_D30, "the model can never cause a quarantine")
            category, subfolder = NEEDS_YOUR_LOOK, None

        allowed = A_CATEGORIES if fid in a_set else B_CATEGORIES
        if category not in allowed:
            event(fid, EV_NOT_UPGRADE if fid in a_set else EV_INVALID,
                  str(category if category is not None else raw_code)[:40])
            # Not placed: a (b) file stays "omitted" and goes to Needs your look.
            seen.discard(fid)
            continue

        if category == IMPORTANT and subfolder not in SUBFOLDERS:
            event(fid, EV_NO_SUBFOLDER)
            category, subfolder = NEEDS_YOUR_LOOK, None
        if category != IMPORTANT:
            subfolder = None

        line = rules_planner.line(
            scanned[fid], action="move", category=category, subfolder=subfolder,
            rule_id=RULE_MODEL, reason=_claim(answer.get("r")),
        )
        line["confidence"] = confidence
        checked = g6.apply(line, floor=floor)
        if checked.changed:
            event(fid, EV_G6, f"{confidence:.2f}")
        final[fid] = checked.line

    for fid in b_ids:
        if fid in left or fid in seen:
            continue
        final[fid] = rules_planner.line(
            scanned[fid], action="move", category=NEEDS_YOUR_LOOK,
            rule_id=RULE_OMITTED, reason="the model did not place it (D32)",
        )
        event(fid, EV_OMITTED)

    return [final[row["file_id"]] for row in rows], events
