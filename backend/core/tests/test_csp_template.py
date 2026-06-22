"""
CSP is set at the Nginx edge in production (see deploy/nginx/default.conf.template
and SECURITY.md). These tests pin the policy: they fail loudly if the SPA's
Content-Security-Policy directives or the Report-Only/enforce switch ever drift,
so a regression cannot reach prod silently.
"""

from pathlib import Path

import pytest


def _resolve_deploy_root() -> Path:
    # Two layouts are valid:
    #   * Developer running pytest from repo root: <repo>/deploy/...
    #   * Backend container (CI): /deploy is mounted read-only by docker-compose.yml.
    candidates = [
        Path(__file__).resolve().parents[3] / "deploy",
        Path("/deploy"),
    ]
    for candidate in candidates:
        if (candidate / "nginx" / "default.conf.template").exists():
            return candidate
    pytest.skip(
        "deploy/ not accessible — mount it read-only into the backend container "
        "(see docker-compose.yml) or run pytest from the repository root."
    )


DEPLOY_ROOT = _resolve_deploy_root()
NGINX_TEMPLATE = DEPLOY_ROOT / "nginx" / "default.conf.template"
COMPOSE_PROD = DEPLOY_ROOT / "compose.prod.yml"
ENV_PROD_EXAMPLE = DEPLOY_ROOT / ".env.prod.example"


@pytest.fixture(scope="module")
def nginx_template_text() -> str:
    assert NGINX_TEMPLATE.exists(), f"Missing Nginx template at {NGINX_TEMPLATE}"
    return NGINX_TEMPLATE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def compose_prod_text() -> str:
    assert COMPOSE_PROD.exists(), f"Missing prod compose file at {COMPOSE_PROD}"
    return COMPOSE_PROD.read_text(encoding="utf-8")


def test_nginx_template_sets_csp_header_via_env_switch(nginx_template_text):
    # The header name comes from ${CSP_HEADER_NAME} so prod can flip between
    # Report-Only and enforce without code changes.
    assert "add_header ${CSP_HEADER_NAME}" in nginx_template_text


@pytest.mark.parametrize(
    "directive",
    [
        "default-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "img-src 'self' data: blob: https:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "script-src 'self'",
    ],
)
def test_spa_policy_contains_required_directive(nginx_template_text, directive):
    assert directive in nginx_template_text, (
        f"Missing CSP directive in Nginx template: {directive!r}"
    )


def test_spa_policy_allows_google_identity(nginx_template_text):
    # The SPA loads Google Identity Services dynamically; without these the
    # Google Sign-In button stops rendering once CSP is enforced.
    assert "https://accounts.google.com" in nginx_template_text


def test_csp_never_uses_unsafe_eval(nginx_template_text):
    # 'unsafe-eval' would defeat most of the point of CSP and is never needed
    # for the SPA's production bundle (Vite emits no runtime eval).
    assert "'unsafe-eval'" not in nginx_template_text


def test_csp_does_not_use_wildcard_default(nginx_template_text):
    # Reject the easy escape hatch: nothing in the policy may fall back to "*".
    forbidden = [
        "default-src *",
        "script-src *",
        "connect-src *",
        "frame-src *",
        "object-src *",
    ]
    for needle in forbidden:
        assert needle not in nginx_template_text, (
            f"CSP must not use wildcard source: {needle!r}"
        )


def test_admin_and_docs_have_dedicated_csp(nginx_template_text):
    # Django admin and drf-spectacular (Swagger/Redoc) need a looser policy
    # than the SPA. We assert dedicated overrides exist; otherwise the SPA
    # policy would either break the admin or be diluted globally.
    assert "location /admin/" in nginx_template_text
    assert "location ~ ^/api/(docs|redoc)/" in nginx_template_text
    assert "https://cdn.jsdelivr.net" in nginx_template_text


def test_compose_prod_default_is_report_only(compose_prod_text):
    # Critical: a fresh deploy must default to Report-Only so we never break
    # production before validating the policy in browser devtools.
    assert "Content-Security-Policy-Report-Only" in compose_prod_text
    assert "CSP_HEADER_NAME" in compose_prod_text


def test_compose_prod_envsubst_allows_csp_var(compose_prod_text):
    # If CSP_HEADER_NAME is missing from NGINX_ENVSUBST_FILTER the variable is
    # left literal in the rendered config and Nginx fails to start.
    assert "CSP_HEADER_NAME" in compose_prod_text
    # Sanity: the filter line still includes the original two vars.
    assert "SERVER_NAME" in compose_prod_text
    assert "TLS_CERT_NAME" in compose_prod_text


def test_env_prod_example_documents_csp(nginx_template_text):
    assert ENV_PROD_EXAMPLE.exists()
    text = ENV_PROD_EXAMPLE.read_text(encoding="utf-8")
    assert "CSP_HEADER_NAME" in text
