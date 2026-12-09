"""Build or refresh the local figure artifacts independently of the web API."""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from ..config import PROJECT_ROOT, Settings
from .artifacts import write_file, write_json
from .extract import ExtractionError, read_textbook
from .figure_layout import FIGURE_PAGES, FigureCrop, crop_figures
from .figure_reviews import (
    initialize_figure_review_ledger,
    load_figure_review_ledger,
    resolve_ledger_path,
)
from .figure_vision import PROMPT_VERSION, GeminiVision, VisionDescription, VisionFailure

REVIEW_STATES = ("automatically_generated", "manually_checked", "corrected", "pending")
LEGACY_MODEL = "gemini-3.1-flash-lite"
LEGACY_PROMPT_VERSION = "figure-vision-v1"


def digest(value: object) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(data.encode("utf-8")).hexdigest()


def read_caption_source(output: Path, pdf_sha256: str) -> list[dict]:
    manifest = json.loads((output / "document_manifest.json").read_text(encoding="utf-8"))
    text = (output / "text.json").read_bytes()
    if (
        manifest["source"]["sha256"] != pdf_sha256
        or manifest["output_sha256"]["text.json"] != sha256(text).hexdigest()
    ):
        raise ExtractionError("Text extraction does not match the PDF or its manifest; rerun offline ingestion.")
    return json.loads(text)


def cache_key(crop: FigureCrop, source_sha256: str, model: str, prompt_version: str = PROMPT_VERSION) -> str:
    return digest([
        source_sha256, crop.metadata["image_sha256"], crop.metadata["caption"],
        model, prompt_version,
    ])


def read_cache(path: Path, key: str) -> VisionDescription | None:
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
        description = entry["description"]
        if entry["cache_key"] == key and entry["description_sha256"] == digest(description):
            return VisionDescription.model_validate(description)
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def describe_crop(crop: FigureCrop, path: Path, key: str, model: str, client, rebuild: bool,
                  reason: str | None) -> tuple[VisionDescription | None, dict, VisionFailure | None]:
    cached = read_cache(path, key)
    generation = {"api": "interactions", "model": model, "prompt_version": PROMPT_VERSION, "cache_key": key}
    if cached is not None and not rebuild:
        return cached, {**generation, "state": "generated"}, None
    failure = None
    if client is not None:
        try:
            description = client.describe(crop)
            value = description.model_dump()
            write_json(path, {
                "cache_key": key, "description_sha256": digest(value), "description": value,
            })
            return description, {**generation, "state": "generated"}, None
        except VisionFailure as error:
            failure = error
            reason = error.reason
    if cached is not None:
        return cached, {**generation, "state": "generated", "rebuild_error": reason}, failure
    state = "pending" if not reason or reason == "not_requested" else "blocked"
    if failure and not failure.halt:
        state = "failed"
    return None, {**generation, "state": state, "reason": reason or "not_requested"}, failure


def apply_review(crop: FigureCrop, generated: VisionDescription | None, review_book: dict) -> dict:
    record = crop.metadata.copy()
    number, image_hash = record["number"], record["image_sha256"]
    crop_checked = review_book["crop_sha256"].get(number) == image_hash
    review = review_book["descriptions"].get(number, {}) if crop_checked else {}
    candidate = generated.model_dump() if generated is not None else None
    generated_hash = digest(candidate) if candidate is not None else None
    matches_review = generated_hash is not None and review.get("model_description_sha256") == generated_hash
    if replacement := review.get("replacement"):
        description = VisionDescription.model_validate(replacement)
        if description.caption != record["caption"]:
            raise ExtractionError(f"{record['label']}: reviewed description caption no longer matches the PDF.")
        value = description.model_dump()
        source = "manual_pdf_review"
        corrected = matches_review and value != candidate
        status = "corrected" if corrected else "manually_checked"
    elif candidate is not None:
        corrections = review.get("corrections") if matches_review else None
        if corrections:
            value = VisionDescription.model_validate({**candidate, **corrections}).model_dump()
            source, status = "gemini_with_manual_corrections", "corrected"
        else:
            value, source = candidate, "gemini"
            status = "manually_checked" if matches_review else "automatically_generated"
    else:
        value, source, status = None, None, "pending"
    record.update({
        "crop_review": "manually_checked" if crop_checked else "pending",
        "description": value,
        "description_source": source,
        "model_description_sha256": generated_hash,
        "review_status": status,
        "review_notes": review.get("notes") if status in {"manually_checked", "corrected"} else None,
    })
    return record


def build_figures(
    pdf_path: Path, extracted_dir: Path, figure_dir: Path, settings: Settings, *,
    describe: bool = False, rebuild: bool = False, selected: str | None = None,
    client_factory: Callable[[str, str], GeminiVision] = GeminiVision,
    progress=lambda message: None, preflight_blocker: str | None = None,
    review_ledger_path: Path | None = None, initialize_reviews: bool = False,
) -> dict:
    pages, _, source_sha256, pdf_bytes = read_textbook(pdf_path)
    captions = read_caption_source(extracted_dir, source_sha256)
    crops = crop_figures(pdf_bytes, pages, captions)
    ledger_path = resolve_ledger_path(review_ledger_path or settings.figure_reviews_path)
    if initialize_reviews:
        initialize_figure_review_ledger(ledger_path, [crop.metadata["number"] for crop in crops])
    rules = load_figure_review_ledger(ledger_path)
    # Publish all crops before network work. A failed call must not lose local artwork.
    for crop in crops:
        write_file(figure_dir / crop.metadata["image"], crop.png)

    model = settings.vision_model
    wants_vision = describe or rebuild
    has_key = bool(settings.gemini_api_key and settings.gemini_api_key.get_secret_value().strip())
    blocked = preflight_blocker if wants_vision else None
    if wants_vision and not has_key:
        blocked = "missing_backend_gemini_key"
    client = client_factory(settings.gemini_api_key.get_secret_value(), model) if wants_vision and not blocked else None
    records = []
    try:
        for crop in crops:
            requested = wants_vision and (selected is None or selected == crop.metadata["number"])
            key = cache_key(crop, source_sha256, model)
            description, generation, failure = describe_crop(
                crop, extracted_dir / "figure_cache" / f"{key}.json", key, model,
                client if requested and not blocked else None, rebuild and requested,
                blocked if requested else "not_requested",
            )
            if failure and failure.halt:
                blocked = failure.reason
            if description is None:
                # Pre-migration descriptions are still useful as evidence from
                # the same crop. Keep their API/model attribution explicit.
                previous_key = cache_key(crop, source_sha256, LEGACY_MODEL, LEGACY_PROMPT_VERSION)
                description = read_cache(extracted_dir / "figure_cache" / f"{previous_key}.json", previous_key)
                if description is not None:
                    generation = {
                        "state": "generated", "api": "generateContent",
                        "model": LEGACY_MODEL, "prompt_version": LEGACY_PROMPT_VERSION,
                        "cache_key": previous_key, "interactions": generation,
                    }
            record = apply_review(crop, description, rules)
            record["generation"] = generation
            records.append(record)
            progress(f"{record['label']}: {generation['state']}"
                     + (f" ({generation['reason']})" if generation.get("reason") else ""))
    finally:
        if client is not None:
            client.close()
    reviews = Counter(record["review_status"] for record in records)
    generation_states = Counter(record["generation"]["state"] for record in records)
    report = {
        "source_sha256": source_sha256,
        "figure_count": len(records),
        "interactions_model": model,
        "interactions_preflight_blocker": preflight_blocker,
        "crops_manually_checked": sum(record["crop_review"] == "manually_checked" for record in records),
        "description_review_counts": {state: reviews[state] for state in REVIEW_STATES},
        "generation_counts": {state: generation_states[state] for state in ("generated", "blocked", "failed", "pending")},
        "figures": [
            {key: record[key] for key in ("label", "pdf_page", "image", "crop_review", "review_status",
                                         "description_source", "review_notes", "generation")}
            for record in records
        ],
    }
    write_json(extracted_dir / "figures.json", records)
    write_json(extracted_dir / "figure_verification_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract textbook figure crops and optionally describe them with Gemini.")
    parser.add_argument("--pdf", type=Path, help="Override the configured textbook path.")
    parser.add_argument("--extracted-dir", type=Path, default=Path("backend/data/extracted"))
    parser.add_argument("--figure-dir", type=Path, default=Path("backend/data/figures"))
    parser.add_argument("--review-ledger", type=Path, help="Override MLENS_FIGURE_REVIEWS_PATH.")
    parser.add_argument(
        "--init-review-ledger", action="store_true",
        help="Create an empty local ledger for the extracted figure inventory; never overwrites an existing file.",
    )
    parser.add_argument("--describe", action="store_true", help="Request Gemini descriptions for cache misses.")
    parser.add_argument("--rebuild", action="store_true", help="Request fresh descriptions even when cached.")
    parser.add_argument("--figure", choices=FIGURE_PAGES, help="Limit Gemini requests to this figure number.")
    arguments = parser.parse_args()
    settings = Settings()
    try:
        report = build_figures(
            PROJECT_ROOT / (arguments.pdf or settings.pdf_path), PROJECT_ROOT / arguments.extracted_dir,
            PROJECT_ROOT / arguments.figure_dir, settings, describe=arguments.describe,
            rebuild=arguments.rebuild, selected=arguments.figure,
            review_ledger_path=arguments.review_ledger,
            initialize_reviews=arguments.init_review_ledger,
            progress=lambda message: print(message, flush=True),
        )
    except ValidationError:
        print("Figure extraction failed: invalid stored figure metadata.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, ExtractionError) as error:
        print(f"Figure extraction failed: {error}", file=sys.stderr)
        return 1
    print(f"Saved {report['figure_count']} figure crops. Gemini: {report['generation_counts']}.")
    if arguments.init_review_ledger:
        print("The new ledger contains no approved descriptions; review each local crop before rebuilding.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
