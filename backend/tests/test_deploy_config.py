"""The frontend container's start script: frontend/deploy/write-config.sh.

It writes js/config.js from environment variables and must refuse to start on a missing or malformed
value, without ever echoing the value. Runs with POSIX `sh` (dash on the CI runner); needs no secrets.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "frontend" / "deploy" / "write-config.sh"
SH = shutil.which("sh")

pytestmark = pytest.mark.skipif(SH is None, reason="no POSIX sh on this machine")

VALID = {
    "API_URL": "https://api.example.com",
    "SUPABASE_URL": "https://abcdefgh.supabase.co",
    "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_AbC123-_.xyz",
}

EXPECTED = (
    "// Generated at container start by deploy/write-config.sh. Do not edit.\n"
    "export const config = {\n"
    '  apiUrl: "https://api.example.com",\n'
    '  supabaseUrl: "https://abcdefgh.supabase.co",\n'
    '  supabasePublishableKey: "sb_publishable_AbC123-_.xyz",\n'
    "};\n"
)


def run(tmp_path, overrides=None, drop=(), args=()):
    out = tmp_path / "js" / "config.js"
    out.parent.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in VALID and k != "ALLOW_INSECURE_LOCAL"}
    env.update(VALID)
    env.update(overrides or {})
    for name in drop:
        env.pop(name, None)
    env["CONFIG_OUT"] = str(out)
    result = subprocess.run([SH, str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=30)
    return result, out


def assert_refused(result, out, name, value=None):
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert name in output
    if value:
        assert value not in output
    assert not out.exists()


def test_valid_values_write_the_expected_config(tmp_path):
    result, out = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert out.read_text(encoding="utf-8") == EXPECTED
    # No secret or value is logged on success either.
    assert VALID["SUPABASE_PUBLISHABLE_KEY"] not in result.stdout + result.stderr


def test_config_has_the_shape_the_frontend_imports(tmp_path):
    _, out = run(tmp_path)
    text = out.read_text(encoding="utf-8")
    match = re.search(r"export const config = \{\n((?:  \w+: \"[^\"\\\n]*\",\n)+)\};\n\Z", text)
    assert match
    keys = re.findall(r"^  (\w+):", match.group(1), re.M)
    assert keys == ["apiUrl", "supabaseUrl", "supabasePublishableKey"]
    # Same keys as the template the frontend is developed against.
    example = (SCRIPT.parents[1] / "js" / "config.example.js").read_text(encoding="utf-8")
    assert re.findall(r"^  (\w+):", example, re.M) == keys


def test_without_arguments_nothing_is_executed(tmp_path):
    result, _ = run(tmp_path)
    assert result.returncode == 0
    assert result.stdout == ""


def test_arguments_are_executed_after_writing(tmp_path):
    result, out = run(tmp_path, args=("sh", "-c", 'test -f "$CONFIG_OUT" && echo started'))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "started"


def test_arguments_are_not_executed_on_failure(tmp_path):
    result, out = run(tmp_path, drop=("API_URL",), args=("sh", "-c", "echo started"))
    assert result.returncode != 0
    assert "started" not in result.stdout


@pytest.mark.parametrize("name", list(VALID))
def test_missing_variable_is_refused(tmp_path, name):
    result, out = run(tmp_path, drop=(name,))
    assert_refused(result, out, name)


@pytest.mark.parametrize("name", list(VALID))
def test_empty_variable_is_refused(tmp_path, name):
    result, out = run(tmp_path, overrides={name: ""})
    assert_refused(result, out, name)


BAD_URLS = [
    "http://api.example.com",
    "https://api.example.com/v1",
    "https://api.example.com/",
    "https://api.example.com'",
    'https://api.example.com"',
    "https://api.example.com</script>",
    "https://api.example .com",
    "https://api.example.com\nhttps://evil.example",
    "https://evil.example\nhttps://api.example.com",
    "https://api.example.com\r",
    "https://api.example.com:123456",
    "https://user@api.example.com",
    "https://api.example.com?x=1",
    "ftp://api.example.com",
    "https://",
    " https://api.example.com",
    "javascript:alert(1)",
    "http://127.0.0.1:8000",
    # Host must be dot-separated DNS labels: letters and digits, hyphens only inside a label.
    "https://.",
    "https://-",
    "https://a..b",
    "https://.api.example.com",
    "https://api.example.com.",
    "https://-api.example.com",
    "https://api-.example.com",
    "https://api.-example.com",
    "https://api_x.example.com",
    # Port must be 1-65535, without a leading zero.
    "https://api.example.com:0",
    "https://api.example.com:65536",
    "https://api.example.com:99999",
    "https://api.example.com:08443",
    "https://api.example.com:",
]


@pytest.mark.parametrize("name", ["API_URL", "SUPABASE_URL"])
@pytest.mark.parametrize("value", BAD_URLS)
def test_malformed_url_is_refused_without_echoing_it(tmp_path, name, value):
    marker = value.strip() or value
    result, out = run(tmp_path, overrides={name: value})
    assert_refused(result, out, name, marker)


@pytest.mark.parametrize(
    "value",
    [
        "https://api.example.com:8443",
        "https://a-b.c-d.example.com",
        "https://api.example.com:1",
        "https://api.example.com:65535",
        "https://a.b",
        "https://a--b.example.com",
        "https://localhost",
    ],
)
def test_url_with_port_or_hyphens_is_accepted(tmp_path, value):
    result, out = run(tmp_path, overrides={"API_URL": value})
    assert result.returncode == 0, result.stderr
    assert f'apiUrl: "{value}",' in out.read_text(encoding="utf-8")


BAD_KEYS = [
    "abc'def",
    'abc"def',
    "abc def",
    "abc\ndef",
    "abc\n",
    "abc</script>",
    "abc;def",
    "abc$def",
    "abc\\def",
    "sb_secret_AbC123",
    "sb_publishable_" + "a" * 498,  # 513 characters
    # Only the prefixed publishable key is accepted: no legacy JWT anon key, no unprefixed value.
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.c2lnbmF0dXJl",
    "AbC123xyz",
    "sb_publishable_",
    "xsb_publishable_AbC123",
    "\r",
    " sb_publishable_AbC123",
    "sb_publishable_AbC123 ",
    "sb_publishable_AbC123\r",
]


@pytest.mark.parametrize("value", BAD_KEYS)
def test_malformed_key_is_refused_without_echoing_it(tmp_path, value):
    result, out = run(tmp_path, overrides={"SUPABASE_PUBLISHABLE_KEY": value})
    assert_refused(result, out, "SUPABASE_PUBLISHABLE_KEY", value.strip())


@pytest.mark.parametrize("value", ["eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.c2ln", "AbC123xyz"])
def test_unprefixed_key_message_names_the_variable_only(tmp_path, value):
    result, _ = run(tmp_path, overrides={"SUPABASE_PUBLISHABLE_KEY": value})
    assert result.returncode != 0
    assert "SUPABASE_PUBLISHABLE_KEY" in result.stderr and "publishable key" in result.stderr
    assert value not in result.stdout + result.stderr


def test_secret_key_is_named_as_the_reason(tmp_path):
    result, _ = run(tmp_path, overrides={"SUPABASE_PUBLISHABLE_KEY": "sb_secret_AbC123"})
    assert "secret" in result.stderr.lower()
    assert "AbC123" not in result.stdout + result.stderr


@pytest.mark.parametrize("length", [len("sb_publishable_") + 1, 512])
def test_key_length_bounds_are_accepted(tmp_path, length):
    key = "sb_publishable_" + "k" * (length - len("sb_publishable_"))
    assert len(key) == length
    result, out = run(tmp_path, overrides={"SUPABASE_PUBLISHABLE_KEY": key})
    assert result.returncode == 0, result.stderr
    assert f'supabasePublishableKey: "{key}",' in out.read_text(encoding="utf-8")


def test_existing_config_is_kept_on_failure(tmp_path):
    out = tmp_path / "js" / "config.js"
    out.parent.mkdir()
    out.write_text("previous\n", encoding="utf-8")
    result, _ = run(tmp_path, overrides={"API_URL": "http://api.example.com"})
    assert result.returncode != 0
    assert out.read_text(encoding="utf-8") == "previous\n"
    assert [p.name for p in out.parent.iterdir()] == ["config.js"]  # no temp file left behind


def test_existing_config_is_replaced_on_success(tmp_path):
    out = tmp_path / "js" / "config.js"
    out.parent.mkdir()
    out.write_text("previous\n", encoding="utf-8")
    result, _ = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert out.read_text(encoding="utf-8") == EXPECTED
    assert [p.name for p in out.parent.iterdir()] == ["config.js"]


def test_repeated_runs_give_the_same_file(tmp_path):
    first = run(tmp_path)[1].read_text(encoding="utf-8")
    second = run(tmp_path)[1].read_text(encoding="utf-8")
    assert first == second == EXPECTED


@pytest.mark.parametrize("value", ["http://127.0.0.1:8000", "http://localhost:54321", "http://localhost"])
def test_local_http_needs_the_explicit_opt_in(tmp_path, value):
    refused, out = run(tmp_path, overrides={"API_URL": value})
    assert_refused(refused, out, "API_URL", value)
    allowed, out = run(tmp_path, overrides={"API_URL": value, "ALLOW_INSECURE_LOCAL": "1"})
    assert allowed.returncode == 0, allowed.stderr
    assert f'apiUrl: "{value}",' in out.read_text(encoding="utf-8")


def test_opt_in_allows_a_local_supabase(tmp_path):
    value = "http://127.0.0.1:54321"
    result, out = run(tmp_path, overrides={"SUPABASE_URL": value, "ALLOW_INSECURE_LOCAL": "1"})
    assert result.returncode == 0, result.stderr
    assert f'supabaseUrl: "{value}",' in out.read_text(encoding="utf-8")


@pytest.mark.parametrize("value", ["http://127.0.0.1:0", "http://localhost:65536", "http://localhost:"])
def test_opt_in_still_checks_the_port(tmp_path, value):
    result, out = run(tmp_path, overrides={"API_URL": value, "ALLOW_INSECURE_LOCAL": "1"})
    assert_refused(result, out, "API_URL", value)


@pytest.mark.parametrize("value", ["http://example.com", "http://127.0.0.2", "http://localhost.evil.example", "http://localhost/x"])
def test_opt_in_does_not_allow_other_http_urls(tmp_path, value):
    result, out = run(tmp_path, overrides={"API_URL": value, "ALLOW_INSECURE_LOCAL": "1"})
    assert_refused(result, out, "API_URL", value)


@pytest.mark.parametrize("flag", ["0", "true", "yes", ""])
def test_opt_in_accepts_only_the_value_1(tmp_path, flag):
    result, out = run(tmp_path, overrides={"API_URL": "http://127.0.0.1:8000", "ALLOW_INSECURE_LOCAL": flag})
    assert_refused(result, out, "API_URL")


def test_unwritable_output_fails(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "ALLOW_INSECURE_LOCAL"}
    env.update(VALID)
    env["CONFIG_OUT"] = str(tmp_path / "missing-dir" / "config.js")
    result = subprocess.run([SH, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode != 0


# Static checks of the files around the script; the container itself is built only on Railway.
FRONTEND = SCRIPT.parents[1]


def test_caddyfile_sets_the_security_headers():
    text = (FRONTEND / "Caddyfile").read_text(encoding="utf-8")
    csp = re.search(r'Content-Security-Policy "([^"]+)"', text).group(1)
    for directive in [
        "script-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        "connect-src 'self' {$API_URL} {$SUPABASE_URL}",
    ]:
        assert directive in csp
    assert "unsafe-eval" not in csp and "script-src 'self';" in csp
    assert 'X-Content-Type-Options "nosniff"' in text
    assert 'Referrer-Policy "strict-origin-when-cross-origin"' in text
    assert "-Server" in text
    assert 'header /js/config.js Cache-Control "no-cache"' in text
    # Pages and modules are revalidated after a deploy, so a browser never mixes old and new files.
    assert re.search(r'^\s*@revalidate path / \*\.html /js/\*$', text, re.M)
    assert 'header @revalidate Cache-Control "no-cache"' in text
    assert not re.search(r"^\s*(file_server\s+)?browse\b", text, re.M)
    assert ":{$PORT" in text


def test_every_page_keeps_its_meta_csp():
    # The header adds to each page's own policy; a page without one would lose it on local runs.
    for page in FRONTEND.glob("*.html"):
        assert "script-src 'self'; object-src 'none'; base-uri 'self'" in page.read_text(encoding="utf-8"), page.name


def test_dockerfile_pins_caddy_and_runs_the_script_first():
    text = (FRONTEND / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^FROM caddy:\d+\.\d+\.\d+-alpine$", text, re.M)
    assert 'CMD ["/usr/local/bin/write-config.sh", "caddy", "run"' in text
    assert "rm -f /srv/js/config.js" in text
    ignored = (FRONTEND / ".dockerignore").read_text(encoding="utf-8").split()
    assert {"node_modules", "tests", "js/config.js"} <= set(ignored)


def test_backend_railway_config():
    import json

    repo = Path(__file__).resolve().parents[2]
    # Railway reads service settings from the IaC file; the legacy railway.json is gone.
    assert not (repo / "backend" / "railway.json").exists()
    assert not (repo / "frontend" / "railway.json").exists()
    text = (repo / ".railway" / "railway.ts").read_text(encoding="utf-8")
    backend = text[text.index('service("backend"') : text.index('service("frontend"')]
    assert 'rootDirectory: "/backend"' in backend
    assert 'builder: "RAILPACK"' in backend
    assert 'healthcheckPath: "/health"' in backend
    assert 'restartPolicyType: "ON_FAILURE"' in backend
    assert 'watchPatterns: ["/backend/**"]' in backend
    start = backend[backend.index("startCommand:") : backend.index("healthcheckPath")]
    # Run through sh so $PORT expands whatever way Railway launches the command.
    assert "sh -c " in start and '${PORT:-8000}' in start and "app.main:app" in start
    # Secrets stay out of source: Railway keeps their values.
    for name in ["SUPABASE_SECRET_KEY", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_URL", "OPENAI_API_KEY"]:
        assert f"{name}: preserve()" in backend
    assert "sb_secret_" not in text and "sk-" not in text
    # Python is pinned for Railpack only: a .python-version file would also move the local uv venv.
    railpack = json.loads((repo / "backend" / "railpack.json").read_text(encoding="utf-8"))
    assert railpack["packages"]["python"] == "3.13"
