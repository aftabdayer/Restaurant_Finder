# Phase-Wise Implementation Plan: AI-Powered Restaurant Recommendation System

This implementation plan breaks down the architecture in [architecture.md](file:///c:/Users/Aftab%20Dayer/Documents/Antigravity%20project/architecture.md) and requirements in [problemStatement.md](file:///c:/Users/Aftab%20Dayer/Documents/Antigravity%20project/problemStatement.md) into incremental, verifiable phases.

---

## Phase Roadmap

```mermaid
flowchart LR
    P0["Phase 0: Setup & Domain Models"] --> P1["Phase 1: Data Ingestion & Preprocessing"]
    P1 --> P2["Phase 2: Filtering & Prompt Builder"]
    P2 --> P3["Phase 3: LLM Engine & Guardrails"]
    P3 --> P4["Phase 4: Service / API Layer"]
    P4 --> P5["Phase 5: User Interface"]
    P5 --> P6["Phase 6: E2E Evaluation & Polish"]
```

| Phase | Focus Area | Primary Output | Verification Gate |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Project scaffolding, config, schemas | `src/config.py`, `src/domain/models.py` | Schema & config validation pass |
| **Phase 1** | Hugging Face ingestion & data cleaning | `src/ingestion/*`, `data/processed/` | `tests/test_preprocessor.py` passes |
| **Phase 2** | Candidate filter, fallback & prompt builder | `src/integration/*` | `tests/test_filter_engine.py`, `test_prompt_builder.py` pass |
| **Phase 3** | LLM client, ranking, grounding & fallback | `src/engine/*` | `tests/test_recommender.py` passes (mocked + live smoke) |
| **Phase 4** | Application service & observability | `src/api/service.py` | API contract & validation tests pass |
| **Phase 5** | Interactive UI & output cards | `src/ui/app.py` | Full UI-to-API flow verified |
| **Phase 6** | Golden query evaluation & documentation | Evaluation report, `README.md` | Golden queries pass quality & latency checks |

---

## Phase 0: Project Setup & Domain Foundation

**Goal:** Establish repository structure, dependency management, environment configuration, and shared data contracts before writing pipeline code.

### Tasks
1. **Repository & Dependency Setup:**
   - Initialize Python project configuration (`pyproject.toml` or `requirements.txt`) with core dependencies: Hugging Face `datasets`, `pandas`/`pyarrow` (or `sqlite3`), `pydantic`, `pytest`, LLM client SDK, API framework, and UI framework.
   - Add `.gitignore` (excluding `.env`, `data/raw/`, `data/processed/`, caches) and `.env.example` documenting `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `DATASET_NAME`, and `PROCESSED_DATA_PATH`.
2. **Configuration Module (`src/config.py`):**
   - Load environment variables and define defaults for `BUDGET_THRESHOLDS` (`low`, `medium`, `high`), `CANDIDATE_POOL_SIZE` ($K$, e.g., `25`), and `DEFAULT_TOP_N` ($N$, e.g., `5`).
3. **Domain Contracts (`src/domain/models.py`):**
   - Define `NormalizedRestaurant`, `RecommendationRequest`, `RecommendationItem`, and `RecommendationResponse` matching the schemas in [architecture.md](file:///c:/Users/Aftab%20Dayer/Documents/Antigravity%20project/architecture.md).
   - Enforce input bounds (`min_rating` in `0.0`–`5.0`, `budget` enum `low`/`medium`/`high`, positive `top_n`).

### Exit Criteria
- Dependencies install cleanly and `pytest` runs.
- `NormalizedRestaurant`, `RecommendationRequest`, and `RecommendationResponse` validate sample payloads and reject malformed inputs.

---

## Phase 1: Data Ingestion & Preprocessing Pipeline

**Goal:** Load `ManikaSaini/zomato-restaurant-recommendation` from Hugging Face, profile its raw schema, clean dirty fields, and persist a fast local store.

### Tasks
1. **Dataset Loader (`src/ingestion/loader.py`):**
   - Download and cache the dataset from Hugging Face (`ManikaSaini/zomato-restaurant-recommendation`) into `data/raw/`.
   - Profile raw column names, null rates, rating formats, and cost distributions to verify exact field mappings before finalizing parser rules.
2. **Preprocessor (`src/ingestion/preprocessor.py`):**
   - Normalize `name`, `location`, `city`, and parse `cuisines` into cleaned tag lists.
   - Parse `estimated_cost` from formatted strings (e.g., stripping currency symbols/commas) into integers/floats.
   - Parse `rating` into `0.0`–`5.0` floats, handling markers such as `"NEW"`, `"-"`, or missing values safely.
   - Compute `budget_tier` (`low`, `medium`, `high`) using calibrated thresholds from `src/config.py`.
   - Preserve descriptive metadata (`highlights`) for downstream LLM qualitative reasoning.
   - Deduplicate entries by normalized `(name, location)`, assign deterministic `restaurant_id` values, and export to `data/processed/` (Parquet or SQLite).
3. **Unit Tests (`tests/test_preprocessor.py`):**
   - Test parsing of dirty ratings (`"NEW"`, `"-"`, `"4.2/5"`), formatted costs (`"1,200"`), multi-cuisine strings, missing names, and deduplication.

### Exit Criteria
- Running the ingestion script builds `data/processed/` reproducibly without errors.
- All unit tests in `tests/test_preprocessor.py` pass.

---

## Phase 2: Integration Layer — Filtering & Prompt Construction

**Goal:** Deterministically select a compact, grounded candidate set from user preferences and serialize it into a structured LLM prompt.

### Tasks
1. **Candidate Filter Engine (`src/integration/filter_engine.py`):**
   - Load the processed restaurant store and build fast lookup helpers (including available cities/locations and cuisines).
   - Implement strict filtering on `location`, `budget_tier`, `cuisine` intersection, and `rating >= min_rating`.
   - Implement progressive relaxation fallback when strict results `< top_n`:
     1. Relax `budget_tier` to adjacent tier(s).
     2. Slightly relax `min_rating` (e.g., `-0.3`).
     3. Broaden `location` (sub-area to city) or `cuisine`, recording each relaxation in `relaxed_filters`.
   - Apply heuristic pre-ranking (rating + cuisine match count) and cap output to top-$K$ (`CANDIDATE_POOL_SIZE`).
2. **Prompt Builder (`src/integration/prompt_builder.py`):**
   - Build system instructions enforcing strict grounding to provided `restaurant_id` values, ranking criteria balancing structured and qualitative (`additional_preferences`) fit, and structured JSON output.
   - Build compact user context containing normalized preferences, `relaxed_filters` notes (if any), and the serialized top-$K$ candidates.
3. **Unit Tests (`tests/test_filter_engine.py`, `tests/test_prompt_builder.py`):**
   - Verify strict filter accuracy, ordered relaxation behavior, top-$K$ truncation, zero-match location handling, and prompt payload completeness/size bounds.

### Exit Criteria
- Filter engine handles exact matches, sparse matches (with relaxation metadata), and zero-match locations deterministically.
- Prompt builder generates compact, schema-compliant prompts within target token budgets.

---

## Phase 3: LLM Recommendation Engine & Guardrails

**Goal:** Integrate Groq as the live LLM provider to rank candidates, generate tailored explanations and summaries, and enforce strict grounding and fallback safety.

### Tasks
1. **LLM Client Wrapper (`src/engine/llm_client.py`):**
   - Use the Groq Python SDK (`groq>=0.11.0`) behind the provider-agnostic interface (`generate_recommendations(prompt) -> RawLLMResponse`).
   - Configure Groq with `LLM_PROVIDER=groq`, `GROQ_API_KEY` (or the shared `LLM_API_KEY` fallback), and `LLM_MODEL` set to a Groq chat model available to the account, such as `llama-3.1-8b-instant`.
   - Call the Groq chat completions API with the system and user prompts and `response_format={"type": "json_object"}`.
   - Enable request timeouts, normalize Groq token usage telemetry, and apply bounded exponential backoff retries for transient failures/rate limits.
   - Keep Gemini support optional behind `LLM_PROVIDER=gemini`; Groq is the primary live-provider setup for this phase.
2. **Recommendation Orchestrator (`src/engine/recommender.py`):**
   - Wire `filter_engine` -> `prompt_builder` -> `llm_client`.
   - Parse and validate LLM JSON against expected structure.
   - **Grounding Check:** Verify every returned `restaurant_id` exists in the candidate pool sent to the LLM; discard unknown IDs.
   - **Authoritative Hydration:** Populate `name`, `cuisines`, `rating`, and `estimated_cost` from the local candidate records rather than trusting LLM-copied numbers.
   - **Deterministic Fallback:** If the LLM errors out after retries or returns unusable JSON, return the top-$N$ heuristically sorted candidates with template-generated explanations.
3. **Contract & Integration Tests (`tests/test_recommender.py`):**
   - Use mocked LLM responses to test valid ranked output, hallucinated-ID rejection, malformed JSON recovery, and API timeout fallback.
   - Mock Groq chat-completion responses to verify model selection, JSON response mode, prompt roles, and token telemetry mapping.
   - Run an optional live Groq API smoke test (behind `RUN_LIVE_LLM_TESTS=1`) with valid `GROQ_API_KEY` credentials to confirm real-model schema adherence.
   - Unit and CI runs must remain offline-safe and use mocks unless a live Groq smoke test is explicitly enabled.

### Exit Criteria
- `recommender` never emits ungrounded restaurants or broken schemas, even under mocked LLM failures.
- `tests/test_recommender.py` passes completely.

---

## Phase 4: Application Service & Observability Layer

**Goal:** Expose the recommendation workflow through a clean service/API boundary with validation and operational telemetry.

### Tasks
1. **Service / API Endpoints (`src/api/service.py`):**
   - Expose recommendation endpoint accepting `RecommendationRequest` and returning `RecommendationResponse`.
   - Expose metadata endpoints (e.g., `/health`, `/filters`) returning available locations/cities and cuisines from the processed dataset for UI autocomplete/dropdowns.
   - Handle zero-match location cases cleanly with helpful suggestions.
2. **Structured Logging & Metrics:**
   - Log per-request metrics: candidate pool count, `relaxed_filters`, final recommendation count, LLM token usage, fallback activation flag, and end-to-end latency.
   - Ensure API keys and sensitive configuration are excluded from logs.
3. **API Tests:**
   - Test valid recommendation requests, Pydantic validation errors (e.g., out-of-range rating, invalid budget tier), and empty-location responses.

### Exit Criteria
- Service endpoints start cleanly, serve metadata from `data/processed/`, and return validated `RecommendationResponse` payloads.

---

## Phase 5: Output Display & User Interface

**Goal:** Build a clear, user-friendly interface for entering preferences and viewing ranked AI recommendations.

### Tasks
1. **Interactive UI (`src/ui/app.py`):**
   - Input controls for:
     - **Location** (searchable dropdown / text input backed by dataset locations)
     - **Budget** (`low`, `medium`, `high`)
     - **Cuisine** (multi-select or text input)
     - **Minimum Rating** (slider `0.0`–`5.0`)
     - **Additional Preferences** (free-text field, e.g., `"family-friendly, quick service"`)
   - Output view rendering:
     - Optional AI comparison summary banner
     - Transparency notice when `relaxed_filters` is non-empty, or friendly empty-state message when no matches exist
     - Ordered recommendation cards displaying **Restaurant Name**, **Cuisine**, **Rating**, **Estimated Cost**, and **AI-Generated Explanation**
2. **UI-to-Service Integration:**
   - Connect UI submissions to `src/api/service.py` (or direct service layer) with loading states and graceful error banners.

### Exit Criteria
- A user can submit preferences end-to-end and inspect ranked restaurant cards containing all five required output fields from [problemStatement.md](file:///c:/Users/Aftab%20Dayer/Documents/Antigravity%20project/problemStatement.md).

---

## Phase 6: End-to-End Evaluation, Hardening & Documentation

**Goal:** Validate recommendation quality across realistic scenarios, tune thresholds/prompts, and finalize project documentation.

### Tasks
1. **Golden Evaluation Suite:**
   - Curate 10–15 representative test queries covering common and edge-case scenarios (e.g., `"Delhi + low + North Indian + quick service"`, `"Bangalore + medium + Italian + 4.0+ + family-friendly"`, rare cuisine + strict rating).
   - Inspect ranking relevance, explanation accuracy against dataset attributes, prompt token footprint, and response latency.
2. **Calibration & Hardening:**
   - Refine `BUDGET_THRESHOLDS` based on observed dataset cost percentiles if needed.
   - Tune prompt wording to keep explanations concise, specific, and non-repetitive.
3. **Documentation (`README.md`):**
   - Document setup steps, environment variables, data ingestion command, how to run tests, and how to launch the API/UI.

### Exit Criteria
- Full test suite passes (`tests/`).
- Golden query evaluation confirms grounded, relevant recommendations within acceptable latency.
- Repository is documented and reproducible from a clean setup.

---

## Key Risks & Mitigation Plan

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Unexpected column names or dirty values in Hugging Face dataset** | Ingestion failures or poor filtering | Profile raw dataset schema at the start of Phase 1 and cover edge cases in `test_preprocessor.py`. |
| **Budget tier mismatch with local Zomato price ranges** | `low`/`medium`/`high` filters return skewed or empty results | Derive initial `BUDGET_THRESHOLDS` from dataset cost quantiles during Phase 1 profiling. |
| **LLM hallucinates restaurants or alters costs/ratings** | Inaccurate user-facing recommendations | Enforce `restaurant_id`-only selection and hydrate display metadata strictly from the local store in Phase 3. |
| **LLM rate limits, timeouts, or invalid JSON** | Request failures in UI | Use retries with exponential backoff, structured output mode, and deterministic heuristic fallback. |
