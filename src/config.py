"""Application configuration and environment settings."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from pydantic import BaseModel, Field, model_validator


class BudgetThresholds(BaseModel):
    """Upper-bound cutoffs (cost for two) defining low, medium, and high tiers."""

    low_max: int = Field(default=500, gt=0)
    medium_max: int = Field(default=1200, gt=0)

    @model_validator(mode="after")
    def validate_ordering(self) -> BudgetThresholds:
        """Ensure low_max is strictly less than medium_max."""
        if self.low_max >= self.medium_max:
            raise ValueError(
                f"BUDGET_LOW_MAX ({self.low_max}) must be strictly less than "
                f"BUDGET_MEDIUM_MAX ({self.medium_max})."
            )
        return self

    def classify(self, estimated_cost: float | int | None) -> str | None:
        """Map a positive estimated cost into 'low', 'medium', or 'high'."""
        if estimated_cost is None or estimated_cost <= 0:
            return None
        if estimated_cost <= self.low_max:
            return "low"
        if estimated_cost <= self.medium_max:
            return "medium"
        return "high"

    def as_ranges(self) -> dict[str, tuple[int, int | None]]:
        """Return explicit (min_exclusive_or_zero, max_inclusive) tier bounds."""
        return {
            "low": (0, self.low_max),
            "medium": (self.low_max, self.medium_max),
            "high": (self.medium_max, None),
        }


class Settings(BaseModel):
    """Validated runtime settings loaded from environment variables."""

    llm_provider: str = Field(default="groq", min_length=1)
    llm_model: str = Field(default="llama-3.1-8b-instant", min_length=1)
    llm_api_key: str = Field(default="")
    dataset_name: str = Field(
        default="ManikaSaini/zomato-restaurant-recommendation",
        min_length=1,
    )
    raw_data_dir: Path = Field(default=Path("data/raw"))
    processed_data_path: Path = Field(default=Path("data/processed/restaurants.parquet"))
    candidate_pool_size: int = Field(default=25, ge=1)
    default_top_n: int = Field(default=5, ge=1)
    budget_thresholds: BudgetThresholds = Field(default_factory=BudgetThresholds)

    @model_validator(mode="after")
    def validate_bounds(self) -> Settings:
        """Validate cross-field pool size and path constraints."""
        if self.default_top_n > self.candidate_pool_size:
            raise ValueError(
                f"DEFAULT_TOP_N ({self.default_top_n}) cannot exceed "
                f"CANDIDATE_POOL_SIZE ({self.candidate_pool_size})."
            )
        if not str(self.processed_data_path).strip():
            raise ValueError("PROCESSED_DATA_PATH must not be blank.")
        return self

    def require_llm_api_key(self) -> str:
        """Return configured LLM API key or raise an actionable error if missing."""
        key = self.llm_api_key.strip()
        if not key or key.casefold() in {
            "your_api_key_here",
            "your_groq_api_key_here",
            "your_gemini_api_key_here",
        }:
            raise ValueError(
                "LLM_API_KEY is not configured. Set a valid LLM_API_KEY in your "
                "environment or .env file before invoking the live LLM engine."
            )
        return key


def load_settings(env_file: str | Path | None = None) -> Settings:
    """Load and validate application settings from environment variables."""
    dotenv_target = env_file if env_file is not None else find_dotenv(usecwd=True)
    if dotenv_target:
        load_dotenv(dotenv_path=dotenv_target, override=False)

    low_max = int(os.getenv("BUDGET_LOW_MAX", "500"))
    medium_max = int(os.getenv("BUDGET_MEDIUM_MAX", "1200"))
    llm_provider = os.getenv("LLM_PROVIDER", "groq").strip()
    provider_name = llm_provider.lower()
    llm_api_key = os.getenv("LLM_API_KEY", "").strip()
    if not llm_api_key or llm_api_key == "your_api_key_here":
        if provider_name == "groq":
            llm_api_key = os.getenv("GROQ_API_KEY", "").strip()
        elif provider_name == "gemini":
            llm_api_key = os.getenv("GEMINI_API_KEY", "").strip()

    return Settings(
        llm_provider=llm_provider,
        llm_model=os.getenv("LLM_MODEL", "llama-3.1-8b-instant").strip(),
        llm_api_key=llm_api_key,
        dataset_name=os.getenv(
            "DATASET_NAME", "ManikaSaini/zomato-restaurant-recommendation"
        ).strip(),
        raw_data_dir=Path(os.getenv("RAW_DATA_DIR", "data/raw").strip()),
        processed_data_path=Path(
            os.getenv("PROCESSED_DATA_PATH", "data/processed/restaurants.parquet").strip()
        ),
        candidate_pool_size=int(os.getenv("CANDIDATE_POOL_SIZE", "25")),
        default_top_n=int(os.getenv("DEFAULT_TOP_N", "5")),
        budget_thresholds=BudgetThresholds(low_max=low_max, medium_max=medium_max),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return load_settings()


_default_settings = get_settings()

LLM_PROVIDER: str = _default_settings.llm_provider
LLM_MODEL: str = _default_settings.llm_model
LLM_API_KEY: str = _default_settings.llm_api_key
DATASET_NAME: str = _default_settings.dataset_name
RAW_DATA_DIR: Path = _default_settings.raw_data_dir
PROCESSED_DATA_PATH: Path = _default_settings.processed_data_path
CANDIDATE_POOL_SIZE: int = _default_settings.candidate_pool_size
DEFAULT_TOP_N: int = _default_settings.default_top_n
BUDGET_THRESHOLDS: BudgetThresholds = _default_settings.budget_thresholds
