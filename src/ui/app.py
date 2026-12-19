"""Streamlit interface for grounded restaurant recommendations."""

from __future__ import annotations

import html
import logging

import streamlit as st
from pydantic import ValidationError

from src.api.service import RecommendationService
from src.domain.models import RecommendationRequest, RecommendationResponse
from src.engine.llm_client import LLMClientError
from src.ingestion.preprocessor import run_ingestion

logger = logging.getLogger(__name__)

_DARK_THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Commissioner:wght@400;500;600;700&family=Crimson+Pro:wght@600;700&family=Spline+Sans+Mono:wght@500&display=swap');

:root {
  color-scheme: dark;
  --rf-bg: #111315;
  --rf-surface: #1B1F22;
  --rf-surface-low: #16191C;
  --rf-surface-high: #23282C;
  --rf-text: #F4F1EA;
  --rf-muted: #A1A6AA;
  --rf-border: #30363A;
  --rf-amber: #F2A65A;
  --rf-amber-container: #332516;
  --rf-sage: #7FA88B;
  --rf-warning: #E5B567;
  --rf-error: #E57A7A;
}

.stApp, [data-testid="stAppViewContainer"] {
  background: var(--rf-bg);
  color: var(--rf-text);
  font-family: "Commissioner", sans-serif;
}
[data-testid="stHeader"] { background: rgba(17, 19, 21, .94); }
[data-testid="stMainBlockContainer"] {
  max-width: 1280px;
  padding: 1.5rem 1.5rem 3rem;
}
[data-testid="stToolbar"], #MainMenu, footer { visibility: hidden; }

.rf-topbar {
  min-height: 48px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 0 16px;
  border-bottom: 1px solid var(--rf-border);
  margin-bottom: 34px;
}
.rf-brand { display: flex; align-items: center; gap: 11px; }
.rf-brand-mark {
  width: 36px; height: 36px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  color: var(--rf-amber); background: var(--rf-surface);
  border: 1px solid var(--rf-border); font-size: 19px;
}
.rf-brand-name { color: var(--rf-text); font-size: 15px; font-weight: 600; }
.rf-status {
  display: inline-flex; align-items: center; gap: 8px;
  border: 1px solid var(--rf-border); border-radius: 999px;
  background: #1A281E; color: #A8CCB2; padding: 7px 12px;
  font-size: 12px; font-weight: 500;
}
.rf-status-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--rf-sage); }
.rf-hero { margin: 0 0 28px; max-width: 700px; }
.rf-hero h1 {
  margin: 0 0 8px; color: var(--rf-text);
  font: 600 40px/1.15 "Crimson Pro", Georgia, serif; letter-spacing: -.4px;
}
.rf-hero p { margin: 0; color: var(--rf-muted); font-size: 15px; line-height: 1.65; }
.rf-panel-title {
  color: var(--rf-text); font-size: 16px; font-weight: 600;
  padding: 0 0 13px; border-bottom: 1px solid var(--rf-border);
}
.rf-results-heading {
  display: flex; justify-content: space-between; align-items: baseline;
  gap: 12px; padding: 2px 0 12px; border-bottom: 1px solid var(--rf-border);
}
.rf-results-heading h2 {
  margin: 0; color: var(--rf-text);
  font: 600 27px/1.2 "Crimson Pro", Georgia, serif;
}
.rf-count { color: var(--rf-muted); font-size: 12px; white-space: nowrap; }
.rf-banner {
  display: flex; align-items: flex-start; gap: 13px;
  padding: 16px; margin: 14px 0; border: 1px solid var(--rf-border);
  border-radius: 12px; background: var(--rf-surface);
}
.rf-banner-icon { flex: 0 0 auto; color: var(--rf-amber); font-size: 18px; }
.rf-banner-title { margin: 0 0 5px; color: var(--rf-text); font-size: 14px; font-weight: 600; }
.rf-banner-copy { margin: 0; color: var(--rf-muted); font-size: 13px; line-height: 1.6; }
.rf-banner.warning { background: #292216; }
.rf-banner.warning .rf-banner-icon, .rf-banner.warning .rf-banner-title { color: #F2CE91; }
.rf-banner.warning .rf-banner-copy { color: #E5C996; }
.rf-banner.error { background: #2C191A; }
.rf-banner.error .rf-banner-icon, .rf-banner.error .rf-banner-title { color: #F4B4B4; }
.rf-card {
  padding: 19px 20px; margin: 14px 0;
  border: 1px solid var(--rf-border); border-radius: 16px;
  background: var(--rf-surface); transition: background 120ms ease-out, border-color 120ms ease-out;
}
.rf-card:hover { background: var(--rf-surface-high); border-color: #7A8288; }
.rf-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
.rf-card-identity { display: flex; align-items: flex-start; gap: 12px; min-width: 0; }
.rf-rank {
  display: inline-flex; flex: 0 0 auto; width: 32px; height: 32px;
  align-items: center; justify-content: center; border-radius: 50%;
  background: var(--rf-surface-high); border: 1px solid var(--rf-border);
  color: var(--rf-text); font: 500 13px/1 "Spline Sans Mono", monospace;
}
.rf-card:first-of-type .rf-rank { background: var(--rf-amber-container); border-color: var(--rf-amber); color: #F6BE82; }
.rf-card-name { margin: 1px 0 7px; color: var(--rf-text); font-size: 19px; line-height: 1.3; font-weight: 600; overflow-wrap: anywhere; }
.rf-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.rf-tag {
  padding: 4px 9px; border: 1px solid var(--rf-border); border-radius: 999px;
  background: var(--rf-surface-high); color: #C0C4C6; font-size: 11px; line-height: 1.3;
}
.rf-card-metrics { flex: 0 0 auto; text-align: right; }
.rf-rating { color: var(--rf-text); font-size: 19px; line-height: 1.4; font-weight: 600; white-space: nowrap; }
.rf-star { color: var(--rf-amber); }
.rf-rating-suffix { color: var(--rf-muted); font-size: 13px; font-weight: 400; }
.rf-cost { color: var(--rf-muted); font-size: 14px; line-height: 1.6; font-weight: 600; white-space: nowrap; }
.rf-explanation {
  margin: 14px 0 0; padding-top: 13px; border-top: 1px solid var(--rf-border);
  color: #B5B9BC; font-size: 13px; line-height: 1.65;
}
.rf-empty {
  margin-top: 16px; padding: 28px 22px; border: 1px dashed #41484D;
  border-radius: 16px; background: var(--rf-surface-low); text-align: center;
}
.rf-empty-mark { color: var(--rf-amber); font-size: 25px; }
.rf-empty h3 { margin: 9px 0 5px; color: var(--rf-text); font-size: 16px; font-weight: 600; }
.rf-empty p { margin: 0; color: var(--rf-muted); font-size: 13px; line-height: 1.6; }

[data-testid="stVerticalBlockBorderWrapper"] {
  border-color: var(--rf-border) !important;
  border-radius: 16px !important;
  background: var(--rf-surface) !important;
}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {
  color: var(--rf-text) !important; font-size: 12px !important; font-weight: 500 !important;
}
[data-testid="stSelectbox"] [data-baseweb="select"] > div,
[data-testid="stMultiSelect"] [data-baseweb="select"] > div,
[data-testid="stTextArea"] textarea,
[data-testid="stNumberInput"] input {
  background: var(--rf-surface-low) !important;
  border-color: var(--rf-border) !important;
  color: var(--rf-text) !important;
  border-radius: 10px !important;
}
[data-testid="stSelectbox"] [data-baseweb="select"] > div:focus-within,
[data-testid="stMultiSelect"] [data-baseweb="select"] > div:focus-within,
[data-testid="stTextArea"] textarea:focus,
[data-testid="stNumberInput"] input:focus {
  border-color: var(--rf-amber) !important;
  box-shadow: 0 0 0 1px var(--rf-amber) !important;
}
[data-testid="stMultiSelect"] [data-baseweb="tag"] {
  color: #F6BE82 !important; background: var(--rf-amber-container) !important;
}
[data-testid="stSlider"] [role="slider"] { background: var(--rf-amber) !important; }
[data-testid="stSlider"] [data-baseweb="slider"] > div > div { background: var(--rf-amber) !important; }
[data-testid="stForm"] { border: 0; padding: 0; }
[data-testid="stFormSubmitButton"] button {
  min-height: 44px; border: 1px solid var(--rf-amber) !important;
  border-radius: 10px !important; background: var(--rf-amber) !important;
  color: #1F1406 !important; font-weight: 700 !important;
  transition: filter 120ms ease-out, transform 120ms ease-out;
}
[data-testid="stFormSubmitButton"] button:hover { filter: brightness(1.06); transform: translateY(-1px); }
[data-testid="stFormSubmitButton"] button:focus-visible { outline: 2px solid var(--rf-amber); outline-offset: 3px; }
[data-testid="stAlert"] { border-radius: 12px; }

@media (max-width: 720px) {
  [data-testid="stMainBlockContainer"] { padding: 1rem 1rem 2rem; }
  .rf-topbar { margin-bottom: 25px; }
  .rf-hero h1 { font-size: 33px; }
  .rf-results-heading h2 { font-size: 24px; }
  .rf-card { padding: 16px; }
  .rf-card-head { gap: 10px; }
  .rf-card-name { font-size: 17px; }
  .rf-card-metrics { max-width: 112px; }
  .rf-rating { font-size: 16px; }
  .rf-cost { font-size: 12px; }
}
</style>
"""


@st.cache_resource(show_spinner=False)
def _get_service() -> RecommendationService:
    """Reuse the service and its loaded dataset between Streamlit reruns."""
    return RecommendationService()


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _format_rating(rating: float | None) -> str:
    return f"{rating:.1f}" if rating is not None else "Not rated"


def _format_cost(cost: int | float | None) -> str:
    if cost is None:
        return "Cost not available"
    formatted = f"{cost:,.0f}" if isinstance(cost, int) or cost.is_integer() else f"{cost:,.2f}"
    return f"₹{formatted} for two"


def _render_header() -> None:
    st.markdown(
        """
        <header class="rf-topbar">
          <div class="rf-brand">
            <span class="rf-brand-mark" aria-hidden="true">✦</span>
            <span class="rf-brand-name">Restaurant Finder</span>
          </div>
          <span class="rf-status"><span class="rf-status-dot"></span>Guide ready</span>
        </header>
        <section class="rf-hero">
          <h1>Find your next favorite.</h1>
          <p>Personalized restaurant recommendations ranked by fit, guest rating,
          and estimated cost—with clear reasoning for every table.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_banner(title: str, message: str, variant: str = "info") -> None:
    icon = {"info": "✦", "warning": "↗", "error": "!"}.get(variant, "✦")
    st.markdown(
        f"""
        <section class="rf-banner {_escape(variant)}" role="status">
          <span class="rf-banner-icon" aria-hidden="true">{icon}</span>
          <div>
            <p class="rf-banner-title">{_escape(title)}</p>
            <p class="rf-banner-copy">{_escape(message)}</p>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_response(response: RecommendationResponse, location: str) -> None:
    """Render the dynamic comparison summary, notices, and ranked result cards."""
    if response.recommendations:
        count = len(response.recommendations)
        safe_location = _escape(location)
        st.markdown(
            f"""
            <div class="rf-results-heading">
              <h2>Recommended in {safe_location}</h2>
              <span class="rf-count">{count} recommendation{"s" if count != 1 else ""}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="rf-results-heading">
              <h2>Restaurants near {_escape(location)}</h2>
              <span class="rf-count">No matches yet</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if response.summary:
        _render_banner("Comparison summary", response.summary)

    if response.fallback_used:
        _render_banner(
            "Showing closest matches",
            "AI ranking was unavailable, so these restaurants are ordered using "
            "deterministic preference matching.",
            "warning",
        )

    if response.relaxed_filters:
        _render_banner(
            "Filters slightly relaxed",
            "We broadened " + ", ".join(response.relaxed_filters)
            + " to include more options.",
            "warning",
        )

    if not response.recommendations:
        suggestions = ""
        if response.suggested_locations:
            suggestions = (
                "<p>Try one of these locations: "
                + _escape(", ".join(response.suggested_locations))
                + ".</p>"
            )
        st.markdown(
            f"""
            <section class="rf-empty">
              <div class="rf-empty-mark" aria-hidden="true">⌖</div>
              <h3>No restaurants matched this search</h3>
              <p>Try another location or loosen a filter to see more options.</p>
              {suggestions}
            </section>
            """,
            unsafe_allow_html=True,
        )
        return

    for recommendation in response.recommendations:
        cuisines = recommendation.cuisines or ["Cuisine not listed"]
        tags = "".join(
            f'<span class="rf-tag">{_escape(cuisine)}</span>'
            for cuisine in cuisines
        )
        rating = _format_rating(recommendation.rating)
        rating_markup = (
            f'<span class="rf-star" aria-hidden="true">★</span> {rating}'
            '<span class="rf-rating-suffix"> / 5</span>'
            if recommendation.rating is not None
            else f'<span class="rf-rating-suffix">{rating}</span>'
        )
        st.markdown(
            f"""
            <article class="rf-card">
              <div class="rf-card-head">
                <div class="rf-card-identity">
                  <span class="rf-rank">{recommendation.rank}</span>
                  <div>
                    <h3 class="rf-card-name">{_escape(recommendation.name)}</h3>
                    <div class="rf-tags">{tags}</div>
                  </div>
                </div>
                <div class="rf-card-metrics">
                  <div class="rf-rating">{rating_markup}</div>
                  <div class="rf-cost">{_escape(_format_cost(recommendation.estimated_cost))}</div>
                </div>
              </div>
              <p class="rf-explanation">{_escape(recommendation.explanation)}</p>
            </article>
            """,
            unsafe_allow_html=True,
        )


def _render_preferences(service: RecommendationService) -> None:
    """Render dataset-backed preference controls and run submitted requests."""
    filters = service.get_filters()
    locations = sorted(set(filters.cities + filters.locations), key=str.casefold)

    with st.container(border=True):
        st.markdown('<div class="rf-panel-title">Preferences</div>', unsafe_allow_html=True)
        if not locations:
            st.warning(
                "The processed restaurant dataset is empty. Run the Phase 1 "
                "ingestion pipeline before requesting recommendations."
            )
            return

        with st.form("recommendation_preferences"):
            location = st.selectbox("Location", options=locations)
            budget = st.selectbox(
                "Budget",
                options=["Any budget", *filters.budgets],
                format_func=lambda value: (
                    "Any budget" if value == "Any budget" else value.title()
                ),
            )
            cuisines = st.multiselect("Cuisine", options=filters.cuisines)
            min_rating = st.slider(
                "Minimum rating",
                min_value=0.0,
                max_value=5.0,
                value=0.0,
                step=0.1,
                format="%.1f",
            )
            additional_preferences = st.text_area(
                "Additional preferences",
                placeholder="e.g. family-friendly, quick service",
                max_chars=500,
                height=82,
            )
            top_n = st.number_input(
                "Recommendations",
                min_value=1,
                max_value=25,
                value=5,
                step=1,
            )
            submitted = st.form_submit_button(
                "⌕  Find restaurants",
                type="primary",
                use_container_width=True,
            )

    if not submitted:
        return

    try:
        request = RecommendationRequest(
            location=location,
            budget=None if budget == "Any budget" else budget,
            cuisine=cuisines,
            min_rating=min_rating or None,
            additional_preferences=additional_preferences,
            top_n=top_n,
        )
        with st.spinner("Finding and ranking restaurants..."):
            response = service.recommend(request)
    except FileNotFoundError as exc:
        logger.warning("Recommendation data is unavailable (%s).", type(exc).__name__)
        st.error(
            "The processed restaurant dataset is unavailable. Run the Phase 1 "
            "ingestion pipeline and try again."
        )
        return
    except (LLMClientError, ValidationError, ValueError, OSError) as exc:
        logger.warning("Recommendation request failed (%s).", type(exc).__name__)
        st.error(
            "We couldn't complete this request. Check the LLM configuration and "
            "try again."
        )
        return

    st.session_state["recommendation_response"] = response
    st.session_state["recommendation_location"] = location


def _render_dataset_setup() -> None:
    """Offer to download, preprocess, and persist the dataset from the UI."""
    st.error(
        "The processed restaurant dataset is not available yet. Prepare it to "
        "enable restaurant recommendations."
    )
    st.caption(
        "This downloads the configured Hugging Face dataset and writes the raw "
        "cache and processed store to the paths configured in .env."
    )
    if not st.button("Prepare restaurant dataset", type="primary"):
        return

    try:
        with st.spinner("Downloading and preparing restaurant data..."):
            summary = run_ingestion()
    except (OSError, RuntimeError, ValueError) as exc:
        logger.warning("Dataset preparation failed (%s).", type(exc).__name__)
        st.error(
            f"Dataset preparation failed ({type(exc).__name__}). Check the "
            "terminal output, internet connection, and write permissions for "
            "RAW_DATA_DIR and PROCESSED_DATA_PATH."
        )
        return

    _get_service.clear()
    st.session_state.pop("recommendation_response", None)
    st.session_state.pop("recommendation_location", None)
    st.success(f"Prepared {summary.final_rows:,} restaurants. Loading the app...")
    st.rerun()


def main(service: RecommendationService | None = None) -> None:
    """Run the Streamlit application."""
    st.set_page_config(
        page_title="Restaurant Finder",
        page_icon="🍽️",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(_DARK_THEME_CSS, unsafe_allow_html=True)
    _render_header()

    recommendation_service = service or _get_service()
    preferences_column, results_column = st.columns([0.85, 1.85], gap="large")
    with preferences_column:
        try:
            _render_preferences(recommendation_service)
        except FileNotFoundError as exc:
            logger.warning("Restaurant metadata is unavailable (%s).", type(exc).__name__)
            _render_dataset_setup()

    with results_column:
        response = st.session_state.get("recommendation_response")
        location = st.session_state.get("recommendation_location")
        if isinstance(response, RecommendationResponse) and isinstance(location, str):
            _render_response(response, location)
        else:
            st.markdown(
                """
                <div class="rf-results-heading">
                  <h2>Your recommendations</h2>
                  <span class="rf-count">Personalized for you</span>
                </div>
                <section class="rf-empty">
                  <div class="rf-empty-mark" aria-hidden="true">✦</div>
                  <h3>Find a table that feels right</h3>
                  <p>Choose your preferences and we’ll bring together the best
                  matching restaurants, with clear details to help you compare.</p>
                </section>
                """,
                unsafe_allow_html=True,
            )


if __name__ == "__main__":
    main()
