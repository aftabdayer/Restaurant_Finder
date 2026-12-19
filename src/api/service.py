"""FastAPI application service, metadata endpoints, and structured observability."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.config import Settings, get_settings
from src.domain.models import BudgetTier, RecommendationRequest, RecommendationResponse
from src.engine.llm_client import LLMClient, ProviderLLMClient
from src.engine.recommender import RecommendationEngine, RecommendationMetrics
from src.integration.filter_engine import RestaurantFilterEngine

logger = logging.getLogger("zomato_recommender.api")


class HealthResponse(BaseModel):
    """Service readiness and non-sensitive configuration status."""

    status: str
    dataset_loaded: bool
    restaurant_count: int
    llm_provider: str
    llm_model: str


class FiltersResponse(BaseModel):
    """Available filter metadata served for UI dropdowns and autocomplete."""

    cities: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    cuisines: list[str] = Field(default_factory=list)
    budgets: list[str] = Field(default_factory=lambda: [t.value for t in BudgetTier])


def _validate_cors_origins(origins: list[str]) -> list[str]:
    """Validate configured browser origins; wildcards and URL paths are not allowed."""
    validated: list[str] = []
    for origin in origins:
        candidate = origin.strip()
        parsed = urlsplit(candidate)
        if (
            candidate == "*"
            or parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "CORS origins must be explicit HTTP(S) origins without paths, "
                "queries, fragments, or wildcards."
            )
        if candidate not in validated:
            validated.append(candidate)
    return validated


def _configured_cors_origins() -> list[str]:
    """Read the exact browser origin allowlist from the runtime environment."""
    raw_origins = os.getenv("CORS_ORIGINS", "")
    return _validate_cors_origins(
        [origin for origin in raw_origins.split(",") if origin.strip()]
    )


def _log_request_metrics(
    metrics: RecommendationMetrics,
    settings: Settings,
) -> None:
    """Emit structured per-request telemetry excluding all secrets/PII."""
    payload: dict[str, Any] = {
        "event": "recommendation_request",
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "location_matched": metrics.location_matched,
        "candidate_pool_count": metrics.candidate_pool_count,
        "relaxed_filters": metrics.relaxed_filters,
        "final_recommendation_count": metrics.final_recommendation_count,
        "prompt_tokens": metrics.prompt_tokens,
        "completion_tokens": metrics.completion_tokens,
        "total_tokens": metrics.total_tokens,
        "fallback_activated": metrics.fallback_activated,
        "latency_ms": metrics.latency_ms,
    }
    logger.info(json.dumps(payload, ensure_ascii=False))


class RecommendationService:
    """Application service facade coordinating store loading, recommendations, and logs."""

    def __init__(
        self,
        settings: Settings | None = None,
        filter_engine: RestaurantFilterEngine | None = None,
        llm_client: LLMClient | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._filter_engine = filter_engine
        self._llm_client = llm_client or ProviderLLMClient(settings=self._settings)
        self._engine: RecommendationEngine | None = None
        if self._filter_engine is not None:
            self._engine = RecommendationEngine(
                filter_engine=self._filter_engine,
                llm_client=self._llm_client,
                candidate_pool_size=self._settings.candidate_pool_size,
            )

    def _ensure_loaded(self) -> tuple[RestaurantFilterEngine, RecommendationEngine]:
        """Lazily load the processed restaurant store if not yet initialized."""
        if self._filter_engine is None:
            path: Path = self._settings.processed_data_path
            self._filter_engine = RestaurantFilterEngine.from_parquet(path)
        if self._engine is None:
            self._engine = RecommendationEngine(
                filter_engine=self._filter_engine,
                llm_client=self._llm_client,
                candidate_pool_size=self._settings.candidate_pool_size,
            )
        return self._filter_engine, self._engine

    def health(self) -> HealthResponse:
        """Return readiness status based on processed dataset availability."""
        try:
            filter_engine, _ = self._ensure_loaded()
            count = filter_engine.restaurant_count()
            ready = count > 0
            return HealthResponse(
                status="ok" if ready else "degraded",
                dataset_loaded=ready,
                restaurant_count=count,
                llm_provider=self._settings.llm_provider,
                llm_model=self._settings.llm_model,
            )
        except FileNotFoundError:
            return HealthResponse(
                status="degraded",
                dataset_loaded=False,
                restaurant_count=0,
                llm_provider=self._settings.llm_provider,
                llm_model=self._settings.llm_model,
            )

    def get_filters(self) -> FiltersResponse:
        """Return sorted cities, locations, cuisines, and budget tiers."""
        filter_engine, _ = self._ensure_loaded()
        return FiltersResponse(
            cities=filter_engine.available_cities(),
            locations=filter_engine.available_locations(),
            cuisines=filter_engine.available_cuisines(),
        )

    def recommend(self, request: RecommendationRequest) -> RecommendationResponse:
        """Execute recommendation request and emit structured observability logs."""
        _, engine = self._ensure_loaded()
        response, metrics = engine.recommend_with_metrics(request)
        _log_request_metrics(
            metrics=metrics,
            settings=self._settings,
        )
        return response


def create_app(
    service: RecommendationService | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app_instance = FastAPI(
        title="AI-Powered Restaurant Recommendation Service",
        version="0.1.0",
        description="Zomato-inspired restaurant recommendations combining deterministic filtering with LLM ranking.",
    )
    allowed_origins = _validate_cors_origins(
        _configured_cors_origins() if cors_origins is None else cors_origins
    )
    if allowed_origins:
        app_instance.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )

    svc = service or RecommendationService()
    app_instance.state.service = svc

    @app_instance.get("/health", response_model=HealthResponse)
    def health_endpoint() -> HealthResponse:
        result = svc.health()
        if not result.dataset_loaded:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=result.model_dump(),
            )
        return result

    @app_instance.get("/filters", response_model=FiltersResponse)
    def filters_endpoint() -> FiltersResponse:
        try:
            return svc.get_filters()
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    @app_instance.post("/recommendations", response_model=RecommendationResponse)
    def recommendations_endpoint(
        request: RecommendationRequest,
    ) -> RecommendationResponse:
        try:
            return svc.recommend(request)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    return app_instance


app = create_app()
