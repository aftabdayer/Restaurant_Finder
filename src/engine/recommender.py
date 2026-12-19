"""Recommendation orchestrator with grounding checks, hydration, and fallback."""

from __future__ import annotations

import json
import logging
import re
import time

from pydantic import BaseModel, Field, ValidationError

from src.config import CANDIDATE_POOL_SIZE
from src.domain.models import (
    NormalizedRestaurant,
    RecommendationItem,
    RecommendationRequest,
    RecommendationResponse,
)
from src.engine.llm_client import LLMClient, LLMClientError, RawLLMResponse
from src.integration.filter_engine import FilterResult, RestaurantFilterEngine
from src.integration.prompt_builder import build_prompt

logger = logging.getLogger(__name__)

_CODE_FENCE_RE = re.compile(
    r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$",
    re.DOTALL | re.IGNORECASE,
)


class _LLMPick(BaseModel):
    rank: int = 1
    restaurant_id: str
    explanation: str


class _LLMOutput(BaseModel):
    summary: str | None = None
    recommendations: list[_LLMPick] = Field(default_factory=list)


class RecommendationMetrics(BaseModel):
    """Per-request execution telemetry for observability."""

    location_matched: bool = True
    candidate_pool_count: int = 0
    relaxed_filters: list[str] = Field(default_factory=list)
    final_recommendation_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    fallback_activated: bool = False
    latency_ms: float = 0.0


def _strip_markdown_fences(raw_text: str) -> str:
    """Remove optional ```json ... ``` markdown wrappers around JSON output."""
    text = raw_text.strip()
    match = _CODE_FENCE_RE.match(text)
    return match.group(1).strip() if match else text


def _template_explanation(
    rec: NormalizedRestaurant,
    relaxed_filters: list[str],
) -> str:
    """Generate a grounded fallback explanation from authoritative restaurant data."""
    cuisines_str = ", ".join(rec.cuisines[:3]) if rec.cuisines else "varied cuisines"
    rating_str = f"{rec.rating:.1f}/5 rating" if rec.rating is not None else "newly listed"
    cost_str = (
        f"approx. ₹{rec.estimated_cost} for two"
        if rec.estimated_cost is not None
        else "cost details unavailable"
    )
    highlights_str = (
        f" Highlights: {', '.join(rec.highlights[:3])}."
        if rec.highlights
        else ""
    )
    relax_note = (
        f" (Selected with relaxed {', '.join(relaxed_filters)} filters due to limited exact matches.)"
        if relaxed_filters
        else ""
    )
    return (
        f"Offers {cuisines_str} in {rec.location} with {rating_str} and "
        f"{cost_str}.{highlights_str}{relax_note}"
    )


def _hydrate_item(
    rank: int,
    candidate: NormalizedRestaurant,
    explanation: str,
) -> RecommendationItem:
    """Construct a RecommendationItem using authoritative local metadata."""
    return RecommendationItem(
        rank=rank,
        restaurant_id=candidate.restaurant_id,
        name=candidate.name,
        cuisines=candidate.cuisines,
        rating=candidate.rating,
        estimated_cost=candidate.estimated_cost,
        explanation=explanation.strip(),
    )


def _build_fallback_response(
    request: RecommendationRequest,
    filter_result: FilterResult,
) -> RecommendationResponse:
    """Return top-N deterministically ranked candidates with template explanations."""
    target_n = min(request.top_n, len(filter_result.candidates))
    top_candidates = filter_result.candidates[:target_n]
    items = [
        _hydrate_item(
            rank=idx,
            candidate=cand,
            explanation=_template_explanation(cand, filter_result.relaxed_filters),
        )
        for idx, cand in enumerate(top_candidates, start=1)
    ]
    relax_summary = (
        f" Filters relaxed: {', '.join(filter_result.relaxed_filters)}."
        if filter_result.relaxed_filters
        else ""
    )
    summary = (
        f"Top {len(items)} matches in {request.location} ranked by rating and "
        f"preference alignment (fallback mode).{relax_summary}"
    )
    return RecommendationResponse(
        summary=summary,
        relaxed_filters=filter_result.relaxed_filters,
        recommendations=items,
        suggested_locations=[],
        fallback_used=True,
    )


class RecommendationEngine:
    """Orchestrates filtering, prompt building, LLM ranking, grounding, and fallback."""

    def __init__(
        self,
        filter_engine: RestaurantFilterEngine,
        llm_client: LLMClient,
        candidate_pool_size: int = CANDIDATE_POOL_SIZE,
    ) -> None:
        self._filter_engine = filter_engine
        self._llm_client = llm_client
        self._candidate_pool_size = candidate_pool_size

    def recommend(self, request: RecommendationRequest) -> RecommendationResponse:
        """Execute end-to-end recommendation flow and return validated response."""
        response, _ = self.recommend_with_metrics(request)
        return response

    def recommend_with_metrics(
        self, request: RecommendationRequest
    ) -> tuple[RecommendationResponse, RecommendationMetrics]:
        """Execute recommendation flow and return both response and telemetry."""
        start = time.perf_counter()
        filter_result = self._filter_engine.filter_candidates(
            request, candidate_pool_size=self._candidate_pool_size
        )

        if not filter_result.location_matched or not filter_result.candidates:
            suggestions = filter_result.suggested_locations
            suggestion_text = (
                f" Try one of: {', '.join(suggestions)}."
                if suggestions
                else ""
            )
            response = RecommendationResponse(
                summary=(
                    f"No restaurants found matching location '{request.location}'."
                    f"{suggestion_text}"
                ),
                relaxed_filters=[],
                recommendations=[],
                suggested_locations=suggestions,
                fallback_used=False,
            )
            metrics = RecommendationMetrics(
                location_matched=False,
                candidate_pool_count=0,
                relaxed_filters=[],
                final_recommendation_count=0,
                fallback_activated=False,
                latency_ms=round((time.perf_counter() - start) * 1000, 2),
            )
            return response, metrics

        prompt = build_prompt(request, filter_result)
        raw_response: RawLLMResponse | None = None
        parsed_output: _LLMOutput | None = None

        try:
            raw_response = self._llm_client.generate_recommendations(prompt)
            cleaned_json = _strip_markdown_fences(raw_response.raw_text)
            payload = json.loads(cleaned_json)
            parsed_output = _LLMOutput.model_validate(payload)
        except (
            LLMClientError,
            TimeoutError,
            ConnectionError,
            json.JSONDecodeError,
            ValidationError,
        ) as exc:
            logger.warning(
                "LLM ranking failed (%s); activating fallback.", type(exc).__name__
            )

        if parsed_output is None:
            response = _build_fallback_response(request, filter_result)
            metrics = RecommendationMetrics(
                location_matched=True,
                candidate_pool_count=len(filter_result.candidates),
                relaxed_filters=filter_result.relaxed_filters,
                final_recommendation_count=len(response.recommendations),
                prompt_tokens=raw_response.prompt_tokens if raw_response else 0,
                completion_tokens=raw_response.completion_tokens if raw_response else 0,
                total_tokens=raw_response.total_tokens if raw_response else 0,
                fallback_activated=True,
                latency_ms=round((time.perf_counter() - start) * 1000, 2),
            )
            return response, metrics

        candidate_map = {c.restaurant_id: c for c in filter_result.candidates}
        target_n = min(request.top_n, len(filter_result.candidates))
        seen_ids: set[str] = set()
        hydrated: list[RecommendationItem] = []

        for pick in parsed_output.recommendations:
            cand = candidate_map.get(pick.restaurant_id)
            if cand is None or pick.restaurant_id in seen_ids:
                continue
            explanation = pick.explanation.strip()
            if not explanation:
                continue
            seen_ids.add(pick.restaurant_id)
            hydrated.append(
                _hydrate_item(
                    rank=len(hydrated) + 1,
                    candidate=cand,
                    explanation=explanation,
                )
            )
            if len(hydrated) >= target_n:
                break

        if not hydrated:
            logger.warning(
                "LLM output contained zero valid grounded restaurant_ids; activating fallback."
            )
            response = _build_fallback_response(request, filter_result)
            metrics = RecommendationMetrics(
                location_matched=True,
                candidate_pool_count=len(filter_result.candidates),
                relaxed_filters=filter_result.relaxed_filters,
                final_recommendation_count=len(response.recommendations),
                prompt_tokens=raw_response.prompt_tokens if raw_response else 0,
                completion_tokens=raw_response.completion_tokens if raw_response else 0,
                total_tokens=raw_response.total_tokens if raw_response else 0,
                fallback_activated=True,
                latency_ms=round((time.perf_counter() - start) * 1000, 2),
            )
            return response, metrics

        # Backfill remaining slots deterministically if partial hallucination/dedup reduced count
        if len(hydrated) < target_n:
            for cand in filter_result.candidates:
                if cand.restaurant_id in seen_ids:
                    continue
                seen_ids.add(cand.restaurant_id)
                hydrated.append(
                    _hydrate_item(
                        rank=len(hydrated) + 1,
                        candidate=cand,
                        explanation=_template_explanation(
                            cand, filter_result.relaxed_filters
                        ),
                    )
                )
                if len(hydrated) >= target_n:
                    break

        summary_text = parsed_output.summary.strip() if parsed_output.summary else None
        response = RecommendationResponse(
            summary=summary_text or None,
            relaxed_filters=filter_result.relaxed_filters,
            recommendations=hydrated,
            suggested_locations=[],
            fallback_used=False,
        )
        metrics = RecommendationMetrics(
            location_matched=True,
            candidate_pool_count=len(filter_result.candidates),
            relaxed_filters=filter_result.relaxed_filters,
            final_recommendation_count=len(hydrated),
            prompt_tokens=raw_response.prompt_tokens if raw_response else 0,
            completion_tokens=raw_response.completion_tokens if raw_response else 0,
            total_tokens=raw_response.total_tokens if raw_response else 0,
            fallback_activated=False,
            latency_ms=round((time.perf_counter() - start) * 1000, 2),
        )
        return response, metrics
