"""Data cleaning, normalization, deduplication, and persistence pipeline."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from src.config import BUDGET_THRESHOLDS, BudgetThresholds, get_settings
from src.domain.models import BudgetTier, NormalizedRestaurant
from src.ingestion.loader import DatasetProfile, load_raw_dataset, profile_raw_dataset

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")
_RATING_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/\s*5)?\s*$")
_COST_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_NULL_MARKERS = {"", "nan", "none", "null", "na", "n/a", "-", "new"}


class IngestionSummary(BaseModel):
    """Telemetry summary returned by preprocessing and full ingestion runs."""

    raw_rows: int
    dropped_missing_identity: int
    pre_dedup_rows: int
    final_rows: int
    rated_rows: int
    priced_rows: int
    output_path: str
    profile: DatasetProfile | None = None
    budget_distribution: dict[str, int] = Field(default_factory=dict)


def _clean_text(value: Any) -> str:
    """Convert raw value to a collapsed, trimmed string (empty if null/NaN)."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = _WHITESPACE_RE.sub(" ", str(value)).strip()
    if text.casefold() in {"nan", "none", "null"}:
        return ""
    return text


def parse_rating(value: Any) -> float | None:
    """Parse dirty rating values (e.g. '4.2/5', '3.8 /5', 'NEW', '-') to 0.0-5.0."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        fval = float(value)
        if not math.isfinite(fval) or fval < 0.0 or fval > 5.0:
            return None
        return round(fval, 2)

    text = _clean_text(value)
    if text.casefold() in _NULL_MARKERS:
        return None

    match = _RATING_RE.match(text)
    if not match:
        return None
    fval = float(match.group(1))
    if not math.isfinite(fval) or fval < 0.0 or fval > 5.0:
        return None
    return round(fval, 2)


def parse_cost(value: Any) -> int | None:
    """Parse formatted cost strings (e.g. '1,200', '₹800', 'Rs. 500') to positive int."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        fval = float(value)
        if not math.isfinite(fval) or fval <= 0:
            return None
        return int(round(fval))

    text = _clean_text(value)
    if not text or text.casefold() in _NULL_MARKERS:
        return None

    match = _COST_NUMBER_RE.search(text.replace(",", ""))
    if not match:
        return None
    fval = float(match.group(0))
    if not math.isfinite(fval) or fval <= 0:
        return None
    return int(round(fval))


def parse_cuisines(value: Any) -> list[str]:
    """Parse comma-separated cuisine string into deduplicated, trimmed tags."""
    if isinstance(value, (list, tuple)):
        raw_parts = [str(item) for item in value]
    else:
        text = _clean_text(value)
        if not text:
            return []
        raw_parts = text.split(",")

    seen: set[str] = set()
    tags: list[str] = []
    for part in raw_parts:
        tag = _WHITESPACE_RE.sub(" ", part).strip()
        if not tag or tag.casefold() in {"nan", "none", "null"}:
            continue
        key = tag.casefold()
        if key not in seen:
            seen.add(key)
            tags.append(tag)
    return tags


def extract_city(address: Any, listed_city: Any) -> str:
    """Extract canonical city name from address or fallback to listed_in(city)."""
    addr_text = _clean_text(address)
    if "bangalore" in addr_text.casefold() or "bengaluru" in addr_text.casefold():
        return "Bangalore"
    city_text = _clean_text(listed_city)
    if city_text:
        return city_text
    return "Unknown"


def build_highlights(row: Mapping[str, Any]) -> list[str]:
    """Extract concise qualitative attributes for downstream LLM reasoning."""
    candidates: list[str] = []

    for col in ("rest_type", "listed_in(type)"):
        raw = _clean_text(row.get(col))
        if raw:
            for part in raw.split(","):
                tag = part.strip()
                if tag:
                    candidates.append(tag)

    if _clean_text(row.get("online_order")).casefold() == "yes":
        candidates.append("Online Ordering")
    if _clean_text(row.get("book_table")).casefold() == "yes":
        candidates.append("Table Booking")

    dishes_raw = _clean_text(row.get("dish_liked"))
    if dishes_raw:
        dishes = [d.strip() for d in dishes_raw.split(",") if d.strip()][:5]
        if dishes:
            candidates.append(f"Popular dishes: {', '.join(dishes)}")

    seen: set[str] = set()
    highlights: list[str] = []
    for item in candidates:
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            highlights.append(item)
    return highlights


def compute_restaurant_id(name: str, location: str) -> str:
    """Generate a deterministic ID from normalized (name, location)."""
    key = f"{name.casefold().strip()}||{location.casefold().strip()}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return f"rest_{digest}"


def _merge_unique_tags(existing: list[str], incoming: list[str]) -> list[str]:
    """Merge two tag lists while preserving order and case-insensitive uniqueness."""
    seen = {item.casefold() for item in existing}
    merged = list(existing)
    for item in incoming:
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            merged.append(item)
    return merged


def deduplicate_restaurants(
    records: list[NormalizedRestaurant],
) -> list[NormalizedRestaurant]:
    """Deduplicate records sharing normalized (name, location) deterministically."""
    by_key: dict[tuple[str, str], NormalizedRestaurant] = {}

    for rec in records:
        key = (rec.name.casefold(), rec.location.casefold())
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = rec
            continue

        existing_score = (
            existing.rating if existing.rating is not None else -1.0,
            1 if existing.estimated_cost is not None else 0,
        )
        incoming_score = (
            rec.rating if rec.rating is not None else -1.0,
            1 if rec.estimated_cost is not None else 0,
        )
        primary, secondary = (
            (rec, existing) if incoming_score > existing_score else (existing, rec)
        )

        merged_cuisines = _merge_unique_tags(primary.cuisines, secondary.cuisines)
        merged_highlights = _merge_unique_tags(primary.highlights, secondary.highlights)

        by_key[key] = primary.model_copy(
            update={
                "cuisines": merged_cuisines,
                "highlights": merged_highlights,
                "estimated_cost": primary.estimated_cost or secondary.estimated_cost,
                "budget_tier": primary.budget_tier or secondary.budget_tier,
                "rating": primary.rating if primary.rating is not None else secondary.rating,
            }
        )

    return sorted(by_key.values(), key=lambda r: r.restaurant_id)


def preprocess_dataframe(
    df: pd.DataFrame,
    budget_thresholds: BudgetThresholds | None = None,
) -> tuple[list[NormalizedRestaurant], IngestionSummary]:
    """Clean, normalize, bucket, and deduplicate a raw restaurant DataFrame."""
    thresholds = budget_thresholds or BUDGET_THRESHOLDS
    records: list[NormalizedRestaurant] = []
    dropped_missing_identity = 0

    for row in df.to_dict(orient="records"):
        name = _clean_text(row.get("name"))
        location = _clean_text(row.get("location")) or _clean_text(
            row.get("listed_in(city)")
        )
        if not name or not location:
            dropped_missing_identity += 1
            continue

        city = extract_city(row.get("address"), row.get("listed_in(city)"))
        cuisines = parse_cuisines(row.get("cuisines"))
        estimated_cost = parse_cost(row.get("approx_cost(for two people)"))
        tier_str = thresholds.classify(estimated_cost)
        budget_tier = BudgetTier(tier_str) if tier_str is not None else None
        rating = parse_rating(row.get("rate"))
        highlights = build_highlights(row)
        restaurant_id = compute_restaurant_id(name, location)

        records.append(
            NormalizedRestaurant(
                restaurant_id=restaurant_id,
                name=name,
                location=location,
                city=city,
                cuisines=cuisines,
                estimated_cost=estimated_cost,
                budget_tier=budget_tier,
                rating=rating,
                highlights=highlights,
            )
        )

    deduped = deduplicate_restaurants(records)
    budget_dist: dict[str, int] = {"low": 0, "medium": 0, "high": 0, "unpriced": 0}
    for rec in deduped:
        if rec.budget_tier is None:
            budget_dist["unpriced"] += 1
        else:
            budget_dist[rec.budget_tier.value] += 1

    summary = IngestionSummary(
        raw_rows=len(df),
        dropped_missing_identity=dropped_missing_identity,
        pre_dedup_rows=len(records),
        final_rows=len(deduped),
        rated_rows=sum(1 for r in deduped if r.rating is not None),
        priced_rows=sum(1 for r in deduped if r.estimated_cost is not None),
        output_path="",
        budget_distribution=budget_dist,
    )
    return deduped, summary


def save_processed_restaurants(
    records: list[NormalizedRestaurant],
    output_path: Path,
) -> Path:
    """Persist normalized restaurant records to Parquet."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "restaurant_id": rec.restaurant_id,
            "name": rec.name,
            "location": rec.location,
            "city": rec.city,
            "cuisines": rec.cuisines,
            "estimated_cost": rec.estimated_cost,
            "budget_tier": rec.budget_tier.value if rec.budget_tier else None,
            "rating": rec.rating,
            "highlights": rec.highlights,
        }
        for rec in records
    ]
    df = pd.DataFrame(rows)
    df.to_parquet(output_path, index=False)
    logger.info("Saved %d normalized restaurants to %s", len(df), output_path)
    return output_path


def run_ingestion(
    force_refresh: bool = False,
    output_path: Path | None = None,
) -> IngestionSummary:
    """Execute the full Phase 1 ingestion pipeline and return telemetry."""
    settings = get_settings()
    target_path = output_path or settings.processed_data_path

    raw_df = load_raw_dataset(
        dataset_name=settings.dataset_name,
        raw_data_dir=settings.raw_data_dir,
        force_refresh=force_refresh,
    )
    profile = profile_raw_dataset(raw_df)
    records, summary = preprocess_dataframe(
        raw_df, budget_thresholds=settings.budget_thresholds
    )
    saved_path = save_processed_restaurants(records, target_path)

    return summary.model_copy(
        update={
            "output_path": str(saved_path),
            "profile": profile,
        }
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    result = run_ingestion()
    print(result.model_dump_json(indent=2))
