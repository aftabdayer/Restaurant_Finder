"""Contract and validation tests for Phase 4 FastAPI service layer."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.service import RecommendationService, create_app
from src.config import Settings
from src.domain.models import BudgetTier, NormalizedRestaurant
from src.engine.llm_client import LLMClientError, RawLLMResponse
from src.integration.filter_engine import RestaurantFilterEngine
from src.integration.prompt_builder import PromptPayload


class _MockLLM:
    def generate_recommendations(self, prompt: PromptPayload) -> RawLLMResponse:
        return RawLLMResponse(
            raw_text=json.dumps(
                {
                    "summary": "Top Italian spots in Bangalore.",
                    "recommendations": [
                        {
                            "rank": 1,
                            "restaurant_id": "rest_001",
                            "explanation": "Rated 4.5 with casual dining.",
                        }
                    ],
                }
            ),
            provider="groq",
            model="llama-3.3-70b-versatile",
            prompt_tokens=100,
            completion_tokens=40,
            total_tokens=140,
        )


class _FailingLLM:
    def generate_recommendations(self, prompt: PromptPayload) -> RawLLMResponse:
        raise LLMClientError("request failed with key sk-secret-do-not-log")


def _make_test_client(with_data: bool = True) -> TestClient:
    settings = Settings(
        llm_provider="groq",
        llm_model="llama-3.3-70b-versatile",
        llm_api_key="sk-secret-do-not-log",
    )
    records = (
        [
            NormalizedRestaurant(
                restaurant_id="rest_001",
                name="Bistro One",
                location="Koramangala",
                city="Bangalore",
                cuisines=["Italian", "Pizza"],
                estimated_cost=900,
                budget_tier=BudgetTier.MEDIUM,
                rating=4.5,
                highlights=["Casual Dining"],
            )
        ]
        if with_data
        else []
    )
    filter_engine = RestaurantFilterEngine(records) if with_data else None
    svc = RecommendationService(
        settings=settings,
        filter_engine=filter_engine,
        llm_client=_MockLLM(),
    )
    return TestClient(create_app(service=svc))


def test_health_and_filters_endpoints() -> None:
    """Health and filters endpoints return dataset readiness and metadata."""
    client = _make_test_client(with_data=True)
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json()["status"] == "ok"
    assert health_res.json()["restaurant_count"] == 1
    assert "sk-secret-do-not-log" not in health_res.text

    filters_res = client.get("/filters")
    assert filters_res.status_code == 200
    assert filters_res.json()["cities"] == ["Bangalore"]
    assert filters_res.json()["locations"] == ["Koramangala"]
    assert filters_res.json()["cuisines"] == ["Italian", "Pizza"]


def test_missing_processed_store_returns_service_unavailable(
    tmp_path: Path,
) -> None:
    """Service starts without a store and reports unavailable endpoints clearly."""
    settings = Settings(
        processed_data_path=tmp_path / "missing.parquet",
        llm_api_key="sk-secret-do-not-log",
    )
    service = RecommendationService(settings=settings, llm_client=_MockLLM())
    client = TestClient(create_app(service=service))

    health = client.get("/health")
    assert health.status_code == 503
    assert health.json()["detail"]["dataset_loaded"] is False

    filters = client.get("/filters")
    assert filters.status_code == 503
    assert "missing.parquet" in filters.json()["detail"]

    recommendations = client.post(
        "/recommendations",
        json={"location": "Bangalore"},
    )
    assert recommendations.status_code == 503


def test_recommendations_valid_empty_location_and_validation_errors(
    caplog: object,
) -> None:
    """API returns valid responses, empty-location suggestions, 422s, and safe logs."""
    client = _make_test_client(with_data=True)

    with caplog.at_level(logging.INFO, logger="zomato_recommender.api"):  # type: ignore[attr-defined]
        ok_res = client.post(
            "/recommendations",
            json={
                "location": "Bangalore",
                "budget": "medium",
                "cuisine": ["Italian"],
                "min_rating": 4.0,
                "top_n": 1,
            },
        )
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["recommendations"][0]["restaurant_id"] == "rest_001"
    assert "sk-secret-do-not-log" not in caplog.text  # type: ignore[attr-defined]
    assert "candidate_pool_count" in caplog.text  # type: ignore[attr-defined]
    metrics = json.loads(caplog.records[-1].message)  # type: ignore[attr-defined]
    assert metrics["candidate_pool_count"] == 1
    assert metrics["final_recommendation_count"] == 1
    assert metrics["prompt_tokens"] == 100
    assert metrics["completion_tokens"] == 40
    assert metrics["total_tokens"] == 140
    assert metrics["fallback_activated"] is False
    assert metrics["latency_ms"] >= 0
    assert metrics["location_matched"] is True

    with caplog.at_level(logging.INFO, logger="zomato_recommender.api"):  # type: ignore[attr-defined]
        zero_res = client.post(
            "/recommendations",
            json={"location": "Atlantis", "top_n": 3},
        )
    assert zero_res.status_code == 200
    assert zero_res.json()["recommendations"] == []
    assert len(zero_res.json()["suggested_locations"]) > 0
    zero_metrics = json.loads(caplog.records[-1].message)  # type: ignore[attr-defined]
    assert zero_metrics["location_matched"] is False
    assert zero_metrics["candidate_pool_count"] == 0
    assert zero_metrics["fallback_activated"] is False

    bad_rating = client.post(
        "/recommendations",
        json={"location": "Bangalore", "min_rating": 6.0},
    )
    assert bad_rating.status_code == 422

    bad_budget = client.post(
        "/recommendations",
        json={"location": "Bangalore", "budget": "ultra_cheap"},
    )
    assert bad_budget.status_code == 422


def test_fallback_logging_does_not_expose_provider_error(caplog: object) -> None:
    """Provider error text containing a credential-like value is not logged."""
    settings = Settings(
        llm_provider="groq",
        llm_model="test-model",
        llm_api_key="sk-secret-do-not-log",
    )
    records = [
        NormalizedRestaurant(
            restaurant_id="rest_001",
            name="Bistro One",
            location="Koramangala",
            city="Bangalore",
            cuisines=["Italian"],
            estimated_cost=900,
            budget_tier=BudgetTier.MEDIUM,
            rating=4.5,
        )
    ]
    service = RecommendationService(
        settings=settings,
        filter_engine=RestaurantFilterEngine(records),
        llm_client=_FailingLLM(),  # type: ignore[arg-type]
    )
    client = TestClient(create_app(service=service))

    with caplog.at_level(logging.INFO):  # type: ignore[attr-defined]
        response = client.post(
            "/recommendations",
            json={"location": "Bangalore", "budget": "medium", "top_n": 1},
        )

    assert response.status_code == 200
    assert response.json()["fallback_used"] is True
    assert "sk-secret-do-not-log" not in caplog.text  # type: ignore[attr-defined]


def test_cors_allows_configured_frontend_origin_and_rejects_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only configured frontend origins receive CORS permission."""
    monkeypatch.setenv("CORS_ORIGINS", "https://restaurant.example")
    client = TestClient(create_app(service=RecommendationService()))

    allowed = client.options(
        "/recommendations",
        headers={
            "Origin": "https://restaurant.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://restaurant.example"
    assert "POST" in allowed.headers["access-control-allow-methods"]

    disallowed = client.get(
        "/health",
        headers={"Origin": "https://untrusted.example"},
    )
    assert "access-control-allow-origin" not in disallowed.headers


@pytest.mark.parametrize(
    "origin",
    ["*", "https://restaurant.example/path", "ftp://restaurant.example"],
)
def test_cors_rejects_wildcards_and_non_origin_urls(origin: str) -> None:
    """CORS configuration must be an explicit HTTP(S) origin, not a URL/pattern."""
    with pytest.raises(ValueError, match="explicit HTTP\\(S\\) origins"):
        create_app(cors_origins=[origin])
