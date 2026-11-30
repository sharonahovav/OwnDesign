"""Opt-in checks against a deployed environment (Railway): HTTP headers, served files, CORS, and a
browser journey that must not trigger a single Content-Security-Policy violation.

Runs only when both DEPLOY_FRONTEND_URL and DEPLOY_API_URL are set, for example:

    DEPLOY_FRONTEND_URL=https://frontend-dev-....up.railway.app \\
    DEPLOY_API_URL=https://backend-dev-....up.railway.app \\
    uv run python -m pytest tests/test_e2e_deployed.py

The browser journey signs up a throw-away studio account through the deployed UI. The account and
its studio are deleted at the end of the session by the `make_user` fixture, which uses the service
client from backend/.env, so that file must point at the same Supabase project as the deployment.
"""

import os

import httpx
import pytest

from tests.conftest import needs_supabase, unique_email

FRONTEND = os.getenv("DEPLOY_FRONTEND_URL", "").rstrip("/")
API = os.getenv("DEPLOY_API_URL", "").rstrip("/")

pytestmark = pytest.mark.skipif(
    not (FRONTEND and API), reason="DEPLOY_FRONTEND_URL and DEPLOY_API_URL are not set (opt-in deployed checks)"
)

NOT_SERVED = ["/Caddyfile", "/Dockerfile", "/deploy/write-config.sh", "/tests/", "/package.json", "/.env"]

# Reports every CSP violation to Python (it survives navigations, unlike window state) and keeps a
# copy on window for anyone inspecting the page.
CSP_LISTENER = """
window.__cspViolations = [];
document.addEventListener("securitypolicyviolation", (event) => {
  const text = `${event.violatedDirective} blocked ${event.blockedURI || "inline"} at ${event.sourceFile}:${event.lineNumber}`;
  window.__cspViolations.push(text);
  window.__reportCsp(location.pathname + ": " + text);
});
"""


@pytest.fixture(scope="module")
def http():
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        yield client


def test_api_health(http):
    assert http.get(f"{API}/health").status_code == 200


def test_config_js_points_at_api_with_publishable_key_only(http):
    response = http.get(f"{FRONTEND}/js/config.js")
    assert response.status_code == 200
    assert f'apiUrl: "{API}"' in response.text
    assert "sb_publishable_" in response.text
    assert "sb_secret_" not in response.text
    assert "no-cache" in response.headers.get("cache-control", "")


def test_security_headers_on_index(http):
    response = http.get(f"{FRONTEND}/")
    assert response.status_code == 200
    csp = response.headers.get("content-security-policy", "")
    assert "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    connect = next((part for part in csp.split(";") if part.strip().startswith("connect-src")), "")
    assert API in connect.split()
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("strict-transport-security")
    assert "caddy" not in response.headers.get("server", "").lower()


@pytest.mark.parametrize("path", NOT_SERVED)
def test_build_files_are_not_served(http, path):
    assert http.get(f"{FRONTEND}{path}").status_code == 404


def test_cors_allows_the_frontend_only(http):
    preflight = {"Access-Control-Request-Method": "GET"}
    allowed = http.options(f"{API}/v1/projects", headers={**preflight, "Origin": FRONTEND})
    assert allowed.headers.get("access-control-allow-origin") == FRONTEND
    evil = "https://evil.example.com"
    refused = http.options(f"{API}/v1/projects", headers={**preflight, "Origin": evil})
    assert refused.headers.get("access-control-allow-origin") not in (evil, "*")


@needs_supabase
def test_studio_journey_has_no_csp_violations(page, make_user):
    violations: list[str] = []
    console_errors: list[str] = []
    page.expose_function("__reportCsp", lambda text: violations.append(text))
    page.add_init_script(CSP_LISTENER)
    page.on("console", lambda message: message.type == "error" and console_errors.append(f"{page.url}: {message.text}"))
    page.on("pageerror", lambda error: console_errors.append(f"{page.url}: {error}"))

    # make_user is requested for its session teardown, which deletes every test-domain account
    # (this one signs up through the UI) and the studios they own.
    page.goto(f"{FRONTEND}/auth.html?mode=signup&role=studio")
    page.get_by_label("Studio name").fill("Deployed E2E")
    page.get_by_label("Email").fill(unique_email("e2e-deployed"))
    page.get_by_label("Password").fill("e2e-Password-123")
    page.get_by_role("button", name="Create account").click()
    page.wait_for_url("**/studio.html")
    page.get_by_role("heading", name="Deployed E2E").wait_for()
    assert page.get_by_label("Studio link").input_value().startswith(f"{FRONTEND}/entry.html?studio=deployed-e2e-")

    # New project from the dashboard: wizard -> editor -> first saved version through the deployed API.
    page.get_by_role("link", name="Create new project").click()
    page.wait_for_url("**/wizard.html")
    page.get_by_label("Project name").fill("Deployed flat")
    page.get_by_role("button", name="Generate 2D canvas").click()
    page.wait_for_url("**/editor.html")
    page.locator("#canvas [data-kind=walls]").first.wait_for(state="attached")
    page.locator("#save").click()
    page.get_by_role("button", name="Save version").click()
    page.wait_for_url("**/editor.html?project=*")
    page.get_by_text("Saved · v1").wait_for()
    project_id = page.url.split("project=")[1]

    for path in (f"design.html?project={project_id}", f"consultant.html?project={project_id}", "branding.html", "projects.html", "studio.html"):
        page.goto(f"{FRONTEND}/{path}")
        page.wait_for_load_state("networkidle")

    assert violations == [], "CSP violations:\n" + "\n".join(violations)
    assert console_errors == [], "Console errors:\n" + "\n".join(console_errors)
