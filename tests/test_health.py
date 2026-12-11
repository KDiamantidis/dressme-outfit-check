from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok_and_no_secrets():
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    # Only booleans for keys — never the key values.
    assert isinstance(body["config"]["gemini_key_set"], bool)
    assert isinstance(body["config"]["places_key_set"], bool)


def test_index_page_served():
    res = client.get("/")
    assert res.status_code == 200
    assert "Outfit Check" in res.text


def test_static_assets_served():
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200
