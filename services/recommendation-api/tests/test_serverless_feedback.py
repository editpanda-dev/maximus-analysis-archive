from fastapi.testclient import TestClient
from app.main import app


def test_serverless_rejects_ephemeral_feedback_instead_of_claiming_saved(monkeypatch, tmp_path):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("FEEDBACK_DB_PATH", str(tmp_path / "events.db"))
    payload = {
        "participant": "deployment-test",
        "context": {
            "origin_name": "회기역", "origin_latitude": 37.5897,
            "origin_longitude": 127.0578, "purpose": "cafe",
            "max_travel_time_minutes": 30,
        },
        "districts": [],
    }
    response = TestClient(app).post("/v1/feedback/requests", json=payload)
    assert response.status_code == 503
    assert "persistent" in response.json()["detail"]
