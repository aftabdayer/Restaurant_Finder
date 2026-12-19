import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  getFilters,
  getRecommendations,
} from "./lib/api";
import type {
  Budget,
  FiltersResponse,
  RecommendationResponse,
} from "./lib/api";

function formatCost(cost: number | null): string {
  return cost === null
    ? "Cost not available"
    : `₹${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(cost)} for two`;
}

export default function Home() {
  const [filters, setFilters] = useState<FiltersResponse | null>(null);
  const [filtersError, setFiltersError] = useState<string | null>(null);
  const [location, setLocation] = useState("");
  const [budget, setBudget] = useState<Budget | "">("");
  const [cuisines, setCuisines] = useState<string[]>([]);
  const [minimumRating, setMinimumRating] = useState(0);
  const [preferences, setPreferences] = useState("");
  const [topN, setTopN] = useState(5);
  const [response, setResponse] = useState<RecommendationResponse | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getFilters(controller.signal)
      .then((data) => {
        setFilters(data);
        const options = [...new Set([...data.cities, ...data.locations])].sort(
          (a, b) => a.localeCompare(b),
        );
        setLocation(options[0] ?? "");
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setFiltersError(
            error instanceof Error ? error.message : "Could not load restaurant filters.",
          );
        }
      });
    return () => controller.abort();
  }, []);

  const locations = useMemo(
    () =>
      filters
        ? [...new Set([...filters.cities, ...filters.locations])].sort((a, b) =>
            a.localeCompare(b),
          )
        : [],
    [filters],
  );

  function toggleCuisine(cuisine: string) {
    setCuisines((selected) =>
      selected.includes(cuisine)
        ? selected.filter((item) => item !== cuisine)
        : [...selected, cuisine],
    );
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setRequestError(null);
    setIsSubmitting(true);
    try {
      const result = await getRecommendations({
        location,
        budget: budget || null,
        cuisine: cuisines,
        min_rating: minimumRating > 0 ? minimumRating : null,
        additional_preferences: preferences.trim() || null,
        top_n: topN,
      });
      setResponse(result);
    } catch (error: unknown) {
      setRequestError(
        error instanceof Error ? error.message : "Could not get recommendations.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Restaurant Finder home">
          <span className="brand-mark" aria-hidden="true">✦</span>
          <span>Restaurant Finder</span>
        </a>
        <span className={`service-status ${filtersError ? "status-error" : ""}`}>
          <span className="status-dot" aria-hidden="true" />
          {filtersError ? "Service unavailable" : filters ? "Guide ready" : "Connecting"}
        </span>
      </header>

      <main className="main-content">
        <section className="hero">
          <p className="eyebrow">A better table, picked for you</p>
          <h1>Find your next favorite.</h1>
          <p>
            Personalized restaurant recommendations ranked by fit, guest rating,
            and estimated cost—with clear reasoning for every table.
          </p>
        </section>

        <div className="workspace">
          <aside className="preferences-panel" aria-label="Search preferences">
            <div className="panel-heading">
              <h2>Preferences</h2>
              <button
                className="text-button"
                type="button"
                onClick={() => {
                  setBudget("");
                  setCuisines([]);
                  setMinimumRating(0);
                  setPreferences("");
                  setTopN(5);
                }}
              >
                Reset
              </button>
            </div>

            {filtersError && (
              <div className="notice error-notice" role="alert">
                <strong>Could not load restaurant data</strong>
                <p>{filtersError}</p>
                <button className="secondary-button" type="button" onClick={() => window.location.reload()}>
                  Try again
                </button>
              </div>
            )}

            {!filtersError && !filters && (
              <div className="loading-state" role="status">
                <span className="spinner" />
                Loading available locations and cuisines…
              </div>
            )}

            {filters && locations.length === 0 && (
              <div className="notice" role="status">
                The restaurant dataset is empty. Prepare the dataset on the backend
                before requesting recommendations.
              </div>
            )}

            <form className="filter-form" onSubmit={submit}>
              <label className="field">
                <span>Location</span>
                <select
                  required
                  value={location}
                  onChange={(event) => setLocation(event.target.value)}
                  disabled={!locations.length || isSubmitting}
                >
                  {locations.map((item) => (
                    <option key={item} value={item}>{item}</option>
                  ))}
                </select>
              </label>

              <fieldset className="field">
                <legend>Budget</legend>
                <div className="budget-options">
                  <button
                    className={`choice-button ${budget === "" ? "selected" : ""}`}
                    type="button"
                    aria-pressed={budget === ""}
                    onClick={() => setBudget("")}
                  >
                    Any budget
                  </button>
                  {(filters?.budgets ?? ["low", "medium", "high"]).map((tier) => (
                    <button
                      className={`choice-button ${budget === tier ? "selected" : ""}`}
                      type="button"
                      key={tier}
                      aria-pressed={budget === tier}
                      onClick={() => setBudget(tier)}
                    >
                      {tier[0].toUpperCase() + tier.slice(1)}
                    </button>
                  ))}
                </div>
              </fieldset>

              <fieldset className="field">
                <legend>Cuisine</legend>
                <div className="cuisine-list">
                  {(filters?.cuisines ?? []).map((cuisine) => (
                    <button
                      className={`cuisine-chip ${cuisines.includes(cuisine) ? "selected" : ""}`}
                      type="button"
                      key={cuisine}
                      aria-pressed={cuisines.includes(cuisine)}
                      onClick={() => toggleCuisine(cuisine)}
                    >
                      {cuisines.includes(cuisine) && <span aria-hidden="true">✓</span>}
                      {cuisine}
                    </button>
                  ))}
                </div>
              </fieldset>

              <label className="field rating-field">
                <span className="field-row">
                  <span>Minimum rating</span>
                  <output>{minimumRating.toFixed(1)} / 5</output>
                </span>
                <input
                  type="range"
                  min="0"
                  max="5"
                  step="0.5"
                  value={minimumRating}
                  onChange={(event) => setMinimumRating(Number(event.target.value))}
                />
                <span className="range-labels"><span>0.0</span><span>2.5</span><span>5.0</span></span>
              </label>

              <label className="field">
                <span>Additional preferences</span>
                <textarea
                  maxLength={500}
                  rows={3}
                  placeholder="e.g. family-friendly, quick service"
                  value={preferences}
                  onChange={(event) => setPreferences(event.target.value)}
                />
                <small className="character-count">{preferences.length}/500</small>
              </label>

              <label className="field">
                <span>Number of recommendations</span>
                <input
                  type="number"
                  min="1"
                  max="25"
                  value={topN}
                  onChange={(event) => setTopN(Math.min(25, Math.max(1, Number(event.target.value))))}
                  required
                />
              </label>

              <button
                className="submit-button"
                type="submit"
                disabled={!filters || !location || isSubmitting || locations.length === 0}
              >
                {isSubmitting ? <><span className="spinner" /> Finding restaurants…</> : "⌕  Find restaurants"}
              </button>
            </form>
          </aside>

          <section className="results-section" aria-label="Restaurant recommendations">
            <div className="results-heading">
              <div>
                <p className="eyebrow">Thoughtfully matched</p>
                <h2>
                  {response?.recommendations.length
                    ? `Recommended in ${location}`
                    : response
                      ? `Restaurants near ${location}`
                      : "Your recommendations"}
                </h2>
              </div>
              <span className="result-count">
                {response
                  ? `${response.recommendations.length} recommendation${response.recommendations.length === 1 ? "" : "s"}`
                  : "Personalized for you"}
              </span>
            </div>

            {requestError && (
              <div className="notice error-notice" role="alert">
                <strong>We couldn’t complete that request</strong>
                <p>{requestError}</p>
                <p>Your selected filters are preserved. Please try again.</p>
              </div>
            )}

            {response?.summary && (
              <div className="notice summary-notice" role="status">
                <strong>✦ &nbsp;Comparison summary</strong>
                <p>{response.summary}</p>
              </div>
            )}

            {response?.fallback_used && (
              <div className="notice warning-notice" role="status">
                <strong>Showing closest matches</strong>
                <p>AI ranking was unavailable, so results are ordered using deterministic preference matching.</p>
              </div>
            )}

            {response && response.relaxed_filters.length > 0 && (
              <div className="notice warning-notice" role="status">
                <strong>Filters slightly relaxed</strong>
                <p>We broadened {response.relaxed_filters.join(", ")} to include more options.</p>
              </div>
            )}

            {response && response.recommendations.length === 0 && (
              <div className="empty-state">
                <span className="empty-icon" aria-hidden="true">⌖</span>
                <h3>No restaurants matched this search</h3>
                <p>Try another location or loosen a filter to see more options.</p>
                {response.suggested_locations.length > 0 && (
                  <div className="suggestions">
                    <span>Try one of these locations:</span>
                    {response.suggested_locations.map((suggestion) => (
                      <button
                        type="button"
                        className="text-button"
                        key={suggestion}
                        onClick={() => setLocation(suggestion)}
                      >
                        {suggestion}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {!response && !requestError && (
              <div className="empty-state">
                <span className="empty-icon" aria-hidden="true">✦</span>
                <h3>Find a table that feels right</h3>
                <p>Choose your preferences and compare grounded restaurant picks with clear details.</p>
              </div>
            )}

            <div className="recommendation-list">
              {response?.recommendations.map((recommendation) => (
                <article className="recommendation-card" key={recommendation.restaurant_id}>
                  <header className="card-header">
                    <div className="card-identity">
                      <span className="rank">{recommendation.rank}</span>
                      <div className="card-name-block">
                        <h3>{recommendation.name}</h3>
                        <div className="tags">
                          {(recommendation.cuisines.length
                            ? recommendation.cuisines
                            : ["Cuisine not listed"]
                          ).map((cuisine) => <span className="tag" key={cuisine}>{cuisine}</span>)}
                        </div>
                      </div>
                    </div>
                    <div className="card-metrics">
                      <span className="rating">
                        {recommendation.rating === null
                          ? "Not rated"
                          : <><span className="star" aria-hidden="true">★</span> {recommendation.rating.toFixed(1)}<span className="rating-suffix"> / 5</span></>}
                      </span>
                      <span className="cost">{formatCost(recommendation.estimated_cost)}</span>
                    </div>
                  </header>
                  <p className="explanation">{recommendation.explanation}</p>
                </article>
              ))}
            </div>
          </section>
        </div>
      </main>
      <footer className="footer">Restaurant Finder · Recommendations grounded in restaurant data</footer>
    </div>
  );
}
