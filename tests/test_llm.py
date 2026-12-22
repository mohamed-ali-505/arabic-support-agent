"""Provider switching with fake providers. No real key and no network."""

import logging

import httpx
import pytest
from pydantic import BaseModel

from src.llm import LLM, LLMError, LLMSetupError


class Value(BaseModel):
    value: int


GOOD = (200, {"choices": [{"message": {"content": '```json\n{"value": 3}\n```'}}]})
NO_JSON = (200, {"choices": [{"message": {"content": "no json"}}]})
BUSY = (429, {"error": {"details": [{"quotaId": "PerMinute-FreeTier", "quotaValue": "10"}, {"retryDelay": "7s"}]}})
DAY = (429, {"error": {"details": [{"quotaId": "RequestsPerDay-FreeTier", "quotaValue": "500"}]}})
DOWN = (503, {})
WRONG_KEY = (401, {"error": {"code": "invalid_api_key", "message": "SECRET-CUSTOMER-TEXT"}})


@pytest.fixture
def make_llm(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")

    def make(patient=False, **answers):
        used, sleeps = [], []

        def fake(name):
            queue = list(answers[name])

            def handler(request):
                used.append(name)
                answer = queue.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return httpx.Response(answer[0], json=answer[1])

            return httpx.MockTransport(handler)

        llm = LLM(list(answers), patient, {name: fake(name) for name in answers}, sleeps.append)
        return llm, used, sleeps

    return make


def test_normal_call_uses_only_the_primary(make_llm):
    llm, used, _ = make_llm(gemini=[GOOD], groq=[])
    assert llm.ask_json("s", "u", Value).value == 3
    assert used == ["gemini"]


@pytest.mark.parametrize("problem", [DOWN, httpx.ReadTimeout("slow"), (429, {})])
def test_busy_or_down_retries_once_then_switches(make_llm, problem):
    llm, used, _ = make_llm(gemini=[problem, problem], groq=[GOOD])
    assert llm.ask_json("s", "u", Value).value == 3
    assert used == ["gemini", "gemini", "groq"]
    assert llm.unavailable == ""


@pytest.mark.parametrize("problem", [BUSY, DAY])
def test_long_rate_limit_switches_at_once(make_llm, problem):
    llm, used, sleeps = make_llm(gemini=[problem], groq=[GOOD])
    llm.ask("s", "u")
    assert used == ["gemini", "groq"]
    assert sleeps == []


def test_both_failing_is_one_clear_error(make_llm):
    llm, _, _ = make_llm(gemini=[DOWN, DOWN], groq=[DAY])
    with pytest.raises(LLMError, match="gemini: HTTP 503; groq: HTTP 429") as error:
        llm.ask("s", "u")
    assert not isinstance(error.value, LLMSetupError)


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_wrong_key_or_bad_request_does_not_switch(make_llm, status):
    llm, used, _ = make_llm(gemini=[(status, WRONG_KEY[1])], groq=[GOOD])
    with pytest.raises(LLMSetupError, match="GEMINI_API_KEY"):
        llm.ask("s", "u")
    assert used == ["gemini"]


def test_logs_have_the_reason_but_no_key_or_content(make_llm, caplog):
    caplog.set_level(logging.INFO)
    llm, _, _ = make_llm(gemini=[DOWN, DOWN], groq=[GOOD])
    llm.ask("system-text", "customer-text")
    assert "switching from gemini to groq: HTTP 503" in caplog.text
    assert "groq qwen/qwen3.8-27b" in caplog.text
    llm, _, _ = make_llm(gemini=[WRONG_KEY])
    with pytest.raises(LLMSetupError) as error:
        llm.ask("system-text", "customer-text")
    for secret in ("fake-gemini-key", "fake-groq-key", "customer-text", "SECRET-CUSTOMER-TEXT"):
        assert secret not in caplog.text + str(error.value)


def test_evaluation_waits_and_never_switches(make_llm):
    llm, used, sleeps = make_llm(patient=True, gemini=[BUSY, GOOD])
    llm.ask("s", "u")
    assert used == ["gemini", "gemini"]
    assert 8 in sleeps


def test_evaluation_stops_at_the_daily_limit(make_llm):
    llm, used, _ = make_llm(patient=True, groq=[DAY])
    with pytest.raises(LLMError, match="RequestsPerDay-FreeTier 500"):
        llm.ask("s", "u")
    assert used == ["groq"]
    assert llm.unavailable


def test_bad_json_twice_is_an_error(make_llm):
    llm, _, _ = make_llm(gemini=[NO_JSON, NO_JSON])
    with pytest.raises(LLMError, match="valid JSON"):
        llm.ask_json("s", "u", Value)


def test_empty_keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(LLMSetupError, match="GEMINI_API_KEY is empty"):
        LLM(["gemini"])
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    assert [p.name for p in LLM.with_fallback().providers] == ["gemini"]
