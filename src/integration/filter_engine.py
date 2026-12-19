"""Deterministic candidate filtering, progressive relaxation, and pre-ranking."""

from __future__ import annotations

import difflib
import math
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from src.config import CANDIDATE_POOL_SIZE
from src.domain.models import BudgetTier, NormalizedRestaurant, RecommendationRequest

_ADJACENT_BUDGETS: dict[BudgetTier, set[BudgetTier]] = {
    BudgetTier.LOW: {BudgetTier.LOW, BudgetTier.MEDIUM},
    BudgetTier.MEDIUM: {BudgetTier.LOW, BudgetTier.MEDIUM, BudgetTier.HIGH},
    BudgetTier.HIGH: {BudgetTier.HIGH, BudgetTier.MEDIUM},
}
_RATING_RELAXATION_STEP = 0.3


class FilterResult(BaseModel):
    """Output of the candidate filter engine passed to prompt construction."""

    candidates: list[NormalizedRestaurant] = Field(default_factory=list)
    relaxed_filters: list[str] = Field(default_factory=list)
    location_matched: bool = True
    suggested_locations: list[str] = Field(default_factory=list)
    strict_match_count: int = 0


def _to_str_list(value: Any) -> list[str]:
    """Convert Parquet/DataFrame list-like values cleanly into list[str]."""
    if value is None:
        return []
    if isinstance(value, float) and math.isnan(value):
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(item) for item in list(value) if str(item).strip()]


def _to_optional_float(value: Any) -> float | None:
    """Convert DataFrame numeric value to float or None if NaN/missing."""
    if value is None:
        return None
    fval = float(value)
    return None if math.isnan(fval) else fval


def _to_optional_cost(value: Any) -> int | float | None:
    """Convert DataFrame numeric cost value to int/float or None if NaN/missing."""
    if value is None:
        return None
    fval = float(value)
    if math.isnan(fval) or fval <= 0:
        return None
    return int(round(fval)) if fval.is_integer() else fval


class RestaurantFilterEngine:
    """In-memory deterministic filter and pre-ranker over normalized restaurants."""

    def __init__(self, records: Sequence[NormalizedRestaurant]) -> None:
        self._records: list[NormalizedRestaurant] = list(records)
        self._cities: list[str] = sorted({r.city for r in self._records})
        self._locations: list[str] = sorted({r.location for r in self._records})
        self._cuisines: list[str] = sorted(
            {c for r in self._records for c in r.cuisines}
        )
        loc_counts = Counter(r.location for r in self._records)
        self._top_locations: list[str] = [loc for loc, _ in loc_counts.most_common(10)]

    @classmethod
    def from_parquet(cls, path: Path) -> RestaurantFilterEngine:
        """Load normalized restaurant records from a processed Parquet file."""
        if not path.exists():
            raise FileNotFoundError(
                f"Processed restaurant store not found at '{path}'. "
                "Run Phase 1 ingestion (python -m src.ingestion.preprocessor) first."
            )
        df = pd.read_parquet(path)
        records = [
            NormalizedRestaurant(
                restaurant_id=str(row["restaurant_id"]),
                name=str(row["name"]),
                location=str(row["location"]),
                city=str(row["city"]),
                cuisines=_to_str_list(row.get("cuisines")),
                estimated_cost=_to_optional_cost(row.get("estimated_cost")),
                budget_tier=(
                    BudgetTier(str(row["budget_tier"]))
                    if row.get("budget_tier")
                    and not (
                        isinstance(row["budget_tier"], float)
                        and math.isnan(row["budget_tier"])
                    )
                    else None
                ),
                rating=_to_optional_float(row.get("rating")),
                highlights=_to_str_list(row.get("highlights")),
            )
            for row in df.to_dict(orient="records")
        ]
        return cls(records)

    def available_cities(self) -> list[str]:
        """Return sorted unique cities in the store."""
        return list(self._cities)

    def restaurant_count(self) -> int:
        """Return the number of loaded restaurant records."""
        return len(self._records)

    def available_locations(self) -> list[str]:
        """Return sorted unique localities in the store."""
        return list(self._locations)

    def available_cuisines(self) -> list[str]:
        """Return sorted unique cuisine tags in the store."""
        return list(self._cuisines)

    def suggest_locations(self, query: str, limit: int = 5) -> list[str]:
        """Suggest valid locations/cities when a requested location has zero matches."""
        all_places = list(dict.fromkeys(self._cities + self._locations))
        if not all_places:
            return []

        q_lower = query.strip().casefold()
        if q_lower:
            partial = [p for p in all_places if q_lower in p.casefold()]
            if partial:
                return partial[:limit]

            close = difflib.get_close_matches(
                query.strip(), all_places, n=limit, cutoff=0.45
            )
            if close:
                return close[:limit]

        return self._top_locations[:limit] or all_places[:limit]

    @staticmethod
    def _matches_location(rec: NormalizedRestaurant, loc_key: str) -> bool:
        """Check whether record matches city, exact locality, or locality substring."""
        rec_loc = rec.location.casefold()
        rec_city = rec.city.casefold()
        return loc_key == rec_loc or loc_key == rec_city or loc_key in rec_loc

    @staticmethod
    def _cuisine_match_count(
        rec: NormalizedRestaurant, requested_cuisines: set[str]
    ) -> int:
        """Count how many requested cuisines (case-folded) the restaurant serves."""
        if not requested_cuisines:
            return 0
        rec_cuisines = {c.casefold() for c in rec.cuisines}
        return len(rec_cuisines & requested_cuisines)

    @staticmethod
    def _apply_filters(
        pool: Sequence[NormalizedRestaurant],
        *,
        allowed_budgets: set[BudgetTier] | None,
        requested_cuisines: set[str],
        min_rating: float | None,
    ) -> list[NormalizedRestaurant]:
        """Filter a location-scoped pool by budget, cuisine intersection, and rating."""
        matched: list[NormalizedRestaurant] = []
        for rec in pool:
            if allowed_budgets is not None and rec.budget_tier not in allowed_budgets:
                continue
            if requested_cuisines and not (
                {c.casefold() for c in rec.cuisines} & requested_cuisines
            ):
                continue
            if min_rating is not None and min_rating > 0.0:
                if rec.rating is None or rec.rating < min_rating:
                    continue
            matched.append(rec)
        return matched

    def _rank_candidates(
        self,
        candidates: Sequence[NormalizedRestaurant],
        strict_ids: set[str],
        requested_cuisines: set[str],
        top_k: int,
    ) -> list[NormalizedRestaurant]:
        """Deterministically pre-rank candidates and cap to top-K."""
        def _sort_key(rec: NormalizedRestaurant) -> tuple[int, int, int, float, int, str]:
            return (
                -(1 if rec.restaurant_id in strict_ids else 0),
                -self._cuisine_match_count(rec, requested_cuisines),
                -(1 if rec.rating is not None else 0),
                -(rec.rating if rec.rating is not None else 0.0),
                -(1 if rec.highlights else 0),
                rec.restaurant_id,
            )

        return sorted(candidates, key=_sort_key)[:top_k]

    def filter_candidates(
        self,
        request: RecommendationRequest,
        candidate_pool_size: int = CANDIDATE_POOL_SIZE,
    ) -> FilterResult:
        """Filter, progressively relax if sparse, pre-rank, and cap to top-K."""
        top_k = max(candidate_pool_size, request.top_n)
        loc_key = request.location.strip().casefold()
        location_pool = [
            rec for rec in self._records if self._matches_location(rec, loc_key)
        ]

        if not location_pool:
            return FilterResult(
                candidates=[],
                relaxed_filters=[],
                location_matched=False,
                suggested_locations=self.suggest_locations(request.location),
                strict_match_count=0,
            )

        requested_cuisines = {c.casefold() for c in request.cuisine}
        allowed_budgets: set[BudgetTier] | None = (
            {request.budget} if request.budget is not None else None
        )
        current_min_rating = request.min_rating

        strict_matches = self._apply_filters(
            location_pool,
            allowed_budgets=allowed_budgets,
            requested_cuisines=requested_cuisines,
            min_rating=current_min_rating,
        )
        strict_ids = {r.restaurant_id for r in strict_matches}
        current_matches = strict_matches
        relaxed_filters: list[str] = []

        # Step 1: Relax budget_tier to adjacent tier(s)
        if len(current_matches) < request.top_n and request.budget is not None:
            allowed_budgets = _ADJACENT_BUDGETS[request.budget]
            expanded = self._apply_filters(
                location_pool,
                allowed_budgets=allowed_budgets,
                requested_cuisines=requested_cuisines,
                min_rating=current_min_rating,
            )
            if len(expanded) > len(current_matches):
                current_matches = expanded
                relaxed_filters.append("budget")

        # Step 2: Slightly relax min_rating (-0.3, clamped at 0.0)
        if (
            len(current_matches) < request.top_n
            and current_min_rating is not None
            and current_min_rating > 0.0
        ):
            current_min_rating = max(
                0.0, round(current_min_rating - _RATING_RELAXATION_STEP, 2)
            )
            expanded = self._apply_filters(
                location_pool,
                allowed_budgets=allowed_budgets,
                requested_cuisines=requested_cuisines,
                min_rating=current_min_rating,
            )
            if len(expanded) > len(current_matches):
                current_matches = expanded
                relaxed_filters.append("min_rating")

        # Step 3a: Broaden location from sub-area to parent city
        active_pool = location_pool
        if len(current_matches) < request.top_n:
            parent_cities = {r.city.casefold() for r in location_pool}
            city_pool = [
                r for r in self._records if r.city.casefold() in parent_cities
            ]
            if len(city_pool) > len(location_pool):
                expanded = self._apply_filters(
                    city_pool,
                    allowed_budgets=allowed_budgets,
                    requested_cuisines=requested_cuisines,
                    min_rating=current_min_rating,
                )
                if len(expanded) > len(current_matches):
                    active_pool = city_pool
                    current_matches = expanded
                    relaxed_filters.append("location")

        # Step 3b: Broaden cuisine constraint if still sparse
        if len(current_matches) < request.top_n and requested_cuisines:
            expanded = self._apply_filters(
                active_pool,
                allowed_budgets=allowed_budgets,
                requested_cuisines=set(),
                min_rating=current_min_rating,
            )
            if len(expanded) > len(current_matches):
                current_matches = expanded
                relaxed_filters.append("cuisine")

        ranked = self._rank_candidates(
            current_matches,
            strict_ids=strict_ids,
            requested_cuisines=requested_cuisines,
            top_k=top_k,
        )
        return FilterResult(
            candidates=ranked,
            relaxed_filters=relaxed_filters,
            location_matched=True,
            suggested_locations=[],
            strict_match_count=len(strict_matches),
        )
