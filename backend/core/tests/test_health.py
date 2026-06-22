import pytest


@pytest.mark.django_db
def test_health_ok(client):
    resp = client.get("/api/health/")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("status") == "ok"
    assert data.get("db") is True
