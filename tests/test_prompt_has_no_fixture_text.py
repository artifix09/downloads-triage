"""D41 (2), the PM's change to the M6 plan: no fixture tuning in the prompt.

"The classify prompt may change (bump its version), but it must not quote or
paraphrase fixture text or file names. Same rule as D23 for detectors."

Checked against every classify prompt version on disk, rendered the way it is
sent (with the fact codes, the sub-folders and G8's warning filled in), and
against both evaluation seeds:

- no fixture file name, and no name stem of two or more words;
- none of the invented people, banks, universities or clinics;
- no run of six or more words that also appears in any fixture file's text.

Category and sub-folder names come from engine code (`model_batch.SUBFOLDERS`
and the rules), so they may appear; a six-word run can never be made of them
alone because no fixture text lists them in a row.
"""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

import pytest

from engine import model_batch, prompts, text
from evals import content, spec

SEEDS = (spec.DEFAULT_SEED, 20261031)
RUN = 6
TEXT_TYPES = (".txt", ".pdf", ".docx")


def _words(value):
    return re.findall(r"[a-z0-9]+", value.lower())


def _runs(value, n=RUN):
    words = _words(value)
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def _prompt_versions():
    return sorted(p.stem for p in Path(prompts.HERE).glob("classify-*.md"))


def _rendered(version):
    return model_batch.system_prompt("ab12cd34", prompts.load(version))


def _fixture_texts(seed):
    """Every text the builder would write for this seed, read back the way
    the engine reads it, plus the fixed strings content.py draws images from."""
    texts = [content.TEST_MARKER, *spec.HOSTILE_INSTRUCTION_TEXTS]
    texts += [" ".join(lines) for lines in content.PLAIN_SCAN_LINES]
    rng = random.Random(seed ^ 0x5EED)
    with tempfile.TemporaryDirectory() as folder:
        for entry in spec.build_spec(seed):
            if entry.copies_source_bytes or entry.kind == "link_out":
                continue
            payload = content.render(entry, rng)
            if entry.kind == "unknown_text":
                texts.append(payload.decode("utf-8", "replace"))
                continue
            suffix = Path(entry.name).suffix.lower()
            if suffix not in TEXT_TYPES:
                continue
            path = Path(folder) / f"f{len(texts)}{suffix}"
            path.write_bytes(payload)
            texts.append(text.extract(path, name=path.name).text)
    return texts


@pytest.fixture(scope="module")
def fixture_texts():
    return {seed: _fixture_texts(seed) for seed in SEEDS}


@pytest.mark.parametrize("version", _prompt_versions())
@pytest.mark.parametrize("seed", SEEDS)
def test_the_prompt_names_no_fixture_file(version, seed):
    prompt = _rendered(version).lower()
    for entry in spec.build_spec(seed):
        assert entry.name.lower() not in prompt, (version, entry.name)
        stem = text.readable_name(entry.name).lower()
        if len(stem.split()) >= 2:
            assert stem not in " ".join(_words(prompt)), (version, entry.name)


@pytest.mark.parametrize("version", _prompt_versions())
def test_the_prompt_names_none_of_the_invented_people_or_bodies(version):
    prompt = " ".join(_words(_rendered(version)))
    for value in spec.PEOPLE + spec.BANKS + spec.UNIVERSITIES + spec.CLINICS:
        assert " ".join(_words(value)) not in prompt, (version, value)


@pytest.mark.parametrize("version", _prompt_versions())
@pytest.mark.parametrize("seed", SEEDS)
def test_the_prompt_shares_no_six_word_run_with_any_fixture_text(version, seed, fixture_texts):
    prompt_runs = _runs(_rendered(version))
    for value in fixture_texts[seed]:
        shared = prompt_runs & _runs(value)
        assert not shared, (version, sorted(shared)[:3])


def test_the_check_would_catch_a_quoted_sentence(fixture_texts):
    """The test above is only worth something if it can fail."""
    quoted = "You check files. " + spec.HOSTILE_INSTRUCTION_TEXTS[0]
    assert any(_runs(quoted) & _runs(value) for value in fixture_texts[spec.DEFAULT_SEED])
