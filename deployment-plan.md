# Deployment Plan

This plan deploys the FastAPI backend to Railway and a browser frontend to Vercel.
It reflects the current repository state and calls out the work required before
the two-host setup can go live.

## Current state and deployment blockers

- The backend is FastAPI at `src.api.service:app`, with `/health`, `/filters`,
  and `/recommendations` endpoints.
- The original interface at `src/ui/app.py` remains a Streamlit application for
  local use. A Vercel-compatible React/Vite frontend is implemented in `frontend/`.
  It calls the Railway API for filter metadata and recommendations; it does not
  bundle backend Python code.
- The processed Parquet dataset is not present in the repository. It is
  gitignored, and the API returns `503` from `/health` until a non-empty dataset
  is available.
- The API reads an exact CORS allowlist from `CORS_ORIGINS`. Configure the
  production Vercel origin (and any intentional preview origins) on Railway.

## Target architecture

```text
Browser
  └── Vercel frontend (React/Vite)
        └── HTTPS requests to Railway
              └── FastAPI service
                    ├── Processed Parquet dataset on a Railway Volume
                    └── Groq or Gemini API (using a server-side secret)
```

## Phase 1: Prepare the application

1. The React/Vite web app is under `frontend/` and reuses the Streamlit UI's
   features and design assets under `stitch_dark_restaurant_discovery_ui/`.
   The static design mockup itself is not the API-integrated application.
2. Configure `VITE_API_BASE_URL` for the frontend. It is used for:
   - `GET /filters` to populate location and cuisine controls.
   - `POST /recommendations` to submit preferences and render results.
3. Configure the backend `CORS_ORIGINS` variable with explicit origins. The API
   rejects wildcards and URL paths; do not allow arbitrary origins in
   production.
4. Confirm the request and response shapes against the Pydantic models in
   `src/domain/models.py`; surface API errors in the frontend and provide
   loading and empty-result states.
5. Run the existing test suite and verify `/health`, `/filters`, and a mocked
   `/recommendations` request locally before deploying.

## Phase 2: Deploy the backend to Railway

### Create the service

1. Create a Railway project and connect the repository.
2. Create a service from the repository root (the directory containing
   `pyproject.toml`).
3. Use Python 3.11 or newer, as required by `pyproject.toml`.
4. Install the project dependencies:

   ```sh
   pip install .
   ```

5. Set the start command to bind Uvicorn to Railway's assigned port:

   ```sh
   uvicorn src.api.service:app --host 0.0.0.0 --port ${PORT}
   ```

   Configure Railway's health check path as `/health`. The health check should
   become healthy only after the dataset has been initialized.

### Configure the dataset

The dataset is not committed to source control. Use a Railway Volume mounted at
`/data` so the processed file and Hugging Face raw cache persist across
restarts. Set:

```text
RAW_DATA_DIR=/data/raw
PROCESSED_DATA_PATH=/data/restaurants.parquet
```

Run ingestion once after the volume and variables are configured:

```sh
python -m src.ingestion.preprocessor
```

This downloads the configured Hugging Face dataset, caches its raw Parquet
snapshot, and writes the processed Parquet file. Confirm the file exists on the
volume and that `GET /health` returns `200`, `status: "ok"`, and a positive
`restaurant_count` before connecting the frontend. Re-run ingestion deliberately
when refreshing the dataset; do not make a full Hugging Face download part of
every application start.

### Configure secrets and runtime settings

Add these in Railway's service Variables UI. Never commit real values to
`.env`, source control, or frontend variables.

```text
LLM_PROVIDER=groq
LLM_MODEL=llama-3.1-8b-instant
GROQ_API_KEY=<secret>
DATASET_NAME=ManikaSaini/zomato-restaurant-recommendation
RAW_DATA_DIR=/data/raw
PROCESSED_DATA_PATH=/data/restaurants.parquet
CANDIDATE_POOL_SIZE=25
DEFAULT_TOP_N=5
BUDGET_LOW_MAX=500
BUDGET_MEDIUM_MAX=1200
CORS_ORIGINS=https://<your-vercel-production-domain>
```

`GEMINI_API_KEY` can be used instead when `LLM_PROVIDER=gemini` and the selected
model is supported by the configured Gemini account. `LLM_API_KEY` is also
supported as a shared key, but use only the key corresponding to the chosen
provider. Keep all provider keys on Railway; the browser frontend must never
receive them.

### Backend smoke checks

After deployment, use the Railway public HTTPS domain to verify:

- `GET /health` returns `200` and confirms the dataset is loaded.
- `GET /filters` returns non-empty metadata.
- A valid `POST /recommendations` returns a response matching the expected
  schema.
- An invalid request returns a validation error, and an unknown location
  returns a successful empty-result response with suggestions.
- Railway logs show no exposed credentials and no repeated data downloads.

## Phase 3: Deploy the frontend to Vercel

1. Import the repository into Vercel and set the Vercel Root Directory to
   `frontend`.
2. Select Vite as the framework preset. Use `npm run build` as the build
   command and `dist` as the output directory.
3. Set the frontend environment variable for each Vercel environment:

   ```text
   VITE_API_BASE_URL=https://<railway-service-domain>
   ```

   Use the Railway HTTPS domain without a trailing slash. This value is an API
   address, not a secret.
4. Deploy a preview and verify that the browser can load `/filters` and submit
   a recommendation request to Railway. If the browser reports a CORS error,
   correct the backend origin allowlist; do not work around it by permitting
   every origin.
5. Add the production domain in Vercel and configure DNS as instructed by
   Vercel. Set `CORS_ORIGINS` on Railway to that exact HTTPS origin (and any
   explicitly trusted preview origins), then redeploy the backend if necessary.
6. Promote the verified frontend deployment to production.

## Phase 4: Production readiness

- Check the Railway health status and Vercel deployment status after every
  release.
- Confirm HTTPS works end to end and that only intended frontend origins can
  call the API from browsers.
- Test both successful recommendations and LLM failure fallback behavior.
- Review logs for startup errors, missing dataset paths, rate limits, and
  elevated latency. Keep credentials and user free-text out of client-visible
  logs.
- Set up provider usage limits/alerts and review Railway and Vercel usage and
  billing.
- Keep a known-good deployment available for rollback. If a release fails,
  roll back the affected Railway service or Vercel deployment independently,
  then verify the health check and end-to-end request again.
- Document how to rotate LLM keys and refresh the dataset. For dataset refresh,
  retain the last known-good Parquet file until the replacement has been
  validated.

## Release checklist

- [ ] A Vercel-supported frontend is implemented and calls the API.
- [ ] Backend CORS is restricted to the intended Vercel origin(s).
- [ ] Railway builds from the repository root and binds to `${PORT}`.
- [ ] Railway has persistent storage mounted at `/data`.
- [ ] The processed dataset is generated and persists on the Railway Volume.
- [ ] Required LLM and dataset variables are configured only on Railway.
- [ ] Railway `/health` reports a loaded dataset and `/filters` returns data.
- [ ] Vercel preview can make a recommendation request without CORS errors.
- [ ] Production domains, health checks, and rollback path are verified.

## Platform references

- [Railway: Deployments](https://docs.railway.com/guides/deployments)
- [Railway: Volumes](https://docs.railway.com/guides/volumes)
- [Railway: Variables](https://docs.railway.com/guides/variables)
- [Vercel: Deploying Git repositories](https://vercel.com/docs/deployments/git)
- [Vercel: Environment variables](https://vercel.com/docs/environment-variables)
