# Zomato AI Restaurant Recommender

Restaurant recommendations combine deterministic filtering over a local restaurant
dataset with LLM ranking and explanations.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `.env` to a valid Groq API key. The shared `LLM_API_KEY`
setting can be used instead.

## Prepare data

From the project root, download and preprocess the configured Hugging Face dataset:

```powershell
python -m src.ingestion.preprocessor
```

The processed Parquet file is written to `PROCESSED_DATA_PATH` (defaults to
`data/processed/restaurants.parquet`).
Set `RAW_DATA_DIR` and `PROCESSED_DATA_PATH` in `.env` to writable paths if your
workspace does not allow generated data files; absolute Windows paths are supported.

## Run

Launch the Streamlit interface:

```powershell
python -m streamlit run src/ui/app.py
```

Run the API instead:

```powershell
python -m uvicorn src.api.service:app --reload
```

Run the Vercel-compatible frontend locally in a second terminal:

```powershell
Set-Location frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Set `VITE_API_BASE_URL` in `frontend/.env.local` to the API origin. Set
the backend's `CORS_ORIGINS` to a comma-separated list of exact frontend origins
(for local development, `http://localhost:5173`). See
[deployment-plan.md](deployment-plan.md) for the Render Free and Vercel setup.

Run tests:

```powershell
python -m pytest
```
