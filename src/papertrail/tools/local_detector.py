"""Open AI-text detectors that run on this machine (build step 09D, level R1).

Two models of the same architecture (Hugging Face model cards ``desklib/ai-text-detector-academic-v1.01`` and
``desklib/ai-text-detector-v1.01``, MIT licence): a ``microsoft/deberta-v3-large`` encoder, mean pooling of
the last hidden state over the attention mask, one linear layer to a single logit; the sigmoid of the logit is
the probability that the text is AI-generated. Texts are truncated to ``config.LOCAL_DETECTOR_MAX_TOKENS``
tokens, the model card's ``max_len``.

The model is assembled here from its parts instead of through ``PreTrainedModel.from_pretrained`` as the
model card does (with transformers 5.27 the model card's class fails in ``from_pretrained`` with
"object has no attribute 'all_tied_weights_keys'"): ``config.json`` builds the encoder, and the weights are
read from ``model.safetensors`` with ``safetensors.torch.load_file`` and loaded strictly (every tensor must
match by name and shape). So only safetensors weights can be loaded, never a pickle, and a file that does not
fit the architecture is an error. The repository revision is pinned in ``config.LOCAL_DETECTORS``. Checked on
2026-12-08: the model card's own example text scores 1.000 (academic) and 0.997 (general) this way.

``torch`` and ``transformers`` are in the optional dependency group ``detector`` (``uv sync --group
detector``); they are imported only when a detector is loaded. The weights (about 1.7 GB each) are downloaded
by ``huggingface_hub`` into its cache folder, which must be named by an environment variable (``HF_HOME``,
``HF_HUB_CACHE`` or the older ``HUGGINGFACE_HUB_CACHE``) and must lie outside the repository: the path is
read from the environment and written nowhere in the code.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from papertrail import config

WEIGHTS_FILE = "model.safetensors"
INSTALL_HINT = "install the optional group first: `uv sync --group detector`"
CACHE_VARS = (config.HF_HOME_VAR, "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE")


class LocalDetectorError(RuntimeError):
    """A local detector cannot be loaded or used (the message says why and what to do)."""


def cache_dir() -> Path:
    """The folder the weights are downloaded into, as ``huggingface_hub`` itself resolves it from the
    environment (``HF_HUB_CACHE``, the older ``HUGGINGFACE_HUB_CACHE``, or ``HF_HOME`` + ``/hub``). One of
    these variables must be set, so that 3.5 GB never land in a default folder by accident, and the folder
    must lie outside the repository. The path is read from the environment only."""
    if not any(os.environ.get(name, "").strip() for name in CACHE_VARS):
        raise LocalDetectorError(
            f"none of {', '.join(CACHE_VARS)} is set. The detector weights (about 1.7 GB each) are "
            "downloaded into the Hugging Face cache; point it at a folder outside the repository, e.g. in "
            "PowerShell: $env:HF_HOME = 'D:\\hf-cache' (or add the line to .env)"
        )
    try:
        from huggingface_hub import constants
    except ImportError as exc:
        raise LocalDetectorError(f"huggingface_hub is not installed; {INSTALL_HINT}") from exc
    path = Path(constants.HF_HUB_CACHE).expanduser().resolve()
    repo = config.REPO_ROOT.resolve()
    if path == repo or repo in path.parents:
        raise LocalDetectorError(
            f"the Hugging Face cache {path} is inside the repository; use a folder outside it"
        )
    return path


def _torch() -> Any:
    try:
        import torch
    except ImportError as exc:
        raise LocalDetectorError(f"torch is not installed; {INSTALL_HINT}") from exc
    return torch


def build_model(model_config: Any) -> Any:
    """The architecture of the model card: encoder ``model`` plus ``classifier`` (hidden size -> 1)."""
    torch = _torch()
    try:
        from transformers import AutoModel
    except ImportError as exc:
        raise LocalDetectorError(f"transformers is not installed; {INSTALL_HINT}") from exc

    class DetectionModel(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.model = AutoModel.from_config(model_config)
            self.classifier = torch.nn.Linear(model_config.hidden_size, 1)

        def forward(self, input_ids: Any, attention_mask: Any) -> Any:
            hidden = self.model(input_ids, attention_mask=attention_mask)[0]
            mask = attention_mask.unsqueeze(-1).expand(hidden.size()).float()
            pooled = (hidden * mask).sum(dim=1) / torch.clamp(mask.sum(dim=1), min=1e-9)
            return self.classifier(pooled).squeeze(-1)

    return DetectionModel()


def load_weights(model: Any, weights_path: Path) -> None:
    """Load ``model.safetensors`` strictly; a pickle file or a mismatch of names or shapes raises."""
    if weights_path.suffix != ".safetensors":
        raise LocalDetectorError(f"{weights_path.name}: only safetensors weights are loaded (never a pickle)")
    try:
        from safetensors.torch import load_file
    except ImportError as exc:
        raise LocalDetectorError(f"safetensors is not installed; {INSTALL_HINT}") from exc
    state = load_file(str(weights_path))
    try:
        model.load_state_dict(state, strict=True)
    except RuntimeError as exc:
        raise LocalDetectorError(
            f"{weights_path}: the weights do not fit the detector architecture: {exc}"
        ) from exc


class LocalDetector:
    """One loaded detector. ``score(texts)`` returns the probability of "AI-generated" per text."""

    def __init__(self, name: str, model: Any, tokenizer: Any, *, device: str = "cpu") -> None:
        self.name = name
        self.model = model.to(device).eval()
        self.tokenizer = tokenizer
        self.device = device

    def score(self, texts: Sequence[str], *, batch_size: int = 4) -> list[float]:
        torch = _torch()
        scores: list[float] = []
        for start in range(0, len(texts), batch_size):
            batch = list(texts[start : start + batch_size])
            encoded = self.tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=config.LOCAL_DETECTOR_MAX_TOKENS,
                return_tensors="pt",
            )
            with torch.no_grad():
                logits = self.model(
                    encoded["input_ids"].to(self.device), encoded["attention_mask"].to(self.device)
                )
            scores.extend(float(value) for value in torch.sigmoid(logits).flatten().tolist())
        return scores


def load(name: str) -> LocalDetector:
    """Download (once, into the cache folder) and load the detector ``name`` of ``config.LOCAL_DETECTORS`` on
    the CPU, at its pinned revision."""
    if name not in config.LOCAL_DETECTORS:
        raise LocalDetectorError(
            f"unknown local detector {name!r}; known: {', '.join(config.LOCAL_DETECTORS)}"
        )
    cache_dir()
    _torch()
    try:
        from huggingface_hub import hf_hub_download
        from transformers import AutoConfig, AutoTokenizer
    except ImportError as exc:
        raise LocalDetectorError(f"transformers is not installed; {INSTALL_HINT}") from exc
    repo, revision = config.LOCAL_DETECTORS[name]
    model_config = AutoConfig.from_pretrained(repo, revision=revision)
    tokenizer = AutoTokenizer.from_pretrained(repo, revision=revision)
    weights = Path(hf_hub_download(repo, WEIGHTS_FILE, revision=revision))
    model = build_model(model_config)
    load_weights(model, weights)
    return LocalDetector(name, model, tokenizer)


def score_all(texts: Sequence[str], names: Sequence[str] | None = None) -> dict[str, list[float]]:
    """Scores of ``texts`` by each detector (loaded one after the other, to keep memory low)."""
    out: dict[str, list[float]] = {}
    for name in names or list(config.LOCAL_DETECTORS):
        detector = load(name)
        out[name] = detector.score(texts)
        del detector
    return out


__all__ = [
    "CACHE_VARS",
    "INSTALL_HINT",
    "WEIGHTS_FILE",
    "LocalDetector",
    "LocalDetectorError",
    "build_model",
    "cache_dir",
    "load",
    "load_weights",
    "score_all",
]
