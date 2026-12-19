"""Unit tests for Phase 2 structured prompt builder."""

from __future__ import annotations

import json

from src.domain.models import BudgetTier, NormalizedRestaurant, RecommendationRequest
from src.integration.filter_engine import FilterResult
from src.integration.prompt_builder import build_prompt


def _make_candidate(idx: int, highlights: list[str] | None = None) -> NormalizedRestaurant:
    return NormalizedRestaurant(
        restaurant_id=f"rest_{idx:03d}",
        name=f'Cafe "Quote" {idx}',
        location="Indiranagar",
        city="Bangalore",
        cuisines=["Italian", "Cafe"],
        estimated_cost=800,
        budget_tier=BudgetTier.MEDIUM,
        rating=4.3,
        highlights=highlights or ["Casual Dining", "Quick Bites"],
    )


def test_prompt_builder_completeness_and_json_safety() -> None:
    """Prompt contains grounding rules, preferences, relaxation notes, and valid JSON."""
    req = RecommendationRequest(
        location="Bangalore",
        budget="medium",
        cuisine=["Italian"],
        min_rating=4.0,
        additional_preferences='family-friendly, "quick" service',
        top_n=5,
    )
    candidates = [_make_candidate(1), _make_candidate(2)]
    filter_res = FilterResult(
        candidates=candidates,
        relaxed_filters=["budget"],
        location_matched=True,
        strict_match_count=1,
    )

    payload = build_prompt(req, filter_res)

    assert "restaurant_id" in payload.system_prompt
    assert "GROUNDING" in payload.system_prompt
    assert payload.candidate_ids == ["rest_001", "rest_002"]

    _, json_part = payload.user_prompt.split("\n", 1)
    parsed = json.loads(json_part)
    assert parsed["preferences"]["location"] == "Bangalore"
    assert parsed["preferences"]["top_n"] == 2  # clamped to available candidates
    assert parsed["relaxed_filters"] == ["budget"]
    assert len(parsed["candidates"]) == 2
    assert parsed["candidates"][0]["name"] == 'Cafe "Quote" 1'


def test_prompt_builder_bounds_token_footprint_for_25_candidates() -> None:
    """Large highlight lists are truncated so a 25-candidate prompt stays compact."""
    req = RecommendationRequest(location="Bangalore", top_n=5)
    long_highlights = [f"Very long descriptive highlight item number {i} " * 4 for i in range(10)]
    candidates = [_make_candidate(i, highlights=long_highlights) for i in range(25)]
    filter_res = FilterResult(candidates=candidates, relaxed_filters=[])

    payload = build_prompt(req, filter_res, max_highlights=4, max_highlight_chars=120)

    assert len(payload.candidate_ids) == 25
    assert payload.estimated_tokens < 3500
