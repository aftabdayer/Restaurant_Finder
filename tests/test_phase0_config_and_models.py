"""Phase 0 verification tests for configuration and domain models."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from src.config import (
    BUDGET_THRESHOLDS,
    CANDIDATE_POOL_SIZE,
    DATASET_NAME,
    DEFAULT_TOP_N,
    BudgetThresholds,
    Settings,
    load_settings,
)
from src.domain.models import (
    BudgetTier,
    NormalizedRestaurant,
    RecommendationItem,
    RecommendationRequest,
    RecommendationResponse,
)


def test_config_defaults_and_budget_classification() -> None:
    """Default configuration values and budget tier classification match spec."""
    assert DATASET_NAME == "ManikaSaini/zomato-restaurant-recommendation"
    assert (
        str(Settings().processed_data_path).replace("\\", "/")
        == "data/processed/restaurants.parquet"
    )
    assert CANDIDATE_POOL_SIZE == 25
    assert DEFAULT_TOP_N == 5
    assert BUDGET_THRESHOLDS.classify(350) == "low"
    assert BUDGET_THRESHOLDS.classify(500) == "low"
    assert BUDGET_THRESHOLDS.classify(900) == "medium"
    assert BUDGET_THRESHOLDS.classify(1200) == "medium"
    assert BUDGET_THRESHOLDS.classify(1800) == "high"
    assert BUDGET_THRESHOLDS.classify(None) is None
    assert BUDGET_THRESHOLDS.classify(0) is None
    assert BUDGET_THRESHOLDS.as_ranges() == {
        "low": (0, 500),
        "medium": (500, 1200),
        "high": (1200, None),
    }


def test_config_rejects_invalid_thresholds_and_pool_bounds() -> None:
    """Invalid budget cutoffs or N > K bounds must raise ValidationError."""
    with pytest.raises(ValidationError):
        BudgetThresholds(low_max=1200, medium_max=1200)

    with pytest.raises(ValidationError):
        BudgetThresholds(low_max=1500, medium_max=1000)

    with pytest.raises(ValidationError):
        Settings(candidate_pool_size=5, default_top_n=10)

    with pytest.raises(ValidationError):
        Settings(candidate_pool_size=0, default_top_n=1)


def test_config_require_llm_api_key_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline config loads without key, but live-key helper rejects placeholders."""
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    settings = load_settings()
    with pytest.raises(ValueError, match="LLM_API_KEY"):
        settings.require_llm_api_key()

    monkeypatch.setenv("LLM_API_KEY", "your_api_key_here")
    settings_placeholder = load_settings()
    with pytest.raises(ValueError, match="LLM_API_KEY"):
        settings_placeholder.require_llm_api_key()

    monkeypatch.setenv("LLM_API_KEY", "sk-test-valid-123")
    assert load_settings().require_llm_api_key() == "sk-test-valid-123"

    for placeholder in (
        "your_api_key_here",
        "your_groq_api_key_here",
        "your_gemini_api_key_here",
    ):
        with pytest.raises(ValueError, match="LLM_API_KEY"):
            Settings(llm_api_key=placeholder).require_llm_api_key()


def test_groq_provider_defaults_and_provider_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Groq is the default live provider and GROQ_API_KEY is a provider fallback."""
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-valid-123")
    monkeypatch.delenv("LLM_MODEL", raising=False)

    settings = load_settings(env_file="")

    assert settings.llm_provider == "groq"
    assert settings.llm_model == "llama-3.1-8b-instant"
    assert settings.require_llm_api_key() == "gsk-test-valid-123"


def test_normalized_restaurant_valid_and_nullable_fields() -> None:
    """NormalizedRestaurant validates canonical payloads and nullable unrated records."""
    record = NormalizedRestaurant(
        restaurant_id="rest_00142",
        name="  Truffles  ",
        location="Koramangala, Bangalore",
        city="Bangalore",
        cuisines=["American", "american", "Burger", "Cafe"],
        estimated_cost=900,
        budget_tier=BudgetTier.MEDIUM,
        rating=4.6,
        highlights=["casual dining", "quick bites"],
    )
    assert record.name == "Truffles"
    assert record.cuisines == ["American", "Burger", "Cafe"]
    assert record.budget_tier == BudgetTier.MEDIUM

    unrated = NormalizedRestaurant(
        restaurant_id="rest_00999",
        name="New Spot",
        location="Indiranagar, Bangalore",
        city="Bangalore",
        estimated_cost=None,
        budget_tier=None,
        rating=None,
    )
    assert unrated.rating is None
    assert unrated.cuisines == []


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"restaurant_id": "  ", "name": "A", "location": "B", "city": "C"},
        {"restaurant_id": "r1", "name": "", "location": "B", "city": "C"},
        {"restaurant_id": "r1", "name": "A", "location": "B", "city": "C", "rating": 5.5},
        {"restaurant_id": "r1", "name": "A", "location": "B", "city": "C", "rating": -0.1},
        {"restaurant_id": "r1", "name": "A", "location": "B", "city": "C", "rating": math.nan},
        {"restaurant_id": "r1", "name": "A", "location": "B", "city": "C", "estimated_cost": 0},
        {"restaurant_id": "r1", "name": "A", "location": "B", "city": "C", "estimated_cost": -200},
    ],
)
def test_normalized_restaurant_rejects_malformed_inputs(bad_kwargs: dict) -> None:
    """NormalizedRestaurant rejects blank identity fields and out-of-range numbers."""
    with pytest.raises(ValidationError):
        NormalizedRestaurant(**bad_kwargs)


def test_recommendation_request_valid_and_normalization() -> None:
    """RecommendationRequest normalizes strings, cuisines, budgets, and optional fields."""
    req = RecommendationRequest(
        location=" Bangalore ",
        budget=" Medium ",
        cuisine="Italian, italian, Chinese ",
        min_rating=4.0,
        additional_preferences="family-friendly,\nquick service",
        top_n=5,
    )
    assert req.location == "Bangalore"
    assert req.budget == BudgetTier.MEDIUM
    assert req.cuisine == ["Italian", "Chinese"]
    assert req.min_rating == 4.0
    assert req.additional_preferences == "family-friendly, quick service"
    assert req.top_n == 5

    minimal = RecommendationRequest(location="Delhi", cuisine="", additional_preferences="   ")
    assert minimal.budget is None
    assert minimal.cuisine == []
    assert minimal.min_rating is None
    assert minimal.additional_preferences is None
    assert minimal.top_n == 5


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"location": "   "},
        {"location": "Delhi", "budget": "cheap"},
        {"location": "Delhi", "budget": ""},
        {"location": "Delhi", "min_rating": -0.5},
        {"location": "Delhi", "min_rating": 5.1},
        {"location": "Delhi", "min_rating": math.inf},
        {"location": "Delhi", "min_rating": True},
        {"location": "Delhi", "top_n": 0},
        {"location": "Delhi", "top_n": -3},
        {"location": "Delhi", "top_n": 26},
        {"location": "Delhi", "top_n": True},
        {"location": "Delhi", "top_n": 2.5},
        {"location": "Delhi", "additional_preferences": "x" * 501},
    ],
)
def test_recommendation_request_rejects_invalid_inputs(bad_kwargs: dict) -> None:
    """RecommendationRequest rejects out-of-bounds ratings, invalid budgets, and bad top_n."""
    with pytest.raises(ValidationError):
        RecommendationRequest(**bad_kwargs)


def test_recommendation_response_valid_and_malformed() -> None:
    """RecommendationResponse validates complete outputs and rejects bad rank/items."""
    item = RecommendationItem(
        rank=1,
        restaurant_id="rest_00518",
        name="Example Bistro",
        cuisines=["Italian", "Pizza"],
        rating=4.5,
        estimated_cost=1000,
        explanation="Strong 4.5 rating with authentic Italian options.",
    )
    resp = RecommendationResponse(
        summary="Top Italian-friendly spots in Bangalore.",
        relaxed_filters=[],
        recommendations=[item],
    )
    assert resp.recommendations[0].rank == 1
    assert resp.fallback_used is False
    assert resp.suggested_locations == []

    with pytest.raises(ValidationError):
        RecommendationItem(
            rank=0,
            restaurant_id="rest_00518",
            name="Example Bistro",
            explanation="Invalid rank 0",
        )

    with pytest.raises(ValidationError):
        RecommendationItem(
            rank=1,
            restaurant_id="rest_00518",
            name="Example Bistro",
            explanation="   ",
        )
