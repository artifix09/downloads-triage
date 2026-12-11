"""D47: the model's answer is capped at 512 tokens, not 1,024.

Found on the M6 seed-20261031 run under classify-v5 (2026-11-26): the answer
ran to the full 1,024 tokens, which took 272 s to write after 333 s of
reading, so G3 stopped the run at 617.7 s of 600 and nothing was applied. On
the owner's PC (about 3.8 tokens a second written) a 1,024-token answer can
never fit in G3's ten minutes. 512 is about 135 s. D45 already keeps every
complete line of an answer that is cut, so a cut answer still counts.
"""

from __future__ import annotations

from engine import model_batch, ollama_transport, policy


def test_the_answer_cap_is_512_tokens():
    assert ollama_transport.NUM_PREDICT == 512


def test_the_model_is_built_with_the_cap():
    model = ollama_transport.OllamaModel("qwen3.5:4b", chat_factory=lambda **kw: None)
    assert model.num_predict == 512


def test_the_context_window_still_holds_the_prompt_and_the_answer():
    chars = 21_100  # the measured seed-1729 prompt under classify-v5
    assert ollama_transport.num_ctx_for(chars) >= chars * ollama_transport.TOKENS_PER_CHAR + 512


def test_d38_still_covers_the_largest_correct_run():
    assert policy.DEFAULT.model_prompt_tokens + ollama_transport.NUM_PREDICT <= policy.DEFAULT.tokens


def test_an_answer_cut_at_the_cap_keeps_its_complete_lines():
    answer = "0001|I|Work|90|a reason\n0002|N|-|60|another reason\n0003|I|Fin"
    parsed = model_batch.parse(answer, done=False)
    assert [line["i"] for line in parsed.lines] == ["0001", "0002"]
    assert parsed.cut_off and parsed.dropped_partial
