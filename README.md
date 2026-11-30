# Atelier — AI-assisted interior design platform

Phase 1 of the product described in `Interior_Design_AI_PRD_EN.md`: studios, client entry
(studio link, personal invite, guest trial), a guided room wizard, a 2D floor-plan editor,
immutable plan versions, and tenant isolation.

```
frontend/   Static HTML/CSS/ES modules, no build step. UI follows the Stitch "Architectural Atelier" design system.
            vendor/ holds the official supabase-js browser build (from npm), so no third-party script loads at runtime.
backend/    FastAPI API (Python 3.13, managed with uv).
supabase/   Database migrations and the auth settings this project manages.
```

## How it fits together

- The browser uses `supabase-js` only to sign in. All data goes through the backend API (`/v1/...`).
- The backend **reads** with the caller's JWT, so Postgres row-level security decides what is visible.
- The backend **writes** with the service key, after validating the payload and confirming access with
  an RLS-scoped read. Signed-in users have no write access to the tables at all, so validation and the
  audit trail cannot be bypassed through the Supabase Data API.
- A plan is one JSON document per version (centimetres; see `backend/app/schemas.py` and
  `frontend/js/plan.js`). Saving never overwrites: it adds a version tagged `client` or `designer`.
- A guest's plan lives in the browser (`localStorage`) until they register and save.

## Run locally

Prerequisites: Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 22 (frontend tests only), the Supabase CLI.

1. `backend/.env` — copy `backend/.env.example` and fill in the Supabase URL and keys
   (`supabase projects api-keys --project-ref <ref> --reveal`).
2. `frontend/js/config.js` — copy `frontend/js/config.example.js` and fill in the URL and the **publishable** key.
3. Start both servers:

```sh
cd backend  && uv run uvicorn app.main:app --port 8000
cd frontend && python -m http.server 5500
```

Open <http://localhost:5500>. Create a studio, then open the studio link it shows to try the client journey.

## Tests

```sh
cd backend  && uv run pytest        # unit + integration (real Supabase) + browser E2E
cd frontend && npm test             # plan logic (node --test)
```

Integration and E2E tests run against the project in `backend/.env`, create throw-away users
(`*@owndesign-test.example.com`) and delete them afterwards. They are skipped when `.env` is missing.
First E2E run needs `uv run playwright install chromium`.

GitHub Actions runs both suites on every push to `dev` and `main`; a pull request runs the frontend tests and
the backend tests that need no secrets (`.github/workflows/ci.yml`, `wiki/testing.md`).

## Database and auth settings

```sh
supabase link --project-ref <ref>
supabase db push          # applies supabase/migrations
supabase config push      # applies the auth settings declared in supabase/config.toml
```

`supabase/config.toml` currently holds **development** values: email confirmation is off and the
site URL is `localhost:5500`. Production needs confirmation on, custom SMTP, and its own URLs.

## Deploy (Railway)

One Railway project with two services, both built from this repository. The whole setup is code in
`.railway/railway.ts` (services, builds, health checks, branches and variable names):

```bash
cd .railway
railway config plan --environment dev          # show what would change, changes nothing
railway config apply --environment dev         # apply it; same for --environment production
```

| Service | Root directory | Build |
|---|---|---|
| backend | `/backend` | Railpack (Python 3.13 from `railpack.json`, dependencies from `uv.lock`), health check `/health` |
| frontend | `/frontend` | `frontend/Dockerfile`: Caddy serving the static site, health check `/` |

Branches: `dev` deploys to the `dev` environment, `main` to `production`. Each service redeploys only
when files under its own folder change.

Variables (names only; values live in Railway, never in the repository):

- backend: `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `ALLOWED_ORIGINS`
  (the frontend's https origin, set by `railway.ts`), `OPENAI_API_KEY`, `OPENAI_MODEL`.
- frontend: `API_URL` (the backend's https origin, set by `railway.ts`), `SUPABASE_URL`,
  `SUPABASE_PUBLISHABLE_KEY` (the `sb_publishable_...` key). At start,
  `frontend/deploy/write-config.sh` writes `js/config.js` from these and refuses to start when one is
  missing, is not a bare https origin, or is not a publishable key.
- `SUPABASE_URL` must be the same origin in the backend and the frontend of an environment.

Variables are owned by `railway.ts` (`variables: { managed: true }`): a variable that is not declared
there is planned for deletion on the next apply. Secret values are set with the Railway CLI and
declared in `railway.ts` with `preserve()`, which keeps the value Railway holds; `OPENAI_API_KEY` is
declared that way. A new variable must be added to `railway.ts` first. `PORT` is set by Railway.

## Not in Phase 1

Design brief, moodboards, AI consultant, renderings, budget, dossier, messaging and tasks, studio
branding, invitation emails (the designer copies an invite link), per-project team permissions,
rate limiting, subscriptions and credits.
