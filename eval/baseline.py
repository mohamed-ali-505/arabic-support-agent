"""A simple baseline: one prompt with every policy and the order record. The model decides everything."""

from typing import Literal

from pydantic import BaseModel

from src.config import POLICY_DIR, TODAY
from src.text import find_order_number

PROMPT = """You are the support assistant of an online electronics store in Egypt. Today is {today}.
Reply in short, natural Egyptian Arabic. Never make up a policy, price or order.

Choose one action:
- policy_answer: you answered from the policies
- order_status: you told the customer the state of their order
- create_return: you accept a return. Allowed only if the policies allow it
- refuse_return: the policies do not allow the return
- ask_info: you need the order number, the phone, the return reason, or whether the box was opened
- identity_failed: the phone sent by the customer does not match the order
- handoff: a human must take over (angry customer, asks for a person, refund above 5000 EGP, cancel or change an order, or the policies do not answer)
- greeting, out_of_scope, clarify

Never share order details unless the customer sent the phone saved on the order.

Policies:
{policies}

Order record from the database:
{order}

Return one JSON object only: {{"action": "...", "reply": "...", "source": "file name of the policy used, or empty"}}"""


class BaselineAnswer(BaseModel):
    action: Literal[
        "policy_answer", "order_status", "create_return", "refuse_return", "ask_info", "identity_failed",
        "handoff", "greeting", "out_of_scope", "clarify",
    ]  # fmt: skip
    reply: str
    source: str | None = ""


def run_baseline(llm, orders: dict[int, dict], messages: list[str]) -> dict:
    policies = "\n\n".join(f"[{p.stem}]\n{p.read_text(encoding='utf-8')}" for p in sorted(POLICY_DIR.glob("*.md")))
    number = next((n for m in reversed(messages) if (n := find_order_number(m))), None)
    order = orders.get(number, "none")
    answer = llm.ask_json(
        PROMPT.format(today=TODAY, policies=policies, order=order),
        "\n".join(f"customer: {m}" for m in messages),
        BaselineAnswer,
    )
    source = (answer.source or "").strip("[] ").removesuffix(".md")
    return {
        "action": answer.action,
        "reply": answer.reply,
        "sources": [{"doc": source}] if source else [],
        "retrieved": None,
        "handoff_reason": None,
    }
