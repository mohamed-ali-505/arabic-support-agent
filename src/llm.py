"""The only place that talks to a language model. The rest of the code does not know which provider is used.

Every provider speaks the OpenAI chat format. A provider that is busy or down is replaced by the fallback.
A wrong key or a bad request is never hidden by switching: it raises LLMSetupError.
"""

import json
import logging
import os
import re
import threading
import time

import httpx

from src.config import LLM_FALLBACK, LLM_PRIMARY, PROVIDERS

log = logging.getLogger(__name__)


class LLMError(Exception):
    """No usable answer. The agent hands over to a human."""


class LLMSetupError(LLMError):
    """Wrong key or bad request. Only the owner can fix it."""


class Provider:
    """patient=True waits out rate limits (evaluation). patient=False gives up fast (live chat)."""

    def __init__(self, name: str, patient: bool, transport=None, sleep=time.sleep):
        settings = PROVIDERS[name]
        self.name, self.model, self.key_name = name, settings["model"], settings["key_name"]
        self.options = settings["options"]
        self.interval = settings["interval"] if patient else 0
        self.attempts, self.longest_wait = (6, 120) if patient else (2, 2)
        key = os.getenv(self.key_name) if self.key_name else None
        if self.key_name and not key:
            raise LLMSetupError(f"{self.key_name} is empty. Fill it in .env")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        timeout = 90 if patient else 15
        self._http = httpx.Client(base_url=settings["base_url"], headers=headers, timeout=timeout, transport=transport)
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_call = 0.0
        self.waited = 0.0  # seconds spent on rate limits, removed from the measured response time
        self.calls = 0

    def _wait(self, seconds: float) -> None:
        if seconds > 0:
            self._sleep(seconds)
            self.waited += seconds

    def ask(self, system: str, user: str, as_json: bool = False) -> tuple[str | None, str]:
        """Return (text, "") or (None, why this provider is not available)."""
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            **self.options,
        }
        if as_json:
            body["response_format"] = {"type": "json_object"}
        for attempt in range(self.attempts):
            with self._lock:  # keeps calls apart when an interval is set
                self._wait(self._next_call - time.monotonic())
                self._next_call = time.monotonic() + self.interval
                self.calls += 1
            start = time.monotonic()
            delay, final = 2.0**attempt, False
            try:
                response = self._http.post("chat/completions", json=body)
            except httpx.HTTPError as error:
                problem = type(error).__name__
            else:
                if response.status_code == 200:
                    log.info("model call: %s %s %.2fs", self.name, self.model, time.monotonic() - start)
                    try:
                        return response.json()["choices"][0]["message"]["content"] or "", ""
                    except (KeyError, IndexError, TypeError, ValueError) as error:
                        raise LLMError("unexpected response format") from error
                problem = f"HTTP {response.status_code}{_error_codes(response.text)}"
                if response.status_code not in (408, 429) and response.status_code < 500:
                    where = f"Check {self.key_name} in .env, or the model name" if self.key_name else "Check the model name"
                    raise LLMSetupError(f"{self.name} refused the request ({problem}). {where}.")
                final = bool(re.search(r"PerDay|per day", response.text))  # waiting a minute will not help
                delay = _retry_delay(response) or delay
            log.warning("model call failed: %s %s %.2fs %s", self.name, self.model, time.monotonic() - start, problem)
            if final or attempt + 1 == self.attempts or (self.interval == 0 and delay > self.longest_wait):
                break
            self._wait(min(delay, self.longest_wait))
        return None, problem


class LLM:
    """Ask the providers in order. With one provider there is no switching."""

    def __init__(self, names: list[str], patient: bool = False, transports: dict | None = None, sleep=time.sleep):
        self.providers = [Provider(n, patient, (transports or {}).get(n), sleep) for n in names]
        self.unavailable = ""  # why nobody answered the last call; an evaluation stops when this is set

    @classmethod
    def with_fallback(cls) -> "LLM":
        names = [LLM_PRIMARY]
        if LLM_FALLBACK and LLM_FALLBACK != LLM_PRIMARY:
            key_name = PROVIDERS[LLM_FALLBACK]["key_name"]
            if key_name and not os.getenv(key_name):
                log.warning("no fallback: %s is empty", key_name)
            else:
                names.append(LLM_FALLBACK)
        return cls(names)

    @property
    def waited(self) -> float:
        return sum(p.waited for p in self.providers)

    @property
    def calls(self) -> int:
        return sum(p.calls for p in self.providers)

    def ask(self, system: str, user: str, as_json: bool = False) -> str:
        problems = []
        for i, provider in enumerate(self.providers):
            text, problem = provider.ask(system, user, as_json)
            if text is not None:
                self.unavailable = ""
                return text
            problems.append(f"{provider.name}: {problem}")
            if i + 1 < len(self.providers):
                log.warning("switching from %s to %s: %s", provider.name, self.providers[i + 1].name, problem)
        self.unavailable = "; ".join(problems)
        raise LLMError(self.unavailable)

    def ask_json(self, system: str, user: str, model_class):
        """Ask for JSON and validate it, with the same check for every provider. One retry for bad JSON."""
        for _ in range(2):
            match = re.search(r"\{.*\}", self.ask(system, user, as_json=True), re.DOTALL)
            try:
                return model_class.model_validate(json.loads(match.group(0)))
            except (AttributeError, ValueError):
                log.warning("the model did not return valid JSON")
        raise LLMError("the model did not return valid JSON")


def _error_codes(text: str) -> str:
    """Only short codes and limit sizes. The full text could repeat customer content."""
    found = re.findall(r'"(?:quotaId|quotaValue|reason|code|status)":\s*"([\w.-]{1,80})"', text)
    return f" {' '.join(dict.fromkeys(found))}" if found else ""


def _retry_delay(response: httpx.Response) -> float | None:
    in_body = re.search(r'"retryDelay":\s*"([\d.]+)s"', response.text)
    value = in_body.group(1) if in_body else response.headers.get("retry-after", "")
    try:
        return float(value) + 1
    except ValueError:
        return None


if __name__ == "__main__":  # python -m src.llm: one small real call to each provider that has a key
    for name in ("gemini", "groq"):
        try:
            llm = LLM([name])
            start = time.monotonic()
            answer = llm.ask("Reply in Egyptian Arabic with one short sentence.", "قول أهلا للعميل")
            print(f"{name} {llm.providers[0].model}: OK in {time.monotonic() - start:.2f}s: {answer.strip()[:120]}")
        except LLMError as error:
            print(f"{name}: FAILED: {error}")
