"""The guards, G1 to G11, as code.

Each one is a module here, except G1, which lives in `engine/paths.py` because
it is a path gate and every path in the product already goes through that file.

A guard is code, never prompt text (CLAUDE.md). A rule that exists only as an
instruction to a model is a request; these are refusals. Every one of them
journals what it refused and under which id, because a refusal nobody can find
afterwards might as well not have happened.

    G1   engine/paths.py        scope lock, resolve and refuse outside the root
    G5   engine/guards/g5.py    important floor, a flagged file is never
                                quarantined
    G9   executor/operations.py the hash must still match before a move
    G10  executor/operations.py no overwrite, number the target instead

G2, G3, G4, G8 and G11 arrive with the MCP tool server at M4. G6 and G7 need
confidence and volume figures that only a real planner produces, and land with
the model at M5.
"""
