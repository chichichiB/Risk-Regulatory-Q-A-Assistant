"""Explicit local-container checks; never invoke a paid model call."""

import os
import re

import httpx
import pytest

from risk_qa.config import Settings
from risk_qa.corpus import load_manifest

pytestmark = pytest.mark.integration


@pytest.fixture
def frontend():
    url = os.environ.get("TEST_FRONTEND_URL")
    if not url:
        pytest.skip("Set TEST_FRONTEND_URL for the frontend container")
    with httpx.Client(base_url=url, timeout=10) as client:
        yield client


def test_frontend_serves_built_assets_and_proxies_api_without_html_fallback(frontend):
    page = frontend.get("/")
    assert page.status_code == 200
    asset = re.search(r'src="(/assets/[^\"]+\.js)"', page.text)
    assert asset, "Frontend must serve its production build"
    assert frontend.get(asset[1]).status_code == 200
    assert frontend.get("/healthz").status_code == 200
    assert frontend.get("/api/health").json() == {"status": "alive"}
    ready = frontend.get("/api/ready")
    assert ready.status_code in {200, 503}
    assert ready.json()["ready"] == (ready.status_code == 200)
    invalid = frontend.post("/api/ask", json={"question": " "})
    assert invalid.status_code == 422
    assert "detail" in invalid.json()
    assert frontend.get("/api/nonexistent").status_code == 404


@pytest.mark.parametrize(("language", "reason"), [
    ("en", "frozen reference date"),
    ("fr", "date de référence figée"),
])
def test_frontend_forwards_date_and_language_without_model_call(frontend, language, reason):
    if not frontend.get("/api/ready").json()["ready"]:
        pytest.skip("Backend dependencies must be ready for the date-only check")
    manifest = load_manifest(Settings().corpus_manifest)
    other_date = "2025-01-01" if manifest.reference_date.isoformat() != "2025-01-01" else "2025-01-02"
    response = frontend.post("/api/ask", json={
        "question": "Frontend container integration: frozen date validation.",
        "authority": "OSFI", "as_of": other_date, "response_language": language,
    })
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "ambiguous_version"
    assert result["provider_calls"] == 0
    assert reason in result["reason"]
    assert result["corpus_release"] == manifest.release_id
    assert re.fullmatch(r"[a-f0-9]{32}", result["trace_id"])
