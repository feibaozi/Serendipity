"""Local semantic retrieval vectors, never relation decisions or investment scores."""

from pathlib import Path
from threading import RLock

import numpy as np


MODEL_PATH = Path(r"D:\Serendipity_models\Qwen3-Embedding-0.6B")
MODEL_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
QUERY_PROMPT = (
    "Instruct: Given a financial news article, retrieve research objects with "
    "potential direct business relevance or upstream/downstream exposure.\nQuery: "
)


class NewsEmbedder:
    def __init__(self, model_path: Path = MODEL_PATH):
        self.model_path = model_path
        self._model = None
        self._lock = RLock()

    def _load(self):
        if self._model is None:
            if not (self.model_path / "model.safetensors").is_file():
                raise FileNotFoundError(f"Local embedding model missing: {self.model_path}")
            import torch
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(
                str(self.model_path), local_files_only=True, device="cuda",
                model_kwargs={"dtype": torch.float16},
                processor_kwargs={"padding_side": "left"},
            )
            # Bound batch memory; callers must split longer inputs explicitly.
            self._model.max_seq_length = 4096
        return self._model

    def encode(self, texts: list[str], *, query: bool = False) -> np.ndarray:
        if not texts or any(not isinstance(t, str) or not t.strip() for t in texts):
            raise ValueError("Embedding inputs must be nonempty texts")
        with self._lock:
            model = self._load()
            prompt = QUERY_PROMPT if query else ""
            for text in texts:
                tokens = model.tokenizer(
                    prompt + text, truncation=False, add_special_tokens=True,
                )["input_ids"]
                if len(tokens) > model.max_seq_length:
                    raise ValueError("Embedding input exceeds 4096 tokens; split before encoding")
            vectors = np.asarray(model.encode(
                texts, prompt=prompt, batch_size=4, normalize_embeddings=True,
                convert_to_numpy=True, show_progress_bar=False,
            ), dtype=np.float32)
            if vectors.ndim != 2 or vectors.shape[0] != len(texts) or not np.isfinite(vectors).all():
                raise RuntimeError("Invalid embedding output")
            if not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=0.002):
                raise RuntimeError("Embedding output must have unit norm")
            return vectors


# One lazy model per process; existing background tasks own invocation.
news_embedder = NewsEmbedder()
