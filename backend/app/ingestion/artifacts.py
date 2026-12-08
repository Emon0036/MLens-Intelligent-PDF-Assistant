"""Atomically publish one local ingestion artifact at a time."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory


def write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent, prefix=".artifact-write-") as directory:
        staged = Path(directory) / path.name
        staged.write_bytes(data)
        staged.replace(path)


def write_json(path: Path, value: object) -> None:
    write_file(path, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))
