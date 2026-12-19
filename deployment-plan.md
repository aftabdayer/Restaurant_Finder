# Deployment Plan

This plan deploys the FastAPI backend to Render's Free web-service tier and the
browser frontend to Vercel. Both providers offer a no-cost tier suitable for a
hobby/demo deployment, subject to their current limits and terms.

## Current state and deployment blockers

- The backend is FastAPI at `src.api.service:app`, with `/health`, `/filters`,
  and `/recommendations` endpoints.
- The original interface at `src/ui/app.py` remains a Streamlit application for
  local use. The Vercel-compatible React/Vite frontend is in `frontend/` and
  calls the API.
- The processed Parquet dataset is not committed. `render.yaml` runs ingestion
  during each backend build so the deployed service image includes the dataset.
- The API reads an exact CORS allowlist from `CORS_ORIGINS`. Configure the
  production Vercel origin (and only intentional preview origins) on Render.

## Target architecture

```text
Browser
  └── Vercel frontend (React/Vite)
        └── HTTPS requests to Render Free web service
              └── FastAPI service + build-generated dataset
                    └── Groq or Gemini API (server-side secret)
```

## Render Free tier notes

Render Free is intended for hobby projects, not production workloads. Free web
services have limited memory and monthly instance-hours, spin down after
inactivity, and may take around a minute to wake. The filesystem is ephemeral:
do not rely on runtime-written data surviving a restart or deploy. Free
services can also be suspended if usage exceeds provider limits. Check current
Render documentation before deploying because limits may change.

The dataset is downloaded and preprocessed during the build, then included in
the built artifact. The Hugging Face cache goes under `/tmp` and is not needed
at runtime. Each build therefore requires enough time and memory to fetch and
process the dataset.

## Phase 1: Prepare the application

1. The React/Vite app under `frontend/` is the browser application; the
   Streamlit UI remains available for local use.
2. Set frontend `VITE_API_BASE_URL` to the deployed API origin. The frontend
   uses `GET /filters` and `POST /recommendations`.
3. Configure backend `CORS_ORIGINS` with explicit frontend origins. The API
   rejects wildcards and URL paths.
4. Run the tests and verify `/health`, `/filters`, and a mocked
   `/recommendations` request locally before deploying.

## Phase 2: Deploy the backend to Render

1. Push the project to GitHub and select **New + > Blueprint** in Render.
2. Connect `aftabdayer/Restaurant_Finder`; Render reads root `render.yaml`.
3. The root `.python-version` pins the service to the Python 3.11 series, which
   satisfies the project's `pyproject.toml` requirement. Confirm the service
   plan is `free`, then create it. The Blueprint installs dependencies,
   generates the dataset, starts Uvicorn on `$PORT`, and sets `/health` as its
   health check.
4. In the Render service's Environment page, set:

   ```text
   GROQ_API_KEY=<your secret key>
   CORS_ORIGINS=https://<your-vercel-production-domain>
   ```

   Keep the LLM key server-side. Add only exact trusted preview origins to
   `CORS_ORIGINS`, comma-separated; do not use wildcards.
5. Review the build log for successful dataset ingestion. Verify
   `GET /health` returns `200`, `status: "ok"`, and a positive
   `restaurant_count`.
6. Smoke-test `GET /filters` and a valid `POST /recommendations` using the
   Render HTTPS domain. Confirm invalid input returns a validation error.

The Blueprint defaults to Groq with `llama-3.1-8b-instant`. For Gemini, change
`LLM_PROVIDER` and `LLM_MODEL` in Render and provide `GEMINI_API_KEY` instead.
Use only the secret for the selected provider.

There is no persistent disk on the free service. The processed dataset is
regenerated on every build. Failed ingestion should fail deployment; inspect
the Render build logs and resolve the issue before retrying. Do not run
ingestion at every app start.

## Phase 3: Deploy the frontend to Vercel

1. Import the GitHub repository and set Vercel **Root Directory** to `frontend`.
2. Use the Vite preset, `npm run build` as the build command, and `dist` as the
   output directory.
3. Set this variable for Preview and Production:

   ```text
   VITE_API_BASE_URL=https://<your-render-service>.onrender.com
   ```

   Use the Render HTTPS origin without a trailing slash. This is public API
   configuration, not a secret.
4. Deploy a Preview and verify filter loading and recommendation submission.
   If the browser reports CORS errors, add that exact origin in Render and
   redeploy the backend.
5. Add the production domain in Vercel, configure DNS, and update Render's
   `CORS_ORIGINS` to that exact origin.

## Phase 4: Production readiness

- Expect cold starts after inactivity and explain the delay to demo users.
- Check Render build/deploy health and Vercel deployment status after releases.
- Test successful recommendations and the LLM failure fallback.
- Review logs for startup errors, missing data, provider rate limits, and
  latency. Do not log credentials or client secrets.
- Monitor the LLM provider's free quota and current platform usage limits; free
  hosting does not make third-party model API usage free.
- Keep the last known-good source revision available for redeploy. Rebuilds
  regenerate the dataset.
- Treat this as a hobby/demo deployment. Use another plan/host if persistent
  storage, reliable uptime, or production support is needed.

## Release checklist

- [ ] Render Blueprint creates a Free backend from `render.yaml`.
- [ ] Render build installs dependencies and successfully generates the dataset.
- [ ] `GROQ_API_KEY` is configured only as a Render secret.
- [ ] `CORS_ORIGINS` contains only the intended Vercel origin(s).
- [ ] Render `/health` reports a loaded dataset and `/filters` returns data.
- [ ] Vercel uses `frontend/` and has the Render URL in `VITE_API_BASE_URL`.
- [ ] A Vercel Preview can submit a recommendation without CORS errors.
- [ ] Cold starts, ephemeral storage, quotas, and demo-only limitations are
  understood.

## Platform references

- [Render: Free](https://render.com/docs/free)
- [Render: Web services](https://render.com/docs/web-services)
- [Render: Blueprint specification](https://render.com/docs/blueprint-spec)
- [Render: Health checks](https://render.com/docs/health-checks)
- [Vercel: Deploying Git repositories](https://vercel.com/docs/deployments/git)
- [Vercel: Environment variables](https://vercel.com/docs/environment-variables)
