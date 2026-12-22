import httpx
from streamlit.testing.v1 import AppTest

from src.config import ROOT


def test_chat_page_shows_reply_source_and_survives_a_dead_api(monkeypatch):
    answers = [
        {"conversation_id": "1", "action": "policy_answer", "reply": "من 2 لـ 3 أيام", "sources": [{"doc": "d", "title": "مدة الشحن"}]},
        httpx.ConnectError("down"),
    ]

    def post(url, **_):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json=answer, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    page = AppTest.from_file(str(ROOT / "app" / "views" / "chat.py"), default_timeout=60).run()
    page.chat_input[0].set_value("الشحن كام يوم؟").run()
    assert "من 2 لـ 3 أيام" in [t.value for t in page.text]
    assert "المصدر: مدة الشحن" in [c.value for c in page.caption]
    page.chat_input[0].set_value("تاني").run()
    assert "مش قادر أوصل" in page.text[-1].value
    assert not page.exception


def test_results_page_opens():
    assert not AppTest.from_file(str(ROOT / "app" / "views" / "results.py"), default_timeout=60).run().exception
