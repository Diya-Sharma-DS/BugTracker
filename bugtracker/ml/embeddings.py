"""Embedding providers. Both return L2-normalised 384-d float32 vectors.

* ``minilm``  – Sentence Transformers all-MiniLM-L6-v2, run through ONNX Runtime
  (no PyTorch, so the container stays small).
* ``hashing`` – a dependency-free lexical baseline, also used by the tests.
"""

from functools import lru_cache
from pathlib import Path

import numpy as np

EMBEDDING_DIM = 384
MAX_TOKENS = 256  # the model's sentence-transformers max_seq_length


class HashingEmbedder:
    name = "hashing"

    def __init__(self) -> None:
        from sklearn.feature_extraction.text import HashingVectorizer

        self._vectorizer = HashingVectorizer(
            n_features=EMBEDDING_DIM, ngram_range=(1, 2), stop_words="english", norm="l2"
        )

    def encode(self, texts: list[str]) -> np.ndarray:
        return self._vectorizer.transform(texts).toarray().astype(np.float32)


class MiniLMEmbedder:
    name = "minilm"

    def __init__(self, model_dir: str, threads: int = 0) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        path = Path(model_dir)
        missing = [f for f in ("model.onnx", "tokenizer.json") if not (path / f).is_file()]
        if missing:
            raise FileNotFoundError(
                f"MiniLM files missing from {path}: {missing}. "
                "Run: python scripts/download_model.py"
            )
        self._tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self._tokenizer.enable_truncation(max_length=MAX_TOKENS)
        self._tokenizer.enable_padding()
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self._session = ort.InferenceSession(
            str(path / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self._inputs = {i.name for i in self._session.get_inputs()}

    def encode(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        out = np.zeros((len(texts), EMBEDDING_DIM), dtype=np.float32)
        # Batch similar lengths together so that little time is spent on padding.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        for start in range(0, len(order), batch_size):
            index = order[start : start + batch_size]
            encoded = self._tokenizer.encode_batch([texts[i][:4000] for i in index])
            feed = {
                "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
                "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
            }
            hidden = self._session.run(
                None, {k: v for k, v in feed.items() if k in self._inputs}
            )
            mask = feed["attention_mask"][..., None].astype(np.float32)
            pooled = (hidden[0] * mask).sum(axis=1) / np.clip(mask.sum(axis=1), 1e-9, None)
            out[index] = pooled / np.linalg.norm(pooled, axis=1, keepdims=True).clip(1e-12)
        return out


@lru_cache(maxsize=4)
def get_embedder(provider: str, model_dir: str = "models/minilm"):
    if provider == "hashing":
        return HashingEmbedder()
    if provider == "minilm":
        return MiniLMEmbedder(model_dir)
    raise ValueError(f"Unknown embedding provider: {provider!r}")
