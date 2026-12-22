"""One small client for every provider. All of them speak the OpenAI chat format."""

import json
import os
import re
import threading
import time

import httpx

from src.config import LLM_MIN_INTERVAL, LLM_MODEL, LLM_PROVIDER, PROVIDERS


class LLMError(Exception):
    """The model could not give a usable answer."""


class LLM:
    """patient=True waits out rate limits (evaluation). patient=False gives up fast (live chat)."""

    def __init__(self, provider=LLM_PROVIDER, model=LLM_MODEL, patient=False, transport=None, sleep=time.sleep):
        settings = PROVIDERS[provider]
        self.provider, self.model, self.patient = provider, model, patient
        key = os.getenv(settings["key_name"]) if settings["key_name"] else None
        if settings["key_name"] and not key:
            raise LLMError(f"{settings['key_name']} is empty. Fill it in .env")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._http = httpx.Client(base_url=settings["base_url"], headers=headers, timeout=90, transport=transport)
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_call = 0.0
        self.waited = 0.0  # seconds spent on rate limits, removed from the measured response time
        self.calls = 0
        self.unavailable = ""  # why the provider stopped answering; the evaluation stops when this is set

    def _wait(self, seconds: float) -> None:
        if seconds > 0:
            self._sleep(seconds)
            self.waited += seconds

    def ask(self, system: str, user: str) -> str:
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        attempts = 6 if self.patient else 2
        with self._lock:  # one request at a time keeps us under the per-minute limit
            for attempt in range(attempts):
                self._wait(self._next_call - time.monotonic())
                self._next_call = time.monotonic() + LLM_MIN_INTERVAL * self.patient
                self.calls += 1
                try:
                    response = self._http.post("chat/completions", json=body)
                except httpx.HTTPError as error:
                    self.unavailable = type(error).__name__
                    delay = 2**attempt
                else:
                    if response.status_code == 200:
                        self.unavailable = ""
                        try:
                            return response.json()["choices"][0]["message"]["content"] or ""
                        except (KeyError, IndexError, ValueError) as error:
                            raise LLMError("unexpected response format") from error
                    self.unavailable = f"HTTP {response.status_code}{_quota_details(response.text)}"
                    if response.status_code not in (429, 500, 502, 503, 504) or "PerDay" in response.text:
                        break  # a wrong key or a finished daily quota will not fix itself
                    delay = _retry_delay(response) or 5 * 2**attempt
                if attempt + 1 < attempts:
                    if not self.patient and delay > 5:
                        break
                    self._wait(min(delay, 120))
        raise LLMError(self.unavailable)

    def ask_json(self, system: str, user: str, model_class):
        """Ask for JSON and validate it. One retry, because models sometimes add extra text."""
        for _ in range(2):
            text = self.ask(system, user)
            match = re.search(r"\{.*\}", text, re.DOTALL)
            try:
                return model_class.model_validate(json.loads(match.group(0)))
            except (AttributeError, ValueError):
                continue
        raise LLMError("the model did not return valid JSON")


def _quota_details(text: str) -> str:
    """Name and size of the limit from a Gemini error. Never includes the key."""
    found = re.findall(r'"(?:quotaId|quotaValue)":\s*"([\w-]+)"', text)
    return f" ({' '.join(found)})" if found else ""


def _retry_delay(response: httpx.Response) -> float | None:
    in_body = re.search(r'"retryDelay":\s*"([\d.]+)s"', response.text)
    value = in_body.group(1) if in_body else response.headers.get("retry-after", "")
    try:
        return float(value) + 1
    except ValueError:
        return None
