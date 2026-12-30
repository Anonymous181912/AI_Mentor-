from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "ai-service"


def test_generate_endpoint_with_mock():
    response = client.post(
        "/generate/quiz",
        json={"skillKey": "docker", "level": 2, "promptVersion": "v1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert len(body["data"]["questions"]) == 10


def test_unknown_prompt_version_is_a_clear_422():
    response = client.post("/generate/quiz", json={"skillKey": "docker", "level": 2, "promptVersion": "v9"})
    assert response.status_code == 422
    assert "v9" in response.json()["error"]["message"]


def test_the_default_prompt_is_the_improved_one():
    from app.prompts import build_prompt
    from app.schemas import GenerationRequest

    assert "exactly 10" in build_prompt(GenerationRequest(task="quiz", skillKey="docker", level=2))
