"""HTTP API for the chat page. Start with: uvicorn api.main:app"""

import logging
import uuid
from contextlib import asynccontextmanager
from functools import cache

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.agent import Agent
from src.config import LLM_FALLBACK, LLM_PRIMARY
from src.llm import LLM, LLMSetupError
from src.retrieval import Retriever
from src.store import Store

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("src").setLevel(logging.INFO)  # provider, model, time and reason for switching


@asynccontextmanager
async def lifespan(_):
    """Build the agent once, before the first request. Two parallel first requests would build it twice."""
    try:
        get_agent()
    except LLMSetupError as error:
        logging.error("%s Then restart the API.", error)  # /chat answers with the same message
    yield


app = FastAPI(title="Arabic support agent", lifespan=lifespan)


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
    return Agent(LLM.with_fallback(), Retriever(), Store())


@app.exception_handler(LLMSetupError)
def setup_error(_, error: LLMSetupError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "primary": LLM_PRIMARY, "fallback": LLM_FALLBACK}


@app.post("/chat")
def chat(body: ChatIn, agent: Agent = Depends(get_agent)) -> ChatOut:
    conversation_id = body.conversation_id or uuid.uuid4()
    result = agent.chat(str(conversation_id), body.message)
    return ChatOut(conversation_id=conversation_id, **{k: result[k] for k in ("action", "reply", "sources")})
