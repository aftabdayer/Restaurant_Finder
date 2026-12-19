"""Unit tests for Phase 1 data ingestion and preprocessing."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.config import BudgetThresholds
from src.domain.models import BudgetTier
from src.ingestion.loader import profile_raw_dataset
from src.ingestion.preprocessor import (
    compute_restaurant_id,
    parse_cost,
    parse_cuisines,
    parse_rating,
    preprocess_dataframe,
    save_processed_restaurants,
)


@pytest.mark.parametrize(
    ("raw_rating", "expected"),
    [
        ("4.2/5", 4.2),
        ("3.8 /5", 3.8),
        ("4.5 / 5", 4.5),
        ("4", 4.0),
        (4.1, 4.1),
        ("NEW", None),
        ("new", None),
        ("-", None),
        ("", None),
        (None, None),
        (float("nan"), None),
        ("5.5/5", None),
        ("-1.0/5", None),
    ],
)
def test_parse_rating_handles_dirty_and_valid_values(
    raw_rating: object, expected: float | None
) -> None:
    """Dirty markers map to None while valid numeric/fraction ratings parse cleanly."""
    assert parse_rating(raw_rating) == expected


@pytest.mark.parametrize(
    ("raw_cost", "expected"),
    [
        ("1,200", 1200),
        ("₹1,200", 1200),
        ("Rs. 500", 500),
        ("800", 800),
        (450, 450),
        ("0", None),
        ("-250", None),
        ("", None),
        (None, None),
        (float("nan"), None),
    ],
)
def test_parse_cost_handles_formatted_and_invalid_values(
    raw_cost: object, expected: int | None
) -> None:
    """Currency symbols and commas are stripped; non-positive/missing costs return None."""
    assert parse_cost(raw_cost) == expected


def test_parse_cuisines_splits_trims_and_deduplicates() -> None:
    """Multi-cuisine strings are normalized into unique ordered tags."""
    assert parse_cuisines("North Indian,Chinese, north indian ,  Mughlai") == [
        "North Indian",
        "Chinese",
        "Mughlai",
    ]
    assert parse_cuisines(None) == []
    assert parse_cuisines("   ") == []


def test_profile_raw_dataset_validates_required_columns() -> None:
    """Schema profiler raises ValueError if required raw columns are missing."""
    bad_df = pd.DataFrame([{"name": "Jalsa", "location": "Banashankari"}])
    with pytest.raises(ValueError, match="missing required columns"):
        profile_raw_dataset(bad_df)


def test_preprocess_dataframe_cleans_drops_and_deduplicates(tmp_path: Path) -> None:
    """Preprocessing drops missing names, computes tiers/IDs, and deduplicates."""
    raw_df = pd.DataFrame(
        [
            {
                "name": "  Jalsa ",
                "address": "942, Banashankari, Bangalore",
                "location": "Banashankari",
                "listed_in(city)": "Banashankari",
                "listed_in(type)": "Buffet",
                "rest_type": "Casual Dining",
                "online_order": "Yes",
                "book_table": "Yes",
                "dish_liked": "Pasta, Biryani",
                "cuisines": "North Indian, Mughlai",
                "approx_cost(for two people)": "1,200",
                "rate": "4.1/5",
            },
            {
                # Duplicate listing with higher rating and an extra cuisine
                "name": "Jalsa",
                "address": "942, Banashankari, Bangalore",
                "location": "Banashankari",
                "listed_in(city)": "Banashankari",
                "listed_in(type)": "Dine-out",
                "rest_type": "Casual Dining",
                "online_order": "Yes",
                "book_table": "No",
                "dish_liked": "",
                "cuisines": "North Indian, Chinese",
                "approx_cost(for two people)": "1,200",
                "rate": "4.3/5",
            },
            {
                # Missing name -> must be dropped
                "name": "   ",
                "address": "Koramangala, Bangalore",
                "location": "Koramangala",
                "listed_in(city)": "Koramangala",
                "listed_in(type)": "Delivery",
                "rest_type": "Quick Bites",
                "online_order": "No",
                "book_table": "No",
                "dish_liked": "",
                "cuisines": "Fast Food",
                "approx_cost(for two people)": "300",
                "rate": "NEW",
            },
            {
                # Missing location -> falls back to listed_in(city); unrated "NEW"
                "name": "Truffles",
                "address": "Koramangala, Bangalore",
                "location": None,
                "listed_in(city)": "Koramangala",
                "listed_in(type)": "Cafes",
                "rest_type": "Cafe",
                "online_order": "Yes",
                "book_table": "No",
                "dish_liked": "Burgers",
                "cuisines": "American, Burger",
                "approx_cost(for two people)": "₹450",
                "rate": "NEW",
            },
        ]
    )

    thresholds = BudgetThresholds(low_max=500, medium_max=1200)
    records, summary = preprocess_dataframe(raw_df, budget_thresholds=thresholds)

    assert summary.raw_rows == 4
    assert summary.dropped_missing_identity == 1
    assert summary.pre_dedup_rows == 3
    assert summary.final_rows == 2

    by_id = {r.restaurant_id: r for r in records}
    jalsa_id = compute_restaurant_id("Jalsa", "Banashankari")
    truffles_id = compute_restaurant_id("Truffles", "Koramangala")

    assert jalsa_id in by_id
    assert truffles_id in by_id

    jalsa = by_id[jalsa_id]
    assert jalsa.city == "Bangalore"
    assert jalsa.rating == 4.3
    assert jalsa.estimated_cost == 1200
    assert jalsa.budget_tier == BudgetTier.MEDIUM
    assert jalsa.cuisines == ["North Indian", "Chinese", "Mughlai"]
    assert "Table Booking" in jalsa.highlights
    assert "Dine-out" in jalsa.highlights
    assert "Buffet" in jalsa.highlights

    truffles = by_id[truffles_id]
    assert truffles.rating is None
    assert truffles.budget_tier == BudgetTier.LOW

    out_file = save_processed_restaurants(records, tmp_path / "restaurants.parquet")
    assert out_file.exists()
    loaded = pd.read_parquet(out_file)
    assert len(loaded) == 2
