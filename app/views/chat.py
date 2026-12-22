import os

import httpx
import streamlit as st

API_URL = os.getenv("API_URL") or "http://localhost:8000"
WELCOME = "أهلًا بيك في متجر شرارة. اسألني عن الشحن والإرجاع والضمان، أو ابعت رقم طلبك ورقم موبايلك."

st.markdown(
    "<style>[data-testid='stChatMessageContent'], [data-testid='stChatMessageContent'] [data-testid='stCaptionContainer'], [data-testid='stChatInput'] textarea"
    "{direction: rtl; text-align: right;}</style>",
    unsafe_allow_html=True,
)
st.title("Customer support")
st.caption("Fictional store. Every customer, order and policy here is invented. Do not enter real personal data.")

st.session_state.setdefault("messages", [{"role": "assistant", "text": WELCOME}])
if st.button("New conversation"):
    st.session_state.messages = [{"role": "assistant", "text": WELCOME}]
    st.session_state.pop("conversation_id", None)


def show(message: dict) -> None:
    avatar = ":material/support_agent:" if message["role"] == "assistant" else ":material/person:"
    with st.chat_message(message["role"], avatar=avatar):
        st.text(message["text"])  # plain text: nothing from a message is rendered as HTML or Markdown
        if message.get("sources"):
            st.caption("المصدر: " + "، ".join(s["title"] for s in message["sources"]))
        if message.get("action") == "handoff":
            st.caption("تم التحويل لموظف")


for message in st.session_state.messages:
    show(message)

# The box is locked while a reply is loading: a second message would cancel the first reply.
waiting = st.session_state.messages[-1]["role"] == "user"
text = st.chat_input("اكتب رسالتك", max_chars=1000, disabled=waiting)
if text:
    st.session_state.messages.append({"role": "user", "text": text})
    st.rerun()

if waiting:
    body = {"message": st.session_state.messages[-1]["text"], "conversation_id": st.session_state.get("conversation_id")}
    reply = {"role": "assistant"}
    try:
        with st.spinner("لحظة واحدة"):
            response = httpx.post(f"{API_URL}/chat", json=body, timeout=150)
        if response.status_code == 503:  # setup problem, for example a wrong key
            reply["text"] = response.json()["detail"]
        else:
            answer = response.raise_for_status().json()
            st.session_state.conversation_id = answer["conversation_id"]
            reply |= {"text": answer["reply"], "action": answer["action"], "sources": answer["sources"]}
    except httpx.HTTPError:
        reply["text"] = "مش قادر أوصل للخدمة دلوقتي. جرب تاني بعد شوية."
    st.session_state.messages.append(reply)
    st.rerun()
