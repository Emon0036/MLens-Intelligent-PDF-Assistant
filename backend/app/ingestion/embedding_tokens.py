"""Count exactly the tokens used by the chosen MiniLM embedding model."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from tokenizers import Tokenizer

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
TOKENIZER_SHA256 = "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"
# The Sentence Transformers config caps sequences at 256, even though the
# underlying WordPiece tokenizer has a larger native window.
EMBEDDING_LIMIT = 256
TOKENIZER_URL = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/tokenizer.json"


class EmbeddingTokens:
    def __init__(self, path: Path, *, download: bool = False):
        if not path.is_file() and download:
            with urlopen(TOKENIZER_URL, timeout=30) as response:
                data = response.read(2_000_001)
            if sha256(data).hexdigest() != TOKENIZER_SHA256:
                raise ValueError("The downloaded MiniLM tokenizer does not match its pinned checksum.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=path.parent) as directory:
                staged = Path(directory) / "tokenizer.json"
                staged.write_bytes(data)
                staged.replace(path)
        data = path.read_bytes()
        if sha256(data).hexdigest() != TOKENIZER_SHA256:
            raise ValueError("Wrong or damaged tokenizer.json: expected the pinned MiniLM tokenizer.")
        self.tokenizer = Tokenizer.from_str(data.decode("utf-8"))
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()

    def count(self, text: str) -> int:
        return len(self.tokenizer.encode(text, add_special_tokens=True).ids)

    def offsets(self, text: str) -> list[tuple[int, int]]:
        return self.tokenizer.encode(text, add_special_tokens=False).offsets
