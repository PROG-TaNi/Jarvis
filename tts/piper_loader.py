"""Load a Piper voice that stays light on the laptop.

piper-tts 1.8's PiperVoice.load() builds its onnxruntime session with default
SessionOptions, which uses every core and keeps all the memory it ever needed.
This builds the same PiperVoice with a capped thread count, and gives spare
memory back after each sentence.
"""
from __future__ import annotations

import json
from pathlib import Path

import onnxruntime
from piper import PiperVoice
from piper.config import PiperConfig


class _FrugalSession:
    """An onnxruntime session that returns its working memory after every run.

    Without this, a few long sentences leave the two voices holding over 600 MB instead of about 180.
    It makes a sentence take about a fifth longer to prepare.
    """

    def __init__(self, session: onnxruntime.InferenceSession):
        self._session = session
        self._options = onnxruntime.RunOptions()
        self._options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")

    def run(self, outputs, inputs, options=None):
        return self._session.run(outputs, inputs, options or self._options)

    def __getattr__(self, name):
        return getattr(self._session, name)


def load_voice(model_path: str | Path, threads: int = 2) -> PiperVoice:
    model_path = Path(model_path)
    config_path = Path(f"{model_path}.json")
    config = PiperConfig.from_dict(json.loads(config_path.read_text(encoding="utf-8")))

    so = onnxruntime.SessionOptions()
    so.intra_op_num_threads = max(1, int(threads))
    so.inter_op_num_threads = 1
    so.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    session = onnxruntime.InferenceSession(str(model_path), sess_options=so,
                                           providers=["CPUExecutionProvider"])
    return PiperVoice(session=_FrugalSession(session), config=config, download_dir=model_path.parent)
