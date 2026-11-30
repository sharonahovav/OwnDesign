# Deployment (Railway)

Sources: `.railway/railway.ts`, `frontend/Dockerfile`, `frontend/Caddyfile`, `frontend/deploy/write-config.sh`,
`backend/railpack.json`, `backend/tests/test_deploy_config.py`, `backend/tests/test_e2e_deployed.py`, README
"Deploy (Railway)". Set up 2026-11-30 ([log.md](log.md)).

## Shape

One Railway project, **Atelier**, in the owner's Railway workspace, built from the owner's fork
`sharonahovav/OwnDesign` (not the upstream repository).

| Environment | Branch | Frontend | Backend |
|---|---|---|---|
| `production` | `main` | `frontend-production-fdfff001.up.railway.app` | `backend-production-1a2cd22f.up.railway.app` |
| `dev` | `dev` | `frontend-dev-dafd1794.up.railway.app` | `backend-dev-ea06c655.up.railway.app` |

Both environments use the **same Supabase project** as local development and CI (the owner's decision, for now;
see [open-items.md](open-items.md)).

## Configuration lives in `.railway/railway.ts`

Railway infrastructure as code (TypeScript, `railway` npm package pinned in `.railway/package-lock.json`).
Edit the file, then `railway config plan` and `railway config apply` per environment. It declares per service:
GitHub source and root directory (`/backend`, `/frontend`), branch by environment, builder, start command,
health check, restart policy, watch patterns and variables.

- `railway.json` / `railway.toml` were written first and dropped: Railway deprecated them, new services cannot use
  them, and existing files stop being read on 2026-12-01 (the `use-railway` skill, `references/iac.md`).
- Variables are **managed** by the file: a variable that is not declared there is planned for deletion. Secrets
  are declared with `preserve()` and their values set with the CLI (`railway variable set KEY --stdin`), never
  written to source.

## Services

- **backend:** Railpack, Python 3.13 (`backend/railpack.json` and `RAILPACK_PYTHON_VERSION`). Start:
  `uvicorn app.main:app` on `$PORT` with proxy headers trusted (only Railway's edge reaches the service).
  Health check `/health`. Variables: `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`,
  `OPENAI_API_KEY`, `OPENAI_MODEL`, `RAILPACK_PYTHON_VERSION`, and `ALLOWED_ORIGINS`, a Railway reference to the
  frontend's domain in the same environment.
- **frontend:** Dockerfile, `caddy:2.10.2-alpine`. Only `*.html`, `css/`, `img/`, `js/`, `vendor/` are copied
  into the web root. At start, `deploy/write-config.sh` writes `js/config.js` from `API_URL` (a reference to the
  backend's domain), `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`, then runs Caddy. It refuses to start on a
  missing or malformed value: https origins only (DNS-shaped host, port 1 to 65535), and the key must be
  `sb_publishable_...` (a secret key or a legacy JWT is refused). Messages name the variable, never its value.
- **Caddy headers:** CSP with `connect-src` and `img-src` limited to the API and Supabase origins of that
  environment, `frame-ancestors 'none'`, `nosniff`, HSTS, `X-Frame-Options DENY`; `no-cache` on pages and JS
  modules so a deploy is picked up. The admin API is off. Local development still uses `python -m http.server`
  and a hand-written `config.js`.

## Secrets

The owner chose to keep the Supabase secret key and the OpenAI key as ordinary (not sealed) backend variables,
after first asking for no secrets on Railway: the backend cannot start without the secret key. Sealing could not
be done from the CLI (`railway environment edit ... isSealed true` reports no change). The frontend holds no
secret. Values were copied from `backend/.env` through stdin and were never printed.

## Deploys

- **Automatic deploys on push do not fire yet.** A push to `dev` or `main` of the fork started no deployment;
  deploys were started with `railway redeploy --from-source --service <s> --environment <env>`
  ([open-items.md](open-items.md)).
- Supabase auth accepts redirects to both frontends' `/auth.html` (`supabase/config.toml`, pushed with
  `supabase config push` after the owner's approval).

## Checking a deployment

`DEPLOY_FRONTEND_URL=https://... DEPLOY_API_URL=https://... uv run python -m pytest tests/test_e2e_deployed.py`
(from `backend/`): health, generated config, security headers, files that must not be served, CORS, and a
browser journey (studio sign-up, project, editor save, design, consultant, branding pages) with zero CSP
violations and console errors. Skipped when the variables are not set. Do not run it while CI runs: both use the
same Supabase project and the test-user cleanup deletes the other run's accounts ([testing.md](testing.md)).
