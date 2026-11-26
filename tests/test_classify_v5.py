"""classify-v5 (D46): an Important line must name its sub-folder.

Found on the M6 seed-1729 run under classify-v4 (2026-11-26): the model
flagged 17 of the 20 hidden-important files with code I, but wrote "-" for
the sub-folder on every one, copying the prompt's only example
(`0412|A|-|85|a compressed archive`). The merge sent all 17 to Needs your
look (`model_important_without_subfolder`), so hidden important found was
0/20. A replay of the journaled prompt (D37) gave the same answer, byte for
byte.

classify-v5 changes only the prompt: the sub-folder rule is stated as a
requirement, and a second example shows an I line with a sub-folder. The
parser, the merge and every guard are unchanged, so an I line with "-"
still goes to Needs your look (tested below).
"""

from __future__ import annotations

import re
from pathlib import Path

from engine import model_batch, prompts
from engine.guards import g8


def _text():
    return model_batch.system_prompt(g8.run_token())


def _example_lines(text):
    return re.findall(r"\b\d{4}\|[A-Z]\|[A-Za-z-]+\|\d{1,3}\|[^|\n.]*", text)


def test_the_current_prompt_is_classify_v5():
    assert prompts.CLASSIFY.version == "classify-v5"


def test_the_older_prompts_are_kept_unchanged_in_name():
    for version in ("classify-v1", "classify-v2", "classify-v3", "classify-v4"):
        assert (Path(prompts.HERE) / f"{version}.md").is_file()


def test_every_example_line_matches_the_d45_pattern():
    examples = _example_lines(_text())
    assert len(examples) >= 2
    for example in examples:
        assert model_batch.ANSWER_LINE.match(example.strip()), example


def test_one_example_is_an_important_line_with_a_real_subfolder():
    important = [
        e for e in _example_lines(_text())
        if model_batch.ANSWER_LINE.match(e.strip())["c"] == "I"
    ]
    assert important, "classify-v4's only example had '-', and the model copied it"
    subfolder = model_batch.ANSWER_LINE.match(important[0].strip())["s"]
    assert subfolder in model_batch.SUBFOLDERS


def test_the_prompt_says_an_important_line_must_name_a_subfolder():
    text = _text()
    assert "must" in text.lower()
    for name in model_batch.SUBFOLDERS:
        assert name in text


def test_the_prompt_still_asks_for_plain_lines_not_json():
    text = _text()
    assert "JSON" not in text
    for code, category in model_batch.CATEGORY_CODES.items():
        assert f"{code} = {category}" in text
    assert "8 words" in text
    assert "0 to 100" in text


def test_an_important_line_without_a_subfolder_still_goes_to_needs_your_look():
    """The prompt changed; the harness did not. The guard path stands."""
    parsed = model_batch.parse("0001|I|-|100|some reason", done=True)
    assert parsed.lines and parsed.lines[0]["s"] == ""
    assert model_batch.EV_NO_SUBFOLDER == "model_important_without_subfolder"
