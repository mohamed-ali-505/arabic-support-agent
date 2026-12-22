import httpx
import pytest
from pydantic import BaseModel

from src.llm import LLM, LLMError

GOOD = {"choices": [{"message": {"content": '```json\n{"value": 3}\n```'}}]}
MINUTE = {"error": {"details": [{"quotaId": "PerMinute-FreeTier", "quotaValue": "10"}, {"retryDelay": "7s"}]}}
DAY = {"error": {"details": [{"quotaId": "RequestsPerDay-FreeTier", "quotaValue": "500"}]}}


class Value(BaseModel):
    value: int


def make_llm(monkeypatch, *responses, patient=True):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    queue, sleeps = list(responses), []

    def handler(request):
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    llm = LLM("gemini", "test-model", patient, httpx.MockTransport(handler), sleeps.append)
    return llm, sleeps


def test_reads_json_with_extra_text(monkeypatch):
    llm, _ = make_llm(monkeypatch, (200, GOOD))
    assert llm.ask_json("s", "u", Value).value == 3


def test_waits_as_long_as_the_server_asks(monkeypatch):
    llm, sleeps = make_llm(monkeypatch, (429, MINUTE), (200, GOOD))
    llm.ask("s", "u")
    assert 8 in sleeps
    assert llm.unavailable == ""


def test_daily_limit_stops_at_once(monkeypatch):
    llm, _ = make_llm(monkeypatch, (429, DAY))
    with pytest.raises(LLMError, match="RequestsPerDay-FreeTier 500"):
        llm.ask("s", "u")
    assert llm.calls == 1


def test_live_chat_does_not_wait_long(monkeypatch):
    llm, sleeps = make_llm(monkeypatch, (429, MINUTE), patient=False)
    with pytest.raises(LLMError):
        llm.ask("s", "u")
    assert sleeps == []


def test_bad_json_twice_is_an_error(monkeypatch):
    bad = {"choices": [{"message": {"content": "no json"}}]}
    llm, _ = make_llm(monkeypatch, (200, bad), (200, bad))
    with pytest.raises(LLMError, match="valid JSON"):
        llm.ask_json("s", "u", Value)


def test_missing_key_names_the_env_line(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        LLM("gemini", "m")
