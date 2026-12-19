"""Streamlit UI contract tests."""

from __future__ import annotations

from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from src.api.service import FiltersResponse
from src.domain.models import (
    RecommendationItem,
    RecommendationRequest,
    RecommendationResponse,
)
from src.ingestion.preprocessor import IngestionSummary


class _StubService:
    def __init__(self) -> None:
        self.request: RecommendationRequest | None = None

    def get_filters(self) -> FiltersResponse:
        return FiltersResponse(
            cities=["Bangalore"],
            locations=["Koramangala"],
            cuisines=["Italian"],
        )

    def recommend(self, request: RecommendationRequest) -> RecommendationResponse:
        self.request = request
        return RecommendationResponse(
            summary="A highly rated Italian option.",
            relaxed_filters=["budget"],
            recommendations=[
                RecommendationItem(
                    rank=1,
                    restaurant_id="rest_001",
                    name="Bistro One",
                    cuisines=["Italian", "Pizza"],
                    rating=4.5,
                    estimated_cost=900,
                    explanation="Well-rated Italian food with casual dining.",
                )
            ],
        )


class _SetupService(_StubService):
    def __init__(self) -> None:
        super().__init__()
        self.ready = False

    def get_filters(self) -> FiltersResponse:
        if not self.ready:
            raise FileNotFoundError("processed dataset is missing")
        return super().get_filters()


def test_streamlit_form_submits_and_renders_recommendations(
    monkeypatch,
) -> None:
    """A submitted dataset-backed form calls the service and renders all card fields."""
    service = _StubService()
    monkeypatch.setattr(
        "src.api.service.RecommendationService", lambda: service
    )
    st.cache_resource.clear()
    app_path = Path(__file__).parents[1] / "src" / "ui" / "app.py"
    app = AppTest.from_file(str(app_path)).run()

    assert not app.exception
    assert app.selectbox[0].options == ["Bangalore", "Koramangala"]
    app.selectbox[1].select("Medium")
    app.multiselect[0].select("Italian")
    app.slider[0].set_value(4.0)
    app.text_area[0].set_value("family-friendly")
    app.number_input[0].set_value(1)
    app.button[0].click().run()

    assert not app.exception
    assert service.request is not None
    assert service.request.location == "Bangalore"
    assert service.request.budget.value == "medium"
    assert service.request.cuisine == ["Italian"]
    assert service.request.min_rating == 4.0
    assert service.request.additional_preferences == "family-friendly"
    assert service.request.top_n == 1
    rendered = "\n".join(element.value for element in app.markdown)
    assert "Bistro One" in rendered
    assert "Italian" in rendered
    assert "Pizza" in rendered
    assert "4.5" in rendered
    assert " / 5" in rendered
    assert "₹900 for two" in rendered
    assert "Well-rated Italian food with casual dining." in rendered
    assert "Filters slightly relaxed" in rendered


def test_streamlit_empty_state_shows_location_suggestions(monkeypatch) -> None:
    """A no-match response renders a friendly empty state and suggested locations."""
    service = _StubService()
    monkeypatch.setattr("src.api.service.RecommendationService", lambda: service)
    st.cache_resource.clear()
    app_path = Path(__file__).parents[1] / "src" / "ui" / "app.py"
    app = AppTest.from_file(str(app_path))
    app.session_state["recommendation_response"] = RecommendationResponse(
        summary="No restaurants found for Atlantis.",
        suggested_locations=["Koramangala"],
    )
    app.session_state["recommendation_location"] = "Atlantis"

    app.run()

    assert not app.exception
    rendered = "\n".join(element.value for element in app.markdown)
    rendered += "\n" + "\n".join(element.value for element in app.info)
    rendered += "\n" + "\n".join(element.value for element in app.caption)
    assert "Restaurants near Atlantis" in rendered
    assert "No restaurants matched this search" in rendered
    assert "Koramangala" in rendered


def test_missing_dataset_can_be_prepared_from_ui(monkeypatch) -> None:
    """Setup action invokes ingestion and reloads the UI when data becomes ready."""
    service = _SetupService()
    ingestion_calls = 0

    def prepare_dataset() -> IngestionSummary:
        nonlocal ingestion_calls
        ingestion_calls += 1
        service.ready = True
        return IngestionSummary(
            raw_rows=1,
            dropped_missing_identity=0,
            pre_dedup_rows=1,
            final_rows=1,
            rated_rows=1,
            priced_rows=1,
            output_path="data/processed/restaurants.parquet",
        )

    monkeypatch.setattr("src.api.service.RecommendationService", lambda: service)
    monkeypatch.setattr("src.ingestion.preprocessor.run_ingestion", prepare_dataset)
    st.cache_resource.clear()
    app_path = Path(__file__).parents[1] / "src" / "ui" / "app.py"
    app = AppTest.from_file(str(app_path)).run()

    assert not app.exception
    assert app.button[0].label == "Prepare restaurant dataset"
    app.button[0].click().run()

    assert not app.exception
    assert ingestion_calls == 1
    assert service.ready
    assert app.selectbox


def test_dataset_setup_shows_write_failure_guidance(monkeypatch) -> None:
    """A failed ingestion displays actionable path-permission guidance."""
    service = _SetupService()

    def fail_to_write() -> IngestionSummary:
        raise FileNotFoundError("unable to create configured output file")

    monkeypatch.setattr("src.api.service.RecommendationService", lambda: service)
    monkeypatch.setattr("src.ingestion.preprocessor.run_ingestion", fail_to_write)
    st.cache_resource.clear()
    app_path = Path(__file__).parents[1] / "src" / "ui" / "app.py"
    app = AppTest.from_file(str(app_path)).run()

    app.button[0].click().run()

    assert not app.exception
    assert any("write permissions" in alert.value for alert in app.error)
