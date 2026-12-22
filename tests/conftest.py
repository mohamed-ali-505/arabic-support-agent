import json

import pytest

from src.agent import Agent
from src.llm import LLMError
from src.retrieval import Retriever
from src.store import Store


class FakeLLM:
    """Gives prepared answers, so the tests need no key, no network and no model."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def ask_json(self, system, user, model_class):
        self.prompts.append(user)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return model_class.model_validate(json.loads(json.dumps(answer)))


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "test.db")


@pytest.fixture
def make_agent(store):
    def make(*answers, notify=lambda *_: True):
        # Keyword search needs no embedding model.
        return Agent(FakeLLM(*answers), Retriever("keyword"), store, notify=notify)

    return make


@pytest.fixture
def model_down():
    return LLMError("HTTP 503")
