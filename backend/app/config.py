"""Backend settings, loaded from the environment or the repository's .env."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Groq chat models verified to accept MLens's structured-output request settings.
GroqModel = Literal["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]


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
    figure_reviews_path: Path = Path("backend/app/ingestion/figure_reviews.json")
    vision_model: str = "gemini-4-hydrogen"
    answer_model: str = "gemini-4-hydrogen"
    llm_provider: Literal["groq", "gemini"] = Field(default="groq", validation_alias="LLM_PROVIDER")
    groq_model: GroqModel = Field(default="openai/gpt-oss-120b", validation_alias="GROQ_MODEL")
    # Tried in order when the primary model is rate limited or returns unusable
    # output. Each Groq model has its own free-tier token budget. Set to [] to disable.
    # qwen/qwen3.8-27b is allowed but not a default: in a 2026-12-11 live check it
    # abstained on a question the textbook answers (Definition 3.3.1).
    groq_fallback_models: list[GroqModel] = Field(
        default=["openai/gpt-oss-20b"], validation_alias="GROQ_FALLBACK_MODELS"
    )
    groq_api_key: SecretStr | None = Field(default=None, validation_alias="GROQ_API_KEY")
    retrieval_semantic_candidates: int = Field(default=15, ge=1)
    retrieval_keyword_candidates: int = Field(default=15, ge=1)
    retrieval_top_k: int = Field(default=7, ge=1)
    retrieval_rrf_constant: int = Field(default=60, ge=1)
    gemini_api_key: SecretStr | None = Field(
        default=None, validation_alias="GEMINI_API_KEY"
    )

    @property
    def active_answer_model(self) -> str:
        return self.groq_model if self.llm_provider == "groq" else self.answer_model

    @property
    def active_answer_models(self) -> tuple[str, ...]:
        if self.llm_provider != "groq":
            return (self.answer_model,)
        return tuple(dict.fromkeys([self.groq_model, *self.groq_fallback_models]))

    @property
    def active_answer_key(self) -> SecretStr | None:
        return self.groq_api_key if self.llm_provider == "groq" else self.gemini_api_key
