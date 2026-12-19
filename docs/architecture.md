# System Architecture: AI-Powered Restaurant Recommendation System (Zomato Use Case)

This document defines the detailed software architecture for building the project described in [problemStatement.md](file:///c:/Users/Aftab%20Dayer/Documents/Antigravity%20project/problemStatement.md).

---

## 1. Architectural Overview & Design Principles

The system follows a **two-stage hybrid architecture** combining deterministic structured filtering with Large Language Model (LLM) semantic reasoning:

1. **Deterministic Retrieval & Filtering:** Filters the preprocessed Zomato dataset (`ManikaSaini/zomato-restaurant-recommendation`) using hard and soft constraints (`location`, `budget`, `cuisine`, `min_rating`) to produce a compact, grounded candidate set.
2. **LLM Ranking & Explanation:** Passes only the grounded candidate records and the user's qualitative preferences (`additional_preferences`) to an LLM to rank options, justify each pick, and optionally summarize the trade-offs.

### Key Design Goals
- **Groundedness (No Hallucinations):** The LLM only ranks and explains restaurants provided in the filtered candidate context; outputs are validated against candidate IDs/names.
- **Cost & Latency Control:** Pre-filtering bounds prompt size to a top-$K$ candidate set (e.g., 15–30 restaurants), keeping token usage predictable.
- **Graceful Degradation:** If strict filters return too few results, a controlled filter-relaxation strategy or deterministic fallback ranking ensures the user still receives helpful output.
- **Modularity:** Ingestion, filtering, prompt construction, LLM client, and presentation layers are decoupled behind clear data contracts.

---

## 2. High-Level Architecture

```mermaid
flowchart TD
    HF["Hugging Face Dataset (ManikaSaini/zomato-restaurant-recommendation)"] --> Ingest["Data Ingestion & Preprocessing Pipeline"]
    Ingest --> Store["Processed Restaurant Store (Parquet / SQLite / In-Memory Index)"]

    User["User"] --> UI["Presentation Layer (Web UI / CLI)"]
    UI --> API["Application Service / API Layer"]

    API --> Validator["Input Validation & Normalization"]
    Validator --> Filter["Integration Layer: Candidate Filter & Selector"]
    Store --> Filter

    Filter --> PromptBuilder["Integration Layer: Prompt Builder"]
    Validator --> PromptBuilder

    PromptBuilder --> LLM["Recommendation Engine (LLM Client)"]
    LLM --> OutputValidator["Response Parser & Grounding Check"]
    OutputValidator --> API
    API --> UI
```

---

## 3. End-to-End Request Flow

```mermaid
sequenceDiagram
    participant U as User
    participant UI as Presentation Layer
    participant API as Recommendation Service
    participant F as Candidate Filter
    participant P as Prompt Builder
    participant LLM as LLM Engine

    U->>UI: Submit preferences (location, budget, cuisine, min_rating, notes)
    UI->>API: RecommendationRequest
    API->>API: Validate & normalize inputs
    API->>F: Query candidates by location, budget, cuisine, min_rating
    F-->>API: Top-K grounded restaurant records
    API->>P: Build system + user prompt with candidate JSON
    P-->>API: Structured prompt payload
    API->>LLM: Request ranked recommendations (structured JSON output)
    LLM-->>API: Ranked IDs, explanations, optional summary
    API->>API: Verify IDs exist in candidate set & merge metadata
    API-->>UI: RecommendationResponse
    UI-->>U: Render cards (Name, Cuisine, Rating, Cost, AI Explanation)
```

---

## 4. Component Specifications

### 4.1 Data Ingestion & Preprocessing Pipeline
Responsible for offline or startup preparation of the Hugging Face dataset [`ManikaSaini/zomato-restaurant-recommendation`](https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation).

- **Loader:** Fetches dataset splits via Hugging Face `datasets` library (or cached local snapshot).
- **Field Extraction & Normalization:**
  - `restaurant_id`: Deterministic unique ID generated during ingestion.
  - `name`: Trimmed display name.
  - `location`: Normalized city/locality string (lowercased index key + display label).
  - `cuisines`: Parsed list of normalized cuisine tags (e.g., `["Italian", "Continental"]`).
  - `estimated_cost`: Parsed numeric cost (e.g., cost for two) extracted from string/currency formats.
  - `budget_tier`: Derived categorical bucket (`low`, `medium`, `high`) computed from configurable cost thresholds or dataset quantiles so it aligns with user budget selection.
  - `rating`: Parsed float on a 0.0–5.0 scale (handling missing/non-numeric markers like `"NEW"` or `"-"` cleanly).
  - `metadata`: Additional descriptive fields from the dataset (e.g., dining type, reviews/highlights, online order/table booking flags) preserved for qualitative LLM reasoning.
- **Deduplication & Storage:** Deduplicates entries sharing the same name and locality, then writes to a fast local store (e.g., Parquet, SQLite, or preloaded DataFrame/index) to avoid re-downloading on every request.

### 4.2 User Input & Validation Layer
Captures and normalizes user preferences before querying:

| Field | Type | Required | Description / Example |
| :--- | :--- | :--- | :--- |
| `location` | `string` | Yes (or optional global) | Target city or neighborhood (e.g., `"Bangalore"`, `"Delhi"`) |
| `budget` | `enum` | Optional | One of `"low"`, `"medium"`, `"high"` |
| `cuisine` | `list[string]` / `string` | Optional | One or more cuisines (e.g., `["Italian", "Chinese"]`) |
| `min_rating` | `float` | Optional | Minimum rating threshold (e.g., `4.0`, bounded `0.0`–`5.0`) |
| `additional_preferences` | `string` | Optional | Free-text context (e.g., `"family-friendly, quick service"`) |
| `top_n` | `int` | Optional | Number of final recommendations to return (default e.g., `5`) |

### 4.3 Integration Layer (Filtering & Prompt Construction)

#### A. Candidate Filtering & Selection
1. **Strict Filter Pass:** Filters the dataset by `location`, `budget_tier`, `cuisine` intersection, and `rating >= min_rating`.
2. **Relaxation Strategy (Low-Result Fallback):** If strict filtering returns fewer than `top_n` candidates:
   - Step 1: Relax `budget_tier` to adjacent tier(s).
   - Step 2: Slightly relax `min_rating` (e.g., `-0.3`).
   - Step 3: Broaden `location` match (sub-area to city) or `cuisine` match, annotating which constraints were relaxed so the LLM can mention any trade-offs honestly.
3. **Pre-Ranking Cap (Top-$K$):** Sorts filtered records by a lightweight heuristic (e.g., rating + cuisine match count) and selects the top $K$ (e.g., 20–25) records to keep the LLM context focused and within token limits.

#### B. Prompt Builder
Constructs a two-part prompt:
- **System Instructions:**
  - Role definition (restaurant recommendation assistant).
  - Strict grounding rule: recommend *only* from the provided candidate list using exact `restaurant_id`s.
  - Ranking criteria: balance structured match (rating, cost, cuisine) with `additional_preferences`.
  - Output schema enforcement (structured JSON).
- **User Context:**
  - Normalized user preferences + any relaxed-constraint notes.
  - Compact serialized list of the top-$K$ candidates (`restaurant_id`, `name`, `location`, `cuisines`, `estimated_cost`, `budget_tier`, `rating`, and descriptive attributes).

### 4.4 Recommendation Engine (LLM Layer)
- **Model Abstraction:** Provider-agnostic LLM client interface (`generate_recommendations(prompt) -> RawLLMResponse`) supporting structured JSON output / schema mode.
- **Core Responsibilities:**
  - **Rank** candidate restaurants from best to worst fit.
  - **Explain** concisely why each selected restaurant fits the user's preferences (referencing concrete attributes such as cuisine, price, rating, and qualitative cues like family-friendly ambiance or quick service).
  - **Summarize** (optional) overall choices (e.g., highlighting best value, highest rated, or closest match).
- **Grounding & Validation:**
  - Parses LLM JSON output against a strict schema.
  - Verifies every returned `restaurant_id` exists in the candidate subset passed to the LLM; drops or repairs invalid references.
  - Enriches the final items with authoritative `name`, `cuisines`, `rating`, and `estimated_cost` directly from the dataset rather than trusting LLM-reproduced numbers.

### 4.5 Output Display Layer
Renders the final `RecommendationResponse` in a clear, scannable layout:
- **Optional Summary Banner:** High-level comparison of the top recommendations.
- **Recommendation Cards (Ordered by Rank):**
  - **Restaurant Name**
  - **Cuisine**
  - **Rating**
  - **Estimated Cost**
  - **AI-Generated Explanation**
- **Transparency Indicators:** Notice if any user filter was relaxed due to sparse matches, or a friendly empty-state message if no restaurants match the location.

---

## 5. Data Contracts (Schemas)

### `NormalizedRestaurant` (Internal Store)
```json
{
  "restaurant_id": "rest_00142",
  "name": "Truffles",
  "location": "Koramangala, Bangalore",
  "city": "Bangalore",
  "cuisines": ["American", "Burger", "Cafe"],
  "estimated_cost": 900,
  "budget_tier": "medium",
  "rating": 4.6,
  "highlights": ["casual dining", "quick bites"]
}
```

### `RecommendationRequest` (Input)
```json
{
  "location": "Bangalore",
  "budget": "medium",
  "cuisine": ["Italian"],
  "min_rating": 4.0,
  "additional_preferences": "family-friendly, quick service",
  "top_n": 5
}
```

### `RecommendationResponse` (Output)
```json
{
  "summary": "Top Italian-friendly spots in Bangalore within a medium budget, prioritizing high ratings and casual family seating.",
  "relaxed_filters": [],
  "recommendations": [
    {
      "rank": 1,
      "restaurant_id": "rest_00518",
      "name": "Example Bistro",
      "cuisines": ["Italian", "Pizza"],
      "rating": 4.5,
      "estimated_cost": 1000,
      "explanation": "Strong 4.5 rating with authentic Italian options at ₹1,000 for two, well-suited for a quick, family-friendly meal."
    }
  ]
}
```

---

## 6. Proposed Repository Blueprint

> **Note:** This is a target directory structure for implementing the system; no application source files exist in the repository yet.

```text
.
├── docs/
│   └── problemstatement.txt
├── problemStatement.md
├── architecture.md
├── data/
│   ├── raw/                     # Cached Hugging Face dataset download
│   └── processed/               # Cleaned, normalized restaurant store (Parquet/SQLite)
├── src/
│   ├── config.py                # Env vars, budget thresholds, top-K/top-N settings
│   ├── ingestion/
│   │   ├── loader.py            # Hugging Face dataset download/load
│   │   └── preprocessor.py      # Parsing, cleaning, budget bucketing, deduplication
│   ├── domain/
│   │   └── models.py            # Data models (UserPreferences, Restaurant, Recommendation)
│   ├── integration/
│   │   ├── filter_engine.py     # Filtering, relaxation fallback, top-K selection
│   │   └── prompt_builder.py    # System & user prompt templates + candidate serialization
│   ├── engine/
│   │   ├── llm_client.py        # Provider wrapper with retries & timeouts
│   │   └── recommender.py       # Orchestrates LLM call, schema parsing, grounding check
│   ├── api/
│   │   └── service.py           # Application entry point / REST endpoints
│   └── ui/
│       └── app.py               # Frontend UI (e.g., Streamlit / FastAPI + web UI)
└── tests/
    ├── test_preprocessor.py
    ├── test_filter_engine.py
    ├── test_prompt_builder.py
    └── test_recommender.py
```

---

## 7. Error Handling, Edge Cases & Guardrails

- **Dirty or Missing Dataset Values:** Ratings like `"NEW"`, `"-"`, or `NaN` and formatted cost strings (e.g., `"1,200"`) are sanitized during ingestion; records missing essential fields (such as name) are dropped or quarantined.
- **Zero Matches for Location:** Return a clear response explaining no restaurants were found for the requested location and suggest available locations from the dataset.
- **LLM Failures (Timeouts / Rate Limits / Malformed JSON):**
  - Apply bounded exponential backoff retries for transient API errors.
  - If the LLM fails or returns unparseable output after retries, fall back to returning the top-$N$ deterministically sorted candidates with a template-based explanation so the user experience never breaks completely.
- **Hallucination Prevention:** Authoritative fields (`name`, `cuisines`, `rating`, `estimated_cost`) are always hydrated from the local dataset store via `restaurant_id`, never copied blindly from LLM text.

---

## 8. Configuration, Observability & Testing Strategy

### Configuration
- `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` (via environment variables, never hardcoded)
- `DATASET_NAME` (`ManikaSaini/zomato-restaurant-recommendation`) and `PROCESSED_DATA_PATH`
- `BUDGET_THRESHOLDS` (configurable cutoffs for `low`, `medium`, `high`)
- `CANDIDATE_POOL_SIZE` ($K$) and `DEFAULT_TOP_N` ($N$)

### Observability
- Log structured request metrics: filter hit count, whether constraint relaxation triggered, candidate count $K$, LLM token usage, and end-to-end latency.
- Avoid logging sensitive credentials or unnecessary PII.

### Testing Strategy
- **Unit Tests:** Cost/rating parsing, budget bucketing, strict + relaxed filtering, prompt serialization, and grounding validation.
- **Contract / Integration Tests:** Mocked LLM responses verifying schema parsing, invalid-ID rejection, and fallback behavior on malformed JSON or timeouts.
- **Quality Evaluation:** Golden test set of diverse preference queries (e.g., `"Delhi + low budget + North Indian + quick service"`) to evaluate ranking relevance and explanation clarity.
