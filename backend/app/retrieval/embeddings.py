"""Pinned MiniLM model preparation and one CPU encoder per process."""

import atexit
import os
from hashlib import file_digest
from multiprocessing import get_context
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.request import urlopen

import numpy as np

from ..ingestion.embedding_tokens import EMBEDDING_LIMIT, MODEL, REVISION, TOKENIZER_SHA256

DIMENSIONS = 384
WEIGHTS_SHA256 = "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db"
DEFAULT_MODEL_DIR = Path(".cache/mlens/minilm/model") / REVISION
MODEL_FILES = (
    "config.json", "config_sentence_transformers.json", "model.safetensors", "modules.json",
    "sentence_bert_config.json", "special_tokens_map.json", "tokenizer.json",
    "tokenizer_config.json", "vocab.txt", "1_Pooling/config.json",
)
MODEL_METADATA = {
    "name": MODEL, "revision": REVISION, "weights_sha256": WEIGHTS_SHA256,
    "tokenizer_sha256": TOKENIZER_SHA256, "max_input_tokens": EMBEDDING_LIMIT,
    "dimensions": DIMENSIONS, "normalized": True,
}


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_model_files(directory: Path) -> None:
    if any(not (directory / name).is_file() for name in MODEL_FILES):
        raise ValueError("MiniLM weights or configuration missing; run the index builder to prepare the model.")
    if (
        sha256_file(directory / "model.safetensors") != WEIGHTS_SHA256
        or sha256_file(directory / "tokenizer.json") != TOKENIZER_SHA256
    ):
        raise ValueError("MiniLM cache checksum mismatch; remove or move the damaged model folder and rebuild.")


def prepare_model(directory: Path) -> None:
    """Download only the pinned model's required files; no remote Python code."""
    if not directory.exists():
        directory.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=directory.parent) as temp:
            staging = Path(temp) / "model"
            for name in MODEL_FILES:
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
                with urlopen(url, timeout=90) as response, target.open("wb") as stream:
                    copyfileobj(response, stream)
            check_model_files(staging)
            try:
                staging.rename(directory)
            except OSError:
                if not directory.is_dir():
                    raise
    check_model_files(directory)


def checked_vectors(vectors: np.ndarray, count: int) -> np.ndarray:
    matrix = np.ascontiguousarray(vectors, dtype=np.float32)
    if matrix.shape != (count, DIMENSIONS) or not np.isfinite(matrix).all():
        raise ValueError(f"Expected {count} finite {DIMENSIONS}-dimensional embeddings.")
    if not np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5):
        raise ValueError("MiniLM vectors must have unit length for cosine search.")
    return matrix


class MiniLMEncoder:
    def __init__(self, model_dir: Path):
        from sentence_transformers import SentenceTransformer

        check_model_files(model_dir)
        self.model = SentenceTransformer(
            str(model_dir), device="cpu", local_files_only=True, trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )
        if (
            self.model.get_embedding_dimension() != DIMENSIONS
            or self.model.max_seq_length != EMBEDDING_LIMIT
        ):
            raise ValueError("MiniLM has incompatible embedding dimensions or token limits.")

    def encode(self, texts: list[str], expected_tokens: list[int] | None = None) -> np.ndarray:
        lengths = [
            len(ids) for ids in self.model.tokenizer(
                texts, add_special_tokens=True, truncation=False, padding=False,
                return_attention_mask=False,
            )["input_ids"]
        ]
        if any(length > EMBEDDING_LIMIT for length in lengths):
            raise ValueError(f"Input exceeds {EMBEDDING_LIMIT} MiniLM tokens and would be truncated.")
        if expected_tokens is not None and lengths != expected_tokens:
            raise ValueError("Runtime tokenizer disagrees with Phase 5 token counts; rebuild compatible chunks.")
        vectors = self.model.encode(
            texts, batch_size=16, show_progress_bar=False, normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return checked_vectors(vectors, len(texts))


def _encode_in_worker(connection, model_dir: Path) -> None:
    try:
        _serve_encoder(connection, model_dir)
    except KeyboardInterrupt:
        # Windows sends the server's Ctrl+C to its encoder worker as well.
        return


def _serve_encoder(connection, model_dir: Path) -> None:
    with connection:
        try:
            encoder = MiniLMEncoder(model_dir)
        except (ValueError, ImportError, OSError, RuntimeError) as error:
            connection.send(("error", str(error)))
            return
        connection.send(("ready", None))
        while True:
            try:
                request = connection.recv()
            except EOFError:
                return
            if request is None:
                return
            try:
                connection.send(("vectors", encoder.encode(*request)))
            except (ValueError, RuntimeError) as error:
                connection.send(("error", str(error)))


class WindowsEncoder:
    """Isolate PyTorch's OpenMP runtime from native FAISS on Windows."""

    def __init__(self, model_dir: Path):
        context = get_context("spawn")
        self.connection, child = context.Pipe()
        self.worker = context.Process(target=_encode_in_worker, args=(child, model_dir), daemon=True)
        self.lock = Lock()
        self.worker.start()
        child.close()
        try:
            self._receive("ready")
        except (ValueError, OSError):
            self.close()
            raise
        atexit.register(self.close)

    def _receive(self, expected: str):
        if not self.connection.poll(120):
            self.close()
            raise ValueError("The MiniLM worker timed out.")
        try:
            state, value = self.connection.recv()
        except (EOFError, OSError) as error:
            raise ValueError("The MiniLM worker ended unexpectedly.") from error
        if state != expected:
            raise ValueError(f"MiniLM worker: {value}")
        return value

    def encode(self, texts: list[str], expected_tokens: list[int] | None = None) -> np.ndarray:
        with self.lock:
            if not self.worker.is_alive() or self.connection.closed:
                raise ValueError("The MiniLM worker is no longer running; restart the retrieval process.")
            self.connection.send((texts, expected_tokens))
            return self._receive("vectors")

    def close(self) -> None:
        if self.connection.closed:
            return
        if self.worker.is_alive():
            try:
                self.connection.send(None)
            except (BrokenPipeError, OSError):
                pass
        self.connection.close()
        self.worker.join(timeout=2)
        if self.worker.is_alive():
            self.worker.terminate()
            self.worker.join()


def _create_encoder(model_dir: Path) -> MiniLMEncoder | WindowsEncoder:
    if os.name == "nt":
        return WindowsEncoder(model_dir)
    return MiniLMEncoder(model_dir)


_encoder: MiniLMEncoder | WindowsEncoder | None = None
_encoder_dir: Path | None = None
_load_lock = Lock()


def get_encoder(model_dir: Path) -> MiniLMEncoder | WindowsEncoder:
    """Serialize first initialization so concurrent requests cannot load it twice."""
    global _encoder, _encoder_dir
    location = model_dir.resolve()
    with _load_lock:
        if _encoder is None:
            _encoder = _create_encoder(location)
            _encoder_dir = location
        elif _encoder_dir != location:
            raise ValueError("This process already loaded MiniLM from another directory.")
        return _encoder
