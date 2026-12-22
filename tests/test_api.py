from fastapi.testclient import TestClient

from api.main import app, get_agent
from src.llm import LLMSetupError


def test_chat_keeps_the_conversation(make_agent):
    agent = make_agent({"intent": "order_status"}, {"intent": "unclear"})
    app.dependency_overrides[get_agent] = lambda: agent
    client = TestClient(app)
    first = client.post("/chat", json={"message": "طلبي 10008 فين"}).json()
    assert first["action"] == "ask_info"
    body = {"message": "01922633920", "conversation_id": first["conversation_id"]}
    assert client.post("/chat", json=body).json()["action"] == "order_status"
    assert client.post("/chat", json={"message": ""}).status_code == 422
    assert client.post("/chat", json={"message": "x" * 1001}).status_code == 422
    assert client.post("/chat", json={"message": "x", "conversation_id": "guess"}).status_code == 422
    app.dependency_overrides.clear()


def test_wrong_key_gives_a_clear_error(make_agent):
    agent = make_agent(LLMSetupError("Check GEMINI_API_KEY in .env"))
    app.dependency_overrides[get_agent] = lambda: agent
    response = TestClient(app).post("/chat", json={"message": "طلبي فين"})
    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
