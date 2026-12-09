import asyncio
import json
from hashlib import sha256
from shutil import copyfile
from threading import get_ident

import httpx2
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT, Settings
from app.document import DocumentStore, PNG_SIGNATURE
from app.ingestion.extract import TEXTBOOK_SHA256
from app.ingestion.figures import build_figures
from app.main import create_app
from app.retrieval.index import DEFAULT_INDEX_DIR


class NoAnswerNeeded:
    def answer(self, question):
        raise AssertionError("Document endpoints must not call the answer service.")


def _build_document_assets(extracted, textbook_path, figure_dir):
    extracted_dir, _ = extracted
    build_figures(
        textbook_path, extracted_dir, figure_dir,
        Settings(_env_file=None, GEMINI_API_KEY=None),
    )
    return extracted_dir


@pytest.fixture
def document_client(textbook_path):
    if not (PROJECT_ROOT / "backend/data/extracted/document_manifest.json").is_file():
        pytest.skip("Run textbook extraction to verify the document endpoints.")
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path)
    with TestClient(create_app(settings, answer_service=NoAnswerNeeded())) as client:
        yield client


def test_document_metadata_and_original_bytes(document_client, textbook_path):
    result = document_client.get("/document")
    assert result.status_code == 200
    metadata = result.json()
    assert metadata["pdf_page_count"] == len(metadata["page_labels"]) == 48
    assert metadata["page_labels"][32] == "29"
    assert metadata["sha256"] == TEXTBOOK_SHA256
    assert len(metadata["tables"]) == 15 and len(metadata["figures"]) == 18

    response = document_client.get("/document/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline;")
    assert response.content == textbook_path.read_bytes()


def test_physical_page_33_render_is_the_reference_pdf_page(document_client, textbook_path):
    response = document_client.get("/document/pages/33")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-pdf-page"] == "33"
    assert response.content.startswith(PNG_SIGNATURE)
    with pymupdf.open(textbook_path) as pdf:
        expected = pdf[32].get_pixmap(dpi=144, alpha=False).tobytes("png")
    assert response.content == expected
    assert document_client.get("/document/pages/33").content == response.content


def test_verified_figure_and_structured_table(document_client):
    figure = document_client.get("/document/figures/figure-7.1.1")
    assert figure.status_code == 200 and figure.headers["content-type"] == "image/png"
    assert figure.content == (PROJECT_ROOT / "backend/data/figures/figure-7.1.1.png").read_bytes()
    result = document_client.get("/document/tables/table-5.3.1")
    assert result.status_code == 200
    table = result.json()
    assert (table["label"], table["pdf_page"]) == ("Table 5.3.1", 25)
    assert table["rows"] and table["merged_cells"]
    assert document_client.get("/document/tables/table-A.1.1").status_code == 200


def test_missing_review_ledger_disables_unverified_figures_only(extracted, textbook_path, tmp_path):
    extracted_dir = _build_document_assets(extracted, textbook_path, tmp_path / "crops")
    settings = Settings(
        _env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path,
        extracted_dir=extracted_dir, figure_dir=tmp_path / "crops",
        figure_reviews_path=tmp_path / "not-created.json",
    )
    with TestClient(create_app(settings, answer_service=NoAnswerNeeded())) as client:
        metadata = client.get("/document").json()
        assert metadata["figures"] == [] and not metadata["figures_ready"]
        assert len(metadata["tables"]) == 15 and metadata["tables_ready"]
        assert client.get("/document/figures/figure-7.1.1").status_code == 503
        assert client.get("/document/pages/33").status_code == 200
        assert client.get("/document/pdf").status_code == 200
        assert client.get("/document/tables/table-5.3.1").status_code == 200


def test_custom_partial_ledger_serves_only_its_verified_crop(extracted, textbook_path, tmp_path):
    extracted_dir = _build_document_assets(extracted, textbook_path, tmp_path / "crops")
    figures = json.loads((extracted_dir / "figures.json").read_bytes())
    reviewed = next(figure for figure in figures if figure["number"] == "7.1.1")
    ledger_path = tmp_path / "custom-ledger.json"
    ledger_path.write_text(json.dumps({
        "crop_sha256": {reviewed["number"]: reviewed["image_sha256"]},
        "descriptions": {},
    }), encoding="utf-8")
    settings = Settings(
        _env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path, extracted_dir=extracted_dir,
        figure_dir=tmp_path / "crops", figure_reviews_path=ledger_path,
    )
    with TestClient(create_app(settings, answer_service=NoAnswerNeeded())) as client:
        metadata = client.get("/document").json()
        assert [figure["label"] for figure in metadata["figures"]] == [reviewed["label"]]
        assert not metadata["figures_ready"]
        assert client.get("/document/figures/figure-7.1.1").status_code == 200
        assert client.get("/document/figures/figure-7.1.2").status_code == 503


@pytest.mark.parametrize("path", [
    "/document/pages/0", "/document/pages/49", "/document/pages/invalid",
    "/document/figures/figure-7.1.1.png", "/document/tables/table-5.3.1.json",
])
def test_invalid_page_or_asset_identifier_is_rejected(document_client, path):
    assert document_client.get(path).status_code == 422


@pytest.mark.parametrize("path", [
    "/document/figures/figure-7.1.99",
    "/document/tables/table-5.3.99",
    "/document/figures/%2e%2e%2fMachine_Learning_Essentials.pdf",
    "/document/tables/%2e%2e%5c.env",
])
def test_unknown_or_traversal_path_never_serves_a_file(document_client, path):
    result = document_client.get(path)
    assert result.status_code in {404, 422}
    assert result.headers["content-type"].startswith("application/json")


def test_missing_source_degrades_document_endpoints_safely(tmp_path):
    missing = tmp_path / "private-missing-name.pdf"
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, pdf_path=missing)
    with TestClient(create_app(settings, answer_service=NoAnswerNeeded())) as client:
        health = client.get("/health").json()
        assert health["status"] == "ok" and not health["ready"] and not health["document_ready"]
        result = client.get("/document/pdf")
        assert result.status_code == 503 and missing.name not in result.text


def test_unverified_figure_does_not_disable_original_pdf_or_tables(textbook_path, tmp_path):
    original = PROJECT_ROOT / "backend/data/figures"
    if not original.is_dir():
        pytest.skip("Run figure extraction before checking the verification boundary.")
    for picture in original.glob("figure-*.png"):
        copyfile(picture, tmp_path / picture.name)
    (tmp_path / "figure-7.1.1.png").write_bytes(PNG_SIGNATURE + b"unverified replacement")
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path, figure_dir=tmp_path)
    with TestClient(create_app(settings, answer_service=NoAnswerNeeded())) as client:
        assert client.get("/document/figures/figure-7.1.1").status_code == 503
        assert client.get("/document/pdf").status_code == 200
        assert client.get("/document/tables/table-5.3.1").status_code == 200
        metadata = client.get("/document").json()
        assert metadata["figures"] == [] and not metadata["figures_ready"]


def test_corrupted_table_does_not_serve_unverified_rows(textbook_path, tmp_path):
    extracted = PROJECT_ROOT / "backend/data/extracted"
    inputs = ("document_manifest.json", "text.json", "figures.json", "figure_verification_report.json")
    if not all((extracted / name).is_file() for name in inputs):
        pytest.skip("Run textbook and figure extraction before checking the table verification boundary.")
    for name in inputs:
        copyfile(extracted / name, tmp_path / name)
    (tmp_path / "tables.json").write_text("[]", encoding="utf-8")
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path, extracted_dir=tmp_path)
    with TestClient(create_app(settings, answer_service=NoAnswerNeeded())) as client:
        assert client.get("/document/tables/table-5.3.1").status_code == 503
        assert client.get("/document/figures/figure-7.1.1").status_code == 200
        assert client.get("/document/pdf").status_code == 200


def test_real_corrupt_index_is_not_rebuilt_on_ask(textbook_path, tmp_path):
    processed = PROJECT_ROOT / "backend/data/processed"
    manifest_path = processed / DEFAULT_INDEX_DIR.name / "index_manifest.json"
    if not manifest_path.is_file():
        pytest.skip("Build the retrieval index before checking corruption handling.")
    copyfile(processed / "chunks.json", tmp_path / "chunks.json")
    copyfile(processed / "chunking_report.json", tmp_path / "chunking_report.json")
    local_index = tmp_path / DEFAULT_INDEX_DIR.name
    local_index.mkdir()
    manifest = json.loads(manifest_path.read_bytes())
    copyfile(manifest_path, local_index / "index_manifest.json")
    binary = local_index / f"vectors-{manifest['index_sha256']}.faiss"
    binary.write_bytes(b"damaged native index")
    before = sha256(binary.read_bytes()).hexdigest()
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path, processed_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        assert not client.get("/health").json()["retrieval_ready"]
        for _ in range(2):
            assert client.post("/ask", json={"question": "Explain Bayes’ theorem."}).status_code == 503
        assert client.get("/document/pdf").status_code == 200
    assert sha256(binary.read_bytes()).hexdigest() == before


def test_lifespan_warms_once_and_does_not_do_sync_work_on_event_loop(monkeypatch):
    events = []

    class TinyAnswerService:
        def answer(self, question):
            events.append(("answer", get_ident()))
            return {"answer": "Test readiness.", "sources": []}

        def close(self):
            events.append(("close", get_ident()))

    def initialize(_settings):
        events.append(("initialize", get_ident()))
        return TinyAnswerService()

    monkeypatch.setattr("app.main.create_answer_service", initialize)
    monkeypatch.setattr("app.main.load_document", lambda _: DocumentStore(b"", []))

    async def scenario():
        event_loop_thread = get_ident()
        app = create_app(Settings(_env_file=None, GEMINI_API_KEY=None))
        async with app.router.lifespan_context(app):
            assert [event for event, _ in events] == ["initialize"]
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://test",
            ) as client:
                assert (await client.get("/health")).json()["ready"]
                for _ in range(2):
                    assert (await client.post("/ask", json={"question": "Sample"})).status_code == 200
        assert [event for event, _ in events] == ["initialize", "answer", "answer", "close"]
        assert all(thread != event_loop_thread for _, thread in events)

    asyncio.run(scenario())
