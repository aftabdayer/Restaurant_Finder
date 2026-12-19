"""Hugging Face dataset loader, local raw cache, and schema profiler."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pandas as pd
from datasets import load_dataset
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

RAW_CACHE_FILENAME = "zomato_raw.parquet"
REQUIRED_RAW_COLUMNS = (
    "name",
    "location",
    "cuisines",
    "rate",
    "approx_cost(for two people)",
)
_COST_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


class DatasetProfile(BaseModel):
    """Summary statistics and schema profile for the raw Zomato dataset."""

    row_count: int
    columns: list[str]
    null_counts: dict[str, int]
    sample_rates: list[str] = Field(default_factory=list)
    sample_costs: list[str] = Field(default_factory=list)
    cost_quantiles: dict[str, float] = Field(default_factory=dict)


def load_raw_dataset(
    dataset_name: str,
    raw_data_dir: Path,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load the Zomato dataset, caching a raw Parquet snapshot under data/raw/."""
    raw_data_dir.mkdir(parents=True, exist_ok=True)
    cache_path = raw_data_dir / RAW_CACHE_FILENAME

    if cache_path.exists() and not force_refresh:
        logger.info("Loading cached raw dataset from %s", cache_path)
        return pd.read_parquet(cache_path)

    logger.info("Loading dataset '%s' from Hugging Face...", dataset_name)
    try:
        ds = load_dataset(dataset_name, split="train")
    except Exception as exc:
        if cache_path.exists():
            logger.warning(
                "Hugging Face load failed (%s); falling back to cached file %s",
                exc,
                cache_path,
            )
            return pd.read_parquet(cache_path)
        raise RuntimeError(
            f"Failed to load dataset '{dataset_name}' from Hugging Face and no "
            f"local cache exists at '{cache_path}'."
        ) from exc

    df = ds.to_pandas()
    df.to_parquet(cache_path, index=False)
    logger.info("Cached raw dataset (%d rows) to %s", len(df), cache_path)
    return df


def _parse_numeric_costs(series: pd.Series) -> pd.Series:
    """Extract positive numeric cost values for profiling quantiles."""
    def _extract(val: str) -> str | None:
        match = _COST_NUMBER_RE.search(val.replace(",", ""))
        return match.group(0) if match else None

    cleaned = series.dropna().astype(str).map(_extract)
    numeric = pd.to_numeric(cleaned, errors="coerce").dropna()
    return numeric[numeric > 0]


def profile_raw_dataset(df: pd.DataFrame) -> DatasetProfile:
    """Validate required columns and compute null rates, samples, and cost quantiles."""
    missing_cols = [col for col in REQUIRED_RAW_COLUMNS if col not in df.columns]
    if missing_cols:
        raise ValueError(
            f"Raw dataset is missing required columns: {missing_cols}. "
            f"Available columns: {list(df.columns)}"
        )

    null_counts = {str(col): int(count) for col, count in df.isna().sum().items()}
    sample_rates = [str(v) for v in df["rate"].dropna().unique()[:15]]
    sample_costs = [
        str(v) for v in df["approx_cost(for two people)"].dropna().unique()[:15]
    ]

    numeric_costs = _parse_numeric_costs(df["approx_cost(for two people)"])
    cost_quantiles: dict[str, float] = {}
    if not numeric_costs.empty:
        cost_quantiles = {
            "min": float(numeric_costs.min()),
            "p33": float(numeric_costs.quantile(0.33)),
            "p50": float(numeric_costs.quantile(0.50)),
            "p66": float(numeric_costs.quantile(0.66)),
            "max": float(numeric_costs.max()),
        }

    return DatasetProfile(
        row_count=len(df),
        columns=[str(c) for c in df.columns],
        null_counts=null_counts,
        sample_rates=sample_rates,
        sample_costs=sample_costs,
        cost_quantiles=cost_quantiles,
    )
