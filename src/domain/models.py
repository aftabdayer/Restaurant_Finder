"""Pydantic domain models matching the system data contracts."""

from __future__ import annotations

import math
import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

MAX_ADDITIONAL_PREFERENCES_LEN = 500
MAX_TOP_N = 25
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


class BudgetTier(str, Enum):
    """Categorical cost-for-two tiers."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def _require_non_empty_str(value: Any, field_name: str) -> str:
    """Validate that value is a non-blank string and return it trimmed."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


def _validate_rating(value: Any) -> float | None:
    """Validate optional rating is finite and within [0.0, 5.0]."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("rating must be a number between 0.0 and 5.0.")
    rating = float(value)
    if not math.isfinite(rating) or rating < 0.0 or rating > 5.0:
        raise ValueError("rating must be finite and between 0.0 and 5.0.")
    return round(rating, 2)


def _validate_cost(value: Any) -> int | float | None:
    """Validate optional estimated_cost is finite and strictly positive."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("estimated_cost must be a positive number.")
    if not math.isfinite(float(value)) or value <= 0:
        raise ValueError("estimated_cost must be greater than 0.")
    return value


def _normalize_tag_list(value: Any, split_commas: bool = False) -> list[str]:
    """Normalize a string or sequence of strings into deduplicated non-empty tags."""
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = value.split(",") if split_commas else [value]
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    else:
        raise ValueError("Expected a string or list of strings.")

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_items:
        if not isinstance(item, str):
            raise ValueError("All list items must be strings.")
        tag = item.strip()
        if not tag:
            continue
        key = tag.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(tag)
    return cleaned


class NormalizedRestaurant(BaseModel):
    """Canonical preprocessed restaurant record stored locally."""

    restaurant_id: str
    name: str
    location: str
    city: str
    cuisines: list[str] = Field(default_factory=list)
    estimated_cost: int | float | None = None
    budget_tier: BudgetTier | None = None
    rating: float | None = None
    highlights: list[str] = Field(default_factory=list)

    @field_validator("restaurant_id", "name", "location", "city", mode="before")
    @classmethod
    def _clean_required_strings(cls, value: Any, info: Any) -> str:
        return _require_non_empty_str(value, info.field_name)

    @field_validator("cuisines", "highlights", mode="before")
    @classmethod
    def _clean_tag_lists(cls, value: Any) -> list[str]:
        return _normalize_tag_list(value, split_commas=False)

    @field_validator("estimated_cost", mode="before")
    @classmethod
    def _clean_cost(cls, value: Any) -> int | float | None:
        return _validate_cost(value)

    @field_validator("rating", mode="before")
    @classmethod
    def _clean_rating(cls, value: Any) -> float | None:
        return _validate_rating(value)


class RecommendationRequest(BaseModel):
    """Validated user preference payload submitted to the recommendation service."""

    location: str
    budget: BudgetTier | None = None
    cuisine: list[str] = Field(default_factory=list)
    min_rating: float | None = None
    additional_preferences: str | None = None
    top_n: int = Field(default=5, ge=1, le=MAX_TOP_N)

    @field_validator("location", mode="before")
    @classmethod
    def _clean_location(cls, value: Any) -> str:
        return _require_non_empty_str(value, "location")

    @field_validator("budget", mode="before")
    @classmethod
    def _clean_budget(cls, value: Any) -> BudgetTier | None:
        if value is None:
            return None
        if isinstance(value, BudgetTier):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if not normalized:
                raise ValueError("budget must be one of 'low', 'medium', or 'high'.")
            return BudgetTier(normalized)
        raise ValueError("budget must be one of 'low', 'medium', or 'high'.")

    @field_validator("cuisine", mode="before")
    @classmethod
    def _clean_cuisine(cls, value: Any) -> list[str]:
        return _normalize_tag_list(value, split_commas=True)

    @field_validator("min_rating", mode="before")
    @classmethod
    def _clean_min_rating(cls, value: Any) -> float | None:
        return _validate_rating(value)

    @field_validator("additional_preferences", mode="before")
    @classmethod
    def _clean_additional_preferences(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("additional_preferences must be a string.")
        sanitized = _CONTROL_CHARS_RE.sub(" ", value).strip()
        if not sanitized:
            return None
        if len(sanitized) > MAX_ADDITIONAL_PREFERENCES_LEN:
            raise ValueError(
                f"additional_preferences must be at most {MAX_ADDITIONAL_PREFERENCES_LEN} characters."
            )
        return sanitized

    @field_validator("top_n", mode="before")
    @classmethod
    def _reject_bool_top_n(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("top_n must be an integer.")
        return value


class RecommendationItem(BaseModel):
    """Single ranked restaurant recommendation with grounded metadata."""

    rank: int = Field(ge=1)
    restaurant_id: str
    name: str
    cuisines: list[str] = Field(default_factory=list)
    rating: float | None = None
    estimated_cost: int | float | None = None
    explanation: str

    @field_validator("restaurant_id", "name", "explanation", mode="before")
    @classmethod
    def _clean_required_strings(cls, value: Any, info: Any) -> str:
        return _require_non_empty_str(value, info.field_name)

    @field_validator("cuisines", mode="before")
    @classmethod
    def _clean_cuisines(cls, value: Any) -> list[str]:
        return _normalize_tag_list(value, split_commas=False)

    @field_validator("rating", mode="before")
    @classmethod
    def _clean_rating(cls, value: Any) -> float | None:
        return _validate_rating(value)

    @field_validator("estimated_cost", mode="before")
    @classmethod
    def _clean_cost(cls, value: Any) -> int | float | None:
        return _validate_cost(value)


class RecommendationResponse(BaseModel):
    """Top-level response contract returned by the recommendation service."""

    summary: str | None = None
    relaxed_filters: list[str] = Field(default_factory=list)
    recommendations: list[RecommendationItem] = Field(default_factory=list)
    suggested_locations: list[str] = Field(default_factory=list)
    fallback_used: bool = False
