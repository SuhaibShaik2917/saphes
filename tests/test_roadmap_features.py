from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services import external_adapters
from app.services.evidence_service import extract_source_date

client = TestClient(app)


def test_score_endpoints_return_freshness_badge():
    post_resp = client.post("/api/score", json={"answer": "Python 3.12 was released."})
    assert post_resp.status_code == 200
    data = post_resp.json()
    assert 0 <= data["freshness_score"] <= 100
    assert data["freshness_score"] + data["staleness_index"] == 100
    assert data["status"] in {"fresh", "drifting", "stale"}

    get_resp = client.get("/api/score", params={"answer": "API v2 costs $20/month."})
    assert get_resp.status_code == 200
    assert "freshness_score" in get_resp.json()


def test_extract_source_date_parses_common_formats():
    assert extract_source_date("Updated on 2026-11-15 in release notes.") == "2026-11-15"
    assert extract_source_date("Announced Nov 14, 2026 by the team.") == "Nov 14, 2026"
    assert extract_source_date("No date here.") is None


def test_claim_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(external_adapters, "CACHE_DIR", str(tmp_path))
    external_adapters.write_claim_cache("  Python is   v3.12 ", {"verdict": "current"})
    cached = external_adapters.read_claim_cache("python is v3.12")
    assert cached is not None
    assert cached["verdict"] == {"verdict": "current"}


def test_bifrost_claim_extraction_uses_gateway_and_falls_back(monkeypatch):
    monkeypatch.setattr(external_adapters, "BIFROST_API_KEY", "test-bifrost")
    monkeypatch.setattr(external_adapters, "TAVILY_API_KEY", "test-tavily")
    monkeypatch.setattr(external_adapters, "OFFLINE_MODE", False)

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"claims": [{"text": "FastAPI is 0.115.", "volatility": "high", "category": "version"}]}'
                        }
                    }
                ]
            }

    monkeypatch.setattr(external_adapters.httpx, "post", lambda *a, **kw: _FakeResp())
    claims = external_adapters.extract_claims_via_bifrost("FastAPI is 0.115.")
    assert claims == [{"text": "FastAPI is 0.115.", "volatility": "high", "category": "version"}]

    def _boom(*a, **kw):
        raise RuntimeError("network down")

    monkeypatch.setattr(external_adapters.httpx, "post", _boom)
    assert external_adapters.extract_claims_via_bifrost("FastAPI is 0.115.") is None
