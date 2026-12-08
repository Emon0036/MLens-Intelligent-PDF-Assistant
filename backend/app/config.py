"""Backend settings, loaded from the environment or the repository's .env."""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MLENS_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    cors_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]
    pdf_path: Path = Path("Machine_Learning_Essentials.pdf")
    extracted_dir: Path = Path("backend/data/extracted")
    processed_dir: Path = Path("backend/data/processed")
    figure_dir: Path = Path("backend/data/figures")
    vision_model: str = "gemini-4-hydrogen"
    answer_model: str = "gemini-4-hydrogen"
    retrieval_semantic_candidates: int = Field(default=15, ge=1)
    retrieval_keyword_candidates: int = Field(default=15, ge=1)
    retrieval_top_k: int = Field(default=7, ge=1)
    retrieval_rrf_constant: int = Field(default=60, ge=1)
    gemini_api_key: SecretStr | None = Field(
        default=None, validation_alias="GEMINI_API_KEY"
    )
