"""The guards, G1 to G11, as code.

Each one is a module here, except G1, which lives in `engine/paths.py` because
it is a path gate and every path in the product already goes through that file.

A guard is code, never prompt text (CLAUDE.md). A rule that exists only as an
instruction to a model is a request; these are refusals. Every one of them
journals what it refused and under which id, because a refusal nobody can find
afterwards might as well not have happened.

    G1   engine/paths.py        scope lock, resolve and refuse outside the root
    G2   engine/guards/g2.py    tool allowlist, the agent sees four tools
    G3   engine/guards/g3.py    budgets, the meter that makes a loop finite
    G4   engine/guards/g4.py    plan schema, the only thing that causes action
    G5   engine/guards/g5.py    important floor, a flagged file is never
                                quarantined
    G6   engine/guards/g6.py    low confidence goes to Needs your look
    G7   engine/guards/g7.py    volume check, a second confirmation
    G8   engine/guards/g8.py    untrusted content, names and previews are data
    G9   executor/operations.py the hash must still match before a move
    G10  executor/operations.py no overwrite, number the target instead
    G11  engine/guards/g11.py   data leaving the PC, previews only

The numbers each one enforces live in `engine/policy.py`, versioned, so a
budget cannot disagree with itself.
"""
