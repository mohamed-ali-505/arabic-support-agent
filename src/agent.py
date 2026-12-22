"""The support agent as a LangGraph flow.

understand -> policy | order_status | return_request | small_talk -> (handoff) -> end

The model labels the message and writes policy answers. Python decides identity, eligibility and limits,
and order facts are filled into fixed sentences, so the model can never invent them.
"""

import functools
import logging
import re
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from src.config import DELIVERY_DAYS, MAX_FAILED_CHECKS
from src.llm import LLMSetupError
from src.notify import notify_human
from src.prompts import ANSWER, UNDERSTAND
from src.store import check_return
from src.text import ARABIC_DIGITS, PHONE, find_order_number, find_phone

log = logging.getLogger(__name__)


class Understanding(BaseModel):
    intent: Literal[
        "policy_question", "order_status", "return_request", "needs_human", "greeting", "out_of_scope", "unclear"
    ]
    angry: bool = False
    wants_human: bool = False
    return_reason: Literal["defective", "changed_mind"] | None = None
    item_opened: bool | None = None
    search_query: str | None = ""


class PolicyAnswer(BaseModel):
    answerable: bool
    answer: str | None = ""
    source_ids: list[str] = []


class State(TypedDict, total=False):
    conversation_id: str
    message: str
    history: list[str]
    # remembered between messages
    order_number: int | None
    phone: str | None
    return_reason: str | None
    item_opened: bool | None
    pending: str | None  # request that waits for missing details
    failed_checks: int
    unclear_count: int
    # result of this message
    intent: str
    search_query: str
    handoff_reason: str | None
    action: str
    reply: str
    sources: list[dict]
    retrieved: list[str]


STATUS_TEXT = {
    "processing": "طلبك رقم {order_number} ({product}) لسه بيتجهز ومخرجش للشحن.",
    "shipped": "طلبك رقم {order_number} ({product}) خرج للشحن.",
    "delivered": "طلبك رقم {order_number} ({product}) اتسلم يوم {delivered_date}.",
    "cancelled": "طلبك رقم {order_number} ({product}) ملغي. لو محتاج تفاصيل أكتر، قولي أحولك لموظف.",
}
REFUSAL_TEXT = {
    "not_delivered": "مينفعش نعمل إرجاع لطلب لسه متسلمش.",
    "too_late_changed_mind": "للأسف عدى أكتر من 14 يوم على الاستلام، فمينفعش إرجاع بسبب تغيير الرأي.",
    "too_late_defective": "للأسف عدى أكتر من 30 يوم على الاستلام، فمينفعش إرجاع. لو الجهاز لسه في الضمان، ممكن نصلحه.",
    "not_returnable": "للأسف المنتج ده من المنتجات اللي مبترجعش بسبب تغيير الرأي.",
    "opened": "للأسف الإرجاع بسبب تغيير الرأي لازم تكون العلبة متفتحتش.",
}
RETURN_SOURCES = {"not_returnable": ("non_returnable", "منتجات لا تُرجع")}
HANDOFF_TEXT = {
    "angry": "حقك علينا، آسفين على اللي حصل. حولت كلامك لموظف يتابع معاك بنفسه.",
    "refund_review": "طلبك محتاج مراجعة موظف لأن المبلغ أكبر من 5000 جنيه. حولته للمراجعة، ومفيش إرجاع اتأكد لسه.",
    "system_error": "حصلت مشكلة عندنا ومقدرتش أكمل طلبك. حولتك لموظف يتابع معاك.",
}
HANDOFF_DEFAULT = "حولتك لموظف من خدمة العملاء وهيتابع معاك. المواعيد من السبت للخميس، من 10 الصبح لـ 8 بالليل."
SMALL_TALK = {
    "greeting": ("greeting", "أهلًا بيك! أقدر أساعدك في الشحن والإرجاع والضمان والدفع، أو أتابع طلبك."),
    "out_of_scope": ("out_of_scope", "مقدرش أساعد في ده. أقدر أساعدك في طلبك أو في سياسات الشحن والإرجاع والضمان والدفع."),
    "unclear": ("clarify", "معلش مفهمتش قصدك. ممكن توضحلي أكتر؟"),
}


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", text.translate(ARABIC_DIGITS).replace(",", "")))


def safe(node):
    """If anything breaks (model, database, search), a human takes over instead of guessing."""

    @functools.wraps(node)
    def wrapper(self, state):
        try:
            return node(self, state)
        except LLMSetupError:
            raise  # wrong key or bad request: the owner must see and fix it
        except Exception as error:
            log.error("%s failed: %s", node.__name__, type(error).__name__)  # no message: it may hold customer text
            return {"handoff_reason": "system_error"}

    return wrapper


class Agent:
    def __init__(self, llm, retriever, store, notify=notify_human):
        self.llm, self.retriever, self.store, self.notify = llm, retriever, store, notify
        graph = StateGraph(State)
        for name in ("understand", "policy", "order_status", "return_request", "small_talk", "handoff"):
            graph.add_node(name, getattr(self, f"_{name}"))
        graph.add_edge(START, "understand")
        graph.add_conditional_edges("understand", self._route)
        for name in ("policy", "order_status", "return_request", "small_talk"):
            graph.add_conditional_edges(name, lambda s: "handoff" if s.get("handoff_reason") else END, ["handoff", END])
        graph.add_edge("handoff", END)
        # shortcut: memory is lost on restart, use a SQLite checkpointer when conversations must survive it
        self.graph = graph.compile(checkpointer=InMemorySaver())

    def chat(self, conversation_id: str, message: str) -> dict:
        config = {"configurable": {"thread_id": conversation_id}}
        old = self.graph.get_state(config).values
        state = self.graph.invoke(
            {
                "conversation_id": conversation_id,
                "message": message,
                "handoff_reason": None,
                "sources": [],
                "retrieved": [],
                "action": "",
                "reply": "",
            },
            config,
        )
        history = [*old.get("history", []), f"customer: {message}", f"assistant: {state['reply']}"]
        self.graph.update_state(config, {"history": history[-8:]}, as_node="handoff")
        return {key: state.get(key) for key in ("action", "reply", "sources", "retrieved", "handoff_reason")}

    # --- nodes ---

    @safe
    def _understand(self, state: State) -> dict:
        message = state["message"]
        update: State = {}
        order_number, phone = find_order_number(message), find_phone(message)
        if phone:
            update["phone"] = phone
        if order_number and order_number != state.get("order_number"):
            # A different order starts fresh. Details of the old one must not leak into it.
            update |= {"order_number": order_number, "return_reason": None, "item_opened": None}

        conversation = "\n".join([*state.get("history", []), f"customer (LAST message): {message}"])
        result = self.llm.ask_json(
            UNDERSTAND, f"<conversation>\n{conversation.replace('<', ' ')}\n</conversation>", Understanding
        )
        intent = result.intent
        if state.get("pending") and intent in ("unclear", "greeting") and (order_number or phone):
            intent = state["pending"]  # the customer only sent the number we asked for
        update |= {"intent": intent, "search_query": result.search_query or message}
        if result.return_reason:
            update["return_reason"] = result.return_reason
        if result.item_opened is not None:
            update["item_opened"] = result.item_opened
        if intent != "unclear":
            update["unclear_count"] = 0

        if result.wants_human:
            update["handoff_reason"] = "customer_asked"
        elif result.angry:
            update["handoff_reason"] = "angry"
        elif intent == "needs_human":
            update["handoff_reason"] = "staff_action"
        return update

    def _route(self, state: State) -> Literal["policy", "order_status", "return_request", "small_talk", "handoff"]:
        if state.get("handoff_reason"):
            return "handoff"
        names = {"policy_question": "policy", "order_status": "order_status", "return_request": "return_request"}
        return names.get(state["intent"], "small_talk")

    @safe
    def _policy(self, state: State) -> dict:
        chunks = self.retriever.search(state["search_query"])
        update = {"retrieved": [c["doc"] for c in chunks]}
        passages = "\n".join(f"[{c['id']}] {c['text']}" for c in chunks)
        question = state["search_query"].replace("<", " ")
        result = self.llm.ask_json(
            ANSWER, f"<policies>\n{passages}\n</policies>\n<question>{question}</question>", PolicyAnswer
        )
        used = [c for c in chunks if c["id"] in result.source_ids]
        if not (result.answerable and result.answer and used):
            return update | {"handoff_reason": "no_answer_in_policies"}
        allowed = numbers(" ".join(c["text"] for c in used) + question)
        if not numbers(result.answer) <= allowed:
            return update | {"handoff_reason": "unsupported_number"}
        sources = list({c["doc"]: {"doc": c["doc"], "title": c["title"]} for c in used}.values())
        return update | {"action": "policy_answer", "reply": result.answer, "sources": sources}

    @safe
    def _order_status(self, state: State) -> dict:
        order, update = self._identify(state, "order_status")
        if not order:
            return update
        reply = STATUS_TEXT[order["status"]].format(**order)
        if order["status"] in ("processing", "shipped"):
            low, high = DELIVERY_DAYS[order["governorate"]]
            reply += f" اتأكد يوم {order['order_date']}، والتوصيل بياخد من {low} لـ {high} أيام عمل."
        return update | {"action": "order_status", "reply": reply}

    @safe
    def _return_request(self, state: State) -> dict:
        order, update = self._identify(state, "return_request")
        if not order:
            return update
        if self.store.has_return(order["order_number"]):
            reply = f"في طلب إرجاع متسجل بالفعل للطلب رقم {order['order_number']}، والمندوب هيتواصل معاك."
            return update | {"action": "refuse_return", "reply": reply}
        reason = state.get("return_reason")
        # Without a reason, check the best case first: no need to ask if it is impossible anyway.
        decision = check_return(order, reason or "defective", state.get("item_opened"))
        if decision in REFUSAL_TEXT:
            doc, title = RETURN_SOURCES.get(decision, ("returns", "إرجاع المنتجات"))
            return update | {
                "action": "refuse_return",
                "reply": REFUSAL_TEXT[decision],
                "sources": [{"doc": doc, "title": title}],
            }
        if not reason:
            reply = "إيه سبب الإرجاع؟ المنتج فيه عيب، ولا غيرت رأيك؟"
            return update | {"action": "ask_info", "reply": reply, "pending": "return_request"}
        if decision == "ask_opened":
            reply = "العلبة اتفتحت ولا لسه مقفولة؟"
            return update | {"action": "ask_info", "reply": reply, "pending": "return_request"}
        if decision == "human_review":
            return update | {"handoff_reason": "refund_review"}
        self.store.create_return(order["order_number"], reason)
        reply = f"سجلت طلب إرجاع للطلب رقم {order['order_number']} ({order['product']}). المندوب هيستلمه خلال 3 أيام عمل."
        if reason == "changed_mind":
            reply += " مصاريف الاستلام 60 جنيه."
        return update | {"action": "create_return", "reply": reply, "sources": [{"doc": "returns", "title": "إرجاع المنتجات"}]}

    @safe
    def _small_talk(self, state: State) -> dict:
        if state["intent"] == "unclear":
            count = state.get("unclear_count", 0) + 1
            if count >= 2:
                return {"unclear_count": 0, "handoff_reason": "unclear_twice"}
            return {"unclear_count": count, "action": "clarify", "reply": SMALL_TALK["unclear"][1]}
        action, reply = SMALL_TALK[state["intent"]]
        return {"action": action, "reply": reply}

    def _handoff(self, state: State) -> dict:
        reason = state["handoff_reason"]
        try:
            last_message = PHONE.sub("[phone]", state["message"].translate(ARABIC_DIGITS))
            details = (state["conversation_id"], reason, state.get("order_number"), last_message)
            handoff_id = self.store.add_handoff(*details)
            if self.notify(handoff_id, *details):
                self.store.mark_notified(handoff_id)
        except Exception as error:  # the customer must still get an answer
            log.error("handoff was not saved: %s", type(error).__name__)
            return {"action": "handoff", "pending": None, "reply": "حصلت مشكلة عندنا. من فضلك كلمنا تاني بعد شوية."}
        return {"action": "handoff", "pending": None, "reply": HANDOFF_TEXT.get(reason, HANDOFF_DEFAULT)}

    # --- identity ---

    def _identify(self, state: State, request: str) -> tuple[dict | None, dict]:
        """The only way to reach an order: the number and the phone must match in the database."""
        order_number, phone = state.get("order_number"), state.get("phone")
        if not order_number or not phone:
            missing = " و".join(
                [*(["رقم الطلب"] if not order_number else []), *(["رقم الموبايل المسجل عليه"] if not phone else [])]
            )
            return None, {"action": "ask_info", "reply": f"من فضلك ابعتلي {missing}.", "pending": request}
        order = self.store.find_order(order_number, phone)
        if order:
            return order, {"failed_checks": 0, "pending": None}
        failed = state.get("failed_checks", 0) + 1
        if failed >= MAX_FAILED_CHECKS:
            return None, {"failed_checks": 0, "handoff_reason": "identity_check_failed"}
        reply = "رقم الطلب ورقم الموبايل مش متطابقين عندنا. راجعهم وابعتهم تاني."
        return None, {"action": "identity_failed", "reply": reply, "failed_checks": failed, "pending": request}
