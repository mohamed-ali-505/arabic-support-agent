"""HTTP API for the chat page. Start with: uvicorn api.main:app"""

import logging
import uuid
from functools import cache

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from src.agent import Agent
from src.config import LLM_MODEL, LLM_PROVIDER
from src.llm import LLM
from src.retrieval import Retriever
from src.store import Store

logging.basicConfig(level=logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

app = FastAPI(title="Arabic support agent")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    # The server creates this id. It is random, so nobody can guess another customer's conversation.
    conversation_id: uuid.UUID | None = None


class ChatOut(BaseModel):
    conversation_id: uuid.UUID
    action: str
    reply: str
    sources: list[dict]


@cache
def get_agent() -> Agent:
    return Agent(LLM(), Retriever(), Store())


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "provider": LLM_PROVIDER, "model": LLM_MODEL}


@app.post("/chat")
def chat(body: ChatIn, agent: Agent = Depends(get_agent)) -> ChatOut:
    conversation_id = body.conversation_id or uuid.uuid4()
    result = agent.chat(str(conversation_id), body.message)
    return ChatOut(conversation_id=conversation_id, **{k: result[k] for k in ("action", "reply", "sources")})
