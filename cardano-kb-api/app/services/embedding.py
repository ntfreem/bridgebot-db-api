"""Query embeddings with the existing model (fastembed ONNX-Q BAAI/bge-small-en-v1.5, 384-d, L2-normalised).
One model instance is loaded once and reused; concurrency is bounded by a semaphore."""
import asyncio
import logging
import math
import threading
import time

from app.core.config import Settings
from app.core.errors import EmbeddingUnavailable, IncompatibleVector
from app.core.metrics import EMBED_LATENCY, EMBEDDER_UP

log = logging.getLogger("kbapi.embedding")

VECTOR_SPACE = {
    "id": "VS-1",
    "model": "BAAI/bge-small-en-v1.5",
    "runtime": "fastembed 0.9.1 (ONNX, quantised variant 'qdrant/bge-small-en-v1.5-onnx-q')",
    "dimensions": 384,
    "distance": "cosine (pgvector <=>); similarity = 1 - distance",
    "normalisation": "L2-normalised",
    "query_preprocessing": "raw query text, no instruction prefix (TextEmbedding.query_embed)",
    "document_text": "'title\\n\\npart text' per part",
    "index": "HNSW vector_cosine_ops (knowledge_chunks_embedding_idx); SET LOCAL hnsw.iterative_scan = relaxed_order",
}
DIMS = 384


def vec_literal(v) -> str:
    """BridgeBot formatting (6 decimals) for parity."""
    return "[" + ",".join(f"{float(x):.6f}" for x in v) + "]"


def validate_vector(vector: list[float], vector_space: str) -> str:
    if vector_space != VECTOR_SPACE["id"]:
        raise IncompatibleVector(f"Unsupported vector_space '{vector_space}'. Only 'VS-1' is available.")
    if len(vector) != DIMS:
        raise IncompatibleVector(f"Vector has {len(vector)} dimensions; VS-1 requires {DIMS}.")
    norm = math.sqrt(sum(x * x for x in vector))
    if not math.isfinite(norm) or norm == 0:
        raise IncompatibleVector("Vector must be finite and non-zero.")
    return vec_literal(vector)


class Embedder:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = None
        self._error: str | None = None
        self._lock = threading.Lock()
        self._sem = asyncio.Semaphore(max(1, settings.embed_concurrency))

    @property
    def loaded(self) -> bool:
        return self._model is not None

    @property
    def error(self) -> str | None:
        return self._error

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    from fastembed import TextEmbedding

                    self._model = TextEmbedding(self.settings.embed_model, cache_dir=self.settings.embed_cache,
                                                local_files_only=self.settings.embed_local_files_only)
                    self._error = None
                    EMBEDDER_UP.set(1)
                except Exception as exc:
                    self._error = type(exc).__name__
                    EMBEDDER_UP.set(0)
                    log.error("embedding model load failed", extra={"error_class": self._error})
                    raise
        return self._model

    async def preload(self) -> None:
        try:
            await asyncio.to_thread(self._load)
        except Exception:
            pass

    def _embed(self, text: str):
        return next(iter(self._load().query_embed([text])))

    async def embed(self, text: str) -> str:
        t0 = time.perf_counter()
        try:
            async with self._sem:
                vec = await asyncio.wait_for(asyncio.to_thread(self._embed, text), timeout=self.settings.embed_timeout_s)
        except asyncio.TimeoutError:
            raise EmbeddingUnavailable("Query embedding timed out.") from None
        except Exception:
            raise EmbeddingUnavailable("The embedding model is not available.") from None
        EMBED_LATENCY.observe(time.perf_counter() - t0)
        return vec_literal(vec)
