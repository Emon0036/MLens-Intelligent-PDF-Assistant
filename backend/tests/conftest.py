"""Share a single offline extraction of the real textbook across integration tests."""

import json

import pytest

from app.config import PROJECT_ROOT, Settings
from app.ingestion.extract import extract_textbook


@pytest.fixture(scope="session")
def textbook_path():
    path = PROJECT_ROOT / Settings().pdf_path
    if not path.is_file():
        pytest.skip("The supplied MLens textbook is not present locally.")
    return path


@pytest.fixture(scope="session")
def extracted(tmp_path_factory, textbook_path):
    directory = tmp_path_factory.mktemp("textbook-extraction")
    extract_textbook(textbook_path, directory)
    names = ("pages", "text", "tables", "document_manifest", "inspection_report")
    payloads = {
        name: json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
        for name in names
    }
    return directory, payloads
