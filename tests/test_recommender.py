"""Contract and integration tests for Phase 3 LLM engine and guardrails."""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock

import groq
import pytest

from src.config import Settings
from src.domain.models import BudgetTier, NormalizedRestaurant, RecommendationRequest
from src.engine.llm_client import LLMClientError, ProviderLLMClient, RawLLMResponse
from src.engine.recommender import RecommendationEngine
from src.integration.filter_engine import RestaurantFilterEngine
from src.integration.prompt_builder import PromptPayload


def _sample_engine(llm_client: object) -> RecommendationEngine:
    records = [
        NormalizedRestaurant(
            restaurant_id="rest_001",
            name="Bistro One",
            location="Koramangala",
            city="Bangalore",
            cuisines=["Italian", "Pizza"],
            estimated_cost=900,
            budget_tier=BudgetTier.MEDIUM,
            rating=4.5,
            highlights=["Casual Dining", "Table Booking"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_002",
            name="Pasta Corner",
            location="Koramangala",
            city="Bangalore",
            cuisines=["Italian"],
            estimated_cost=800,
            budget_tier=BudgetTier.MEDIUM,
            rating=4.2,
            highlights=["Quick Bites"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_003",
            name="Trattoria Bella",
            location="Indiranagar",
            city="Bangalore",
            cuisines=["Italian", "Continental"],
            estimated_cost=1100,
            budget_tier=BudgetTier.MEDIUM,
            rating=4.6,
            highlights=["Family Friendly"],
        ),
    ]
    filter_engine = RestaurantFilterEngine(records)
    return RecommendationEngine(filter_engine=filter_engine, llm_client=llm_client)  # type: ignore[arg-type]


class _StubLLMClient:
    def __init__(self, raw_text: str | Exception) -> None:
        self._raw_text = raw_text
        self.calls = 0

    def generate_recommendations(self, prompt: PromptPayload) -> RawLLMResponse:
        self.calls += 1
        if isinstance(self._raw_text, Exception):
            raise self._raw_text
        return RawLLMResponse(
            raw_text=self._raw_text,
            provider="mock",
            model="mock-model",
            prompt_tokens=120,
            completion_tokens=60,
            total_tokens=180,
        )


def test_recommender_valid_ranked_output_and_authoritative_hydration() -> None:
    """Valid LLM JSON is parsed and hydrated strictly from local candidate records."""
    llm_json = json.dumps(
        {
            "summary": "Great Italian picks in Bangalore.",
            "recommendations": [
                {
                    "rank": 1,
                    "restaurant_id": "rest_003",
                    "explanation": "Top-rated family-friendly Italian spot.",
                },
                {
                    "rank": 2,
                    "restaurant_id": "rest_001",
                    "explanation": "Strong 4.5 rating with table booking.",
                },
            ],
        }
    )
    client = _StubLLMClient(llm_json)
    engine = _sample_engine(client)
    req = RecommendationRequest(
        location="Bangalore",
        budget="medium",
        cuisine=["Italian"],
        top_n=2,
    )

    resp, metrics = engine.recommend_with_metrics(req)
    assert client.calls == 1
    assert resp.fallback_used is False
    assert resp.summary == "Great Italian picks in Bangalore."
    assert [r.restaurant_id for r in resp.recommendations] == ["rest_003", "rest_001"]
    assert resp.recommendations[0].name == "Trattoria Bella"
    assert resp.recommendations[0].estimated_cost == 1100
    assert resp.recommendations[0].rating == 4.6
    assert metrics.total_tokens == 180
    assert metrics.fallback_activated is False


def test_recommender_strips_markdown_fences_and_rejects_hallucinated_ids() -> None:
    """Markdown-fenced JSON is recovered; unknown/duplicate IDs are dropped and backfilled."""
    fenced = """```json
    {
      "summary": "Curated list.",
      "recommendations": [
        {"rank": 1, "restaurant_id": "rest_FAKE_999", "explanation": "Hallucinated"},
        {"rank": 2, "restaurant_id": "rest_002", "explanation": "Quick Italian bites."},
        {"rank": 3, "restaurant_id": "rest_002", "explanation": "Duplicate should be dropped."}
      ]
    }
    ```"""
    engine = _sample_engine(_StubLLMClient(fenced))
    req = RecommendationRequest(location="Bangalore", budget="medium", top_n=2)

    resp = engine.recommend(req)
    assert resp.fallback_used is False
    assert len(resp.recommendations) == 2
    assert resp.recommendations[0].restaurant_id == "rest_002"
    assert resp.recommendations[0].rank == 1
    # Second slot backfilled deterministically from pre-ranked candidates
    assert resp.recommendations[1].restaurant_id == "rest_003"
    assert resp.recommendations[1].rank == 2


def test_recommender_malformed_json_and_all_hallucinated_trigger_fallback() -> None:
    """Malformed JSON or 100% ungrounded IDs fall back deterministically."""
    req = RecommendationRequest(location="Bangalore", budget="medium", top_n=2)

    malformed_engine = _sample_engine(_StubLLMClient("{not valid json"))
    resp_malformed, metrics_malformed = malformed_engine.recommend_with_metrics(req)
    assert resp_malformed.fallback_used is True
    assert metrics_malformed.fallback_activated is True
    assert len(resp_malformed.recommendations) == 2
    assert [r.restaurant_id for r in resp_malformed.recommendations] == [
        "rest_003",
        "rest_001",
    ]

    all_fake = json.dumps(
        {
            "summary": "Fake",
            "recommendations": [
                {"rank": 1, "restaurant_id": "rest_nope", "explanation": "Unknown"}
            ],
        }
    )
    fake_engine = _sample_engine(_StubLLMClient(all_fake))
    resp_fake = fake_engine.recommend(req)
    assert resp_fake.fallback_used is True
    assert len(resp_fake.recommendations) == 2


def test_recommender_api_timeout_fallback() -> None:
    """LLM client failure triggers deterministic heuristic fallback."""
    engine = _sample_engine(_StubLLMClient(LLMClientError("Request timed out")))
    req = RecommendationRequest(location="Bangalore", budget="medium", top_n=2)

    resp = engine.recommend(req)
    assert resp.fallback_used is True
    assert len(resp.recommendations) == 2
    assert resp.recommendations[0].restaurant_id == "rest_003"


def test_recommender_missing_api_key_uses_deterministic_fallback() -> None:
    """Missing live credentials are normalized and activate safe fallback."""
    client = ProviderLLMClient(settings=Settings(llm_provider="groq"))
    engine = _sample_engine(client)
    req = RecommendationRequest(location="Bangalore", budget="medium", top_n=2)

    resp, metrics = engine.recommend_with_metrics(req)

    assert resp.fallback_used is True
    assert metrics.fallback_activated is True
    assert len(resp.recommendations) == 2
    assert resp.recommendations[0].restaurant_id == "rest_003"


def test_recommender_zero_match_location_skips_llm() -> None:
    """Unknown location returns suggestions without calling the LLM."""
    client = _StubLLMClient("{}")
    engine = _sample_engine(client)
    req = RecommendationRequest(location="Atlantis", top_n=3)

    resp = engine.recommend(req)
    assert client.calls == 0
    assert resp.recommendations == []
    assert len(resp.suggested_locations) > 0


def test_provider_llm_client_retries_transient_errors_with_backoff() -> None:
    """ProviderLLMClient retries transient timeouts with exponential backoff."""
    sleep_calls: list[float] = []
    settings = Settings(llm_provider="groq", llm_model="llama-3.3-70b-versatile", llm_api_key="sk-test")

    mock_groq = MagicMock()
    good_choice = MagicMock()
    good_choice.message.content = '{"summary": "ok", "recommendations": []}'
    good_response = MagicMock(choices=[good_choice], usage=MagicMock(prompt_tokens=10, completion_tokens=5, total_tokens=15))

    mock_groq.chat.completions.create.side_effect = [
        TimeoutError("timed out"),
        RuntimeError("429 rate limit"),
        good_response,
    ]

    client = ProviderLLMClient(
        settings=settings,
        max_retries=2,
        base_backoff_seconds=0.5,
        sleep_fn=sleep_calls.append,
        client_override=mock_groq,
    )
    prompt = PromptPayload(system_prompt="sys", user_prompt="usr", candidate_ids=["rest_001"])
    raw = client.generate_recommendations(prompt)

    assert raw.total_tokens == 15
    assert sleep_calls == [0.5, 1.0]
    assert mock_groq.chat.completions.create.call_count == 3
    call_kwargs = mock_groq.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "llama-3.3-70b-versatile"
    assert call_kwargs["temperature"] == 0.2
    assert call_kwargs["response_format"] == {"type": "json_object"}
    assert call_kwargs["messages"][0]["role"] == "system"
    assert call_kwargs["messages"][1]["role"] == "user"


def test_groq_sdk_retries_are_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """The provider wrapper owns retries instead of nesting Groq SDK retries."""
    mock_client = MagicMock()
    choice = MagicMock()
    choice.message.content = '{"recommendations": []}'
    mock_client.chat.completions.create.return_value = MagicMock(
        choices=[choice],
        usage=MagicMock(prompt_tokens=2, completion_tokens=1, total_tokens=3),
    )
    groq_constructor = MagicMock(return_value=mock_client)
    monkeypatch.setattr(groq, "Groq", groq_constructor)

    client = ProviderLLMClient(
        settings=Settings(
            llm_provider="groq",
            llm_model="test-model",
            llm_api_key="gsk-test",
        ),
        timeout_seconds=7.0,
    )
    client.generate_recommendations(
        PromptPayload(system_prompt="Respond as JSON.", user_prompt="{}", candidate_ids=[])
    )

    groq_constructor.assert_called_once_with(
        api_key="gsk-test",
        timeout=7.0,
        max_retries=0,
    )


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TESTS") != "1",
    reason="Live LLM smoke test disabled unless RUN_LIVE_LLM_TESTS=1",
)
@pytest.mark.skipif(
    not os.getenv("GROQ_API_KEY"),
    reason="Live Groq smoke test requires GROQ_API_KEY",
)
def test_live_llm_smoke() -> None:
    """Optional live Groq smoke test verifying real-model schema adherence."""
    settings = Settings(
        llm_provider="groq",
        llm_model="llama-3.1-8b-instant",
        llm_api_key=os.environ["GROQ_API_KEY"],
    )
    client = ProviderLLMClient(settings=settings)
    engine = _sample_engine(client)
    req = RecommendationRequest(
        location="Bangalore",
        budget="medium",
        cuisine=["Italian"],
        additional_preferences="family-friendly",
        top_n=2,
    )
    resp = engine.recommend(req)
    assert resp.fallback_used is False
    assert 1 <= len(resp.recommendations) <= 2
    assert all(r.restaurant_id in {"rest_001", "rest_002", "rest_003"} for r in resp.recommendations)
