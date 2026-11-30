from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import PositiveInt, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_path: Path = Path("backend/data/edxso.sqlite3")
    retention_days: PositiveInt = 30
    posts_per_run: PositiveInt = 5
    data_mode: Literal["api", "supplied", "test"] = "test"
    test_dataset_path: Path = Path("backend/data/test_dataset/dataset.json")

    @field_validator("database_path", "test_dataset_path")
    @classmethod
    def resolve_project_path(cls, path: Path) -> Path:
        return (PROJECT_ROOT / path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
