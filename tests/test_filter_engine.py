"""Unit tests for Phase 2 candidate filter engine."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.domain.models import BudgetTier, NormalizedRestaurant, RecommendationRequest
from src.integration.filter_engine import RestaurantFilterEngine


def _sample_restaurants() -> list[NormalizedRestaurant]:
    return [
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
            estimated_cost=400,
            budget_tier=BudgetTier.LOW,
            rating=4.1,
            highlights=["Quick Bites"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_003",
            name="Fusion Hub",
            location="Koramangala",
            city="Bangalore",
            cuisines=["Italian", "Chinese"],
            estimated_cost=1000,
            budget_tier=BudgetTier.MEDIUM,
            rating=4.3,
            highlights=["Casual Dining"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_004",
            name="Luxury Trattoria",
            location="Indiranagar",
            city="Bangalore",
            cuisines=["Italian", "European"],
            estimated_cost=2200,
            budget_tier=BudgetTier.HIGH,
            rating=4.7,
            highlights=["Fine Dining"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_005",
            name="Indira Pasta",
            location="Indiranagar",
            city="Bangalore",
            cuisines=["Italian"],
            estimated_cost=850,
            budget_tier=BudgetTier.MEDIUM,
            rating=3.8,
            highlights=["Casual Dining"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_006",
            name="Dosa Express",
            location="Koramangala",
            city="Bangalore",
            cuisines=["South Indian"],
            estimated_cost=250,
            budget_tier=BudgetTier.LOW,
            rating=4.4,
            highlights=["Quick Bites"],
        ),
        NormalizedRestaurant(
            restaurant_id="rest_007",
            name="New Cafe",
            location="Koramangala",
            city="Bangalore",
            cuisines=["Cafe", "Italian"],
            estimated_cost=450,
            budget_tier=BudgetTier.LOW,
            rating=None,
            highlights=[],
        ),
    ]


def test_lookup_helpers_and_strict_filtering() -> None:
    """Lookup helpers and strict filtering match expected records and order."""
    engine = RestaurantFilterEngine(_sample_restaurants())
    assert engine.available_cities() == ["Bangalore"]
    assert "Koramangala" in engine.available_locations()
    assert "Italian" in engine.available_cuisines()

    req = RecommendationRequest(
        location="bangalore",
        budget="medium",
        cuisine=["italian", "chinese"],
        min_rating=4.0,
        top_n=2,
    )
    res = engine.filter_candidates(req)
    assert res.location_matched is True
    assert res.relaxed_filters == []
    assert res.strict_match_count == 2
    # Fusion Hub matches 2 requested cuisines -> ranked ahead of Bistro One (1 cuisine)
    assert [c.restaurant_id for c in res.candidates] == ["rest_003", "rest_001"]


def test_progressive_relaxation_budget_and_rating_and_location() -> None:
    """Sparse strict matches trigger ordered relaxation with accurate metadata."""
    engine = RestaurantFilterEngine(_sample_restaurants())

    # Low + Italian + >=4.0 in Koramangala has only rest_002 (1 match < top_n=3).
    # Step 1 relaxes budget low -> {low, medium}, adding rest_001 & rest_003 (3 total).
    req_budget = RecommendationRequest(
        location="Koramangala",
        budget="low",
        cuisine=["Italian"],
        min_rating=4.0,
        top_n=3,
    )
    res_budget = engine.filter_candidates(req_budget)
    assert res_budget.relaxed_filters == ["budget"]
    assert len(res_budget.candidates) == 3
    # Strict match rest_002 stays first; high-tier rest_004 is NOT included
    assert res_budget.candidates[0].restaurant_id == "rest_002"
    assert all(c.budget_tier != BudgetTier.HIGH for c in res_budget.candidates)

    # Low + Italian + >=4.0 in Koramangala with top_n=4 triggers budget + min_rating + location
    req_multi = RecommendationRequest(
        location="Koramangala",
        budget="low",
        cuisine=["Italian"],
        min_rating=4.0,
        top_n=4,
    )
    res_multi = engine.filter_candidates(req_multi)
    assert res_multi.relaxed_filters == ["budget", "location"]
    assert any(c.restaurant_id == "rest_005" for c in res_multi.candidates)


def test_rating_relaxation_clamps_at_zero_and_unrated_handling() -> None:
    """Rating relaxation clamps at 0.0 and unrated spots are excluded when min_rating > 0."""
    engine = RestaurantFilterEngine(_sample_restaurants())
    req = RecommendationRequest(
        location="Koramangala",
        budget="low",
        cuisine=["Cafe"],
        min_rating=0.2,
        top_n=2,
    )
    res = engine.filter_candidates(req)
    # 0.2 - 0.3 clamps to 0.0, allowing unrated rest_007 (rating=None) to surface
    assert "min_rating" in res.relaxed_filters
    assert any(c.restaurant_id == "rest_007" for c in res.candidates)


def test_zero_match_location_returns_suggestions() -> None:
    """Unknown location returns empty candidates without cross-city fallback."""
    engine = RestaurantFilterEngine(_sample_restaurants())
    req = RecommendationRequest(location="Atlantis", budget="medium", top_n=5)
    res = engine.filter_candidates(req)

    assert res.location_matched is False
    assert res.candidates == []
    assert res.relaxed_filters == []
    assert len(res.suggested_locations) > 0


def test_top_k_truncation_and_deterministic_tie_breaking() -> None:
    """Output is capped at candidate_pool_size with deterministic tie-breaking."""
    tied_records = [
        NormalizedRestaurant(
            restaurant_id=f"rest_{i:03d}",
            name=f"Spot {i}",
            location="BTM",
            city="Bangalore",
            cuisines=["North Indian"],
            estimated_cost=400,
            budget_tier=BudgetTier.LOW,
            rating=4.2,
            highlights=["Quick Bites"],
        )
        for i in range(10, 0, -1)
    ]
    engine = RestaurantFilterEngine(tied_records)
    req = RecommendationRequest(location="BTM", top_n=3)
    res = engine.filter_candidates(req, candidate_pool_size=5)

    assert len(res.candidates) == 5
    assert [c.restaurant_id for c in res.candidates] == [
        "rest_001",
        "rest_002",
        "rest_003",
        "rest_004",
        "rest_005",
    ]


def test_from_parquet_loads_store_and_errors_when_missing(tmp_path: Path) -> None:
    """from_parquet loads saved Parquet records and raises FileNotFoundError if absent."""
    missing = tmp_path / "missing.parquet"
    with pytest.raises(FileNotFoundError):
        RestaurantFilterEngine.from_parquet(missing)

    parquet_path = tmp_path / "restaurants.parquet"
    pd.DataFrame(
        [
            {
                "restaurant_id": "rest_001",
                "name": "Bistro One",
                "location": "Koramangala",
                "city": "Bangalore",
                "cuisines": ["Italian"],
                "estimated_cost": 900,
                "budget_tier": "medium",
                "rating": 4.5,
                "highlights": ["Casual Dining"],
            }
        ]
    ).to_parquet(parquet_path, index=False)

    engine = RestaurantFilterEngine.from_parquet(parquet_path)
    assert engine.available_locations() == ["Koramangala"]
