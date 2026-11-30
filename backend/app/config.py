from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Gemini cosine bounds fitted to the labeled synthetic fixture, not to real leads.
DEFAULT_RANKING_SIM_LOW = 0.695
DEFAULT_RANKING_SIM_HIGH = 0.7425


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_path: Path = Field(
        default=Path("backend/data/edxso.sqlite3"),
        validation_alias=AliasChoices("SQLITE_DB_PATH", "DATABASE_PATH", "database_path"),
    )
    retention_days: PositiveInt = 30
    posts_per_run: PositiveInt = 5
    data_mode: Literal["api", "supplied", "test"] = "test"
    test_dataset_path: Path = Path("backend/data/test_dataset/dataset.json")
    supplied_file_path: Path | None = None
    frontend_origin: str = "http://localhost:3000"
    comment_excerpt_max_chars: int = Field(default=280, ge=1, le=280)
    data_provider_name: str = "licensed provider"
    data_provider_base_url: str = ""
    data_provider_api_key: SecretStr = SecretStr("")
    data_provider_search_path: str = "/posts/search"
    data_provider_comments_path: str = "/comments"
    data_provider_field_mapping: dict[str, dict[str, str]] = Field(default_factory=dict)
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    embedding_base_url: str = ""
    embedding_api_key: SecretStr = SecretStr("")
    embedding_model: str = ""
    llm_batch_size: PositiveInt = 5
    llm_use_response_format: bool = True
    llm_max_calls: PositiveInt | None = None
    ranking_sim_low: float = Field(
        default=DEFAULT_RANKING_SIM_LOW,
        ge=-1,
        le=1,
        validation_alias=AliasChoices("SIM_LOW", "RANKING_SIM_LOW", "ranking_sim_low"),
    )
    ranking_sim_high: float = Field(
        default=DEFAULT_RANKING_SIM_HIGH,
        ge=-1,
        le=1,
        validation_alias=AliasChoices("SIM_HIGH", "RANKING_SIM_HIGH", "ranking_sim_high"),
    )
    explain_with_llm: bool = False

    @field_validator("database_path", "test_dataset_path", "supplied_file_path", mode="before")
    @classmethod
    def resolve_project_path(cls, path: Path | str | None) -> Path | None:
        return (PROJECT_ROOT / path).resolve() if path else None

    @model_validator(mode="after")
    def check_similarity_bounds(self) -> "Settings":
        if self.ranking_sim_low >= self.ranking_sim_high:
            raise ValueError("RANKING_SIM_LOW must be lower than RANKING_SIM_HIGH.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
