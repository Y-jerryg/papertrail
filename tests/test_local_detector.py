"""Step 09D: the local detectors (``papertrail.tools.local_detector``).

Collected only where the optional dependency group ``detector`` is installed (``tests/conftest.py``). Nothing
is downloaded: the architecture is built from a tiny random configuration and a stand-in tokenizer."""

from __future__ import annotations

import pytest
import torch
import transformers

from papertrail import config
from papertrail.tools import local_detector


def tiny_config():
    return transformers.DebertaV2Config(
        vocab_size=50,
        hidden_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=32,
        max_position_embeddings=64,
    )


class WordTokenizer:
    """Maps each word to an id; pads a batch with zeros and an attention mask, like a real tokenizer."""

    def __call__(self, texts, *, padding, truncation, max_length, return_tensors):
        assert padding is True and truncation is True and return_tensors == "pt"
        rows = [[1 + (sum(map(ord, word)) % 48) for word in text.split()][:max_length] for text in texts]
        width = max(len(row) for row in rows)
        return {
            "input_ids": torch.tensor([row + [0] * (width - len(row)) for row in rows]),
            "attention_mask": torch.tensor([[1] * len(row) + [0] * (width - len(row)) for row in rows]),
        }


def detector() -> local_detector.LocalDetector:
    torch.manual_seed(0)
    return local_detector.LocalDetector("tiny", local_detector.build_model(tiny_config()), WordTokenizer())


def test_a_score_is_a_probability_and_does_not_depend_on_the_padding_of_its_batch():
    tiny = detector()
    short, long = "one two three", "one two three four five six seven eight nine ten eleven twelve"
    alone = tiny.score([short])[0]
    together = tiny.score([short, long])
    assert 0.0 <= alone <= 1.0 and together[0] == pytest.approx(alone, abs=1e-5)
    assert tiny.score([long, short, long], batch_size=2)[1] == pytest.approx(alone, abs=1e-5)


def test_only_safetensors_weights_that_fit_the_architecture_are_loaded(tmp_path):
    from safetensors.torch import save_file

    model = local_detector.build_model(tiny_config())
    state = model.state_dict()
    assert any(k.startswith("model.") for k in state) and {"classifier.weight", "classifier.bias"} <= set(
        state
    )
    good = tmp_path / "model.safetensors"
    save_file(state, str(good))
    local_detector.load_weights(local_detector.build_model(tiny_config()), good)
    bad = tmp_path / "other.safetensors"
    save_file({k: v for k, v in state.items() if not k.startswith("classifier.")}, str(bad))
    with pytest.raises(local_detector.LocalDetectorError, match="do not fit the detector architecture"):
        local_detector.load_weights(local_detector.build_model(tiny_config()), bad)
    with pytest.raises(local_detector.LocalDetectorError, match="only safetensors weights"):
        local_detector.load_weights(model, tmp_path / "pytorch_model.bin")


def test_the_cache_folder_must_be_named_by_the_environment(monkeypatch):
    for name in local_detector.CACHE_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(local_detector.LocalDetectorError, match="none of HF_HOME, HF_HUB_CACHE"):
        local_detector.cache_dir()
    with pytest.raises(local_detector.LocalDetectorError, match="none of HF_HOME"):
        local_detector.load("desklib-academic")  # refused before anything is downloaded
    with pytest.raises(local_detector.LocalDetectorError, match="unknown local detector"):
        local_detector.load("something-else")


def test_the_detectors_are_pinned_to_a_revision():
    for repo, revision in config.LOCAL_DETECTORS.values():
        assert repo.startswith("desklib/") and len(revision) == 40
