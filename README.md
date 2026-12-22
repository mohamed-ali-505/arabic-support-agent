# Arabic Support Agent

A customer support agent that understands Egyptian Arabic, spelling mistakes and Franco-Arabic, for a fictional online electronics store. It answers policy questions with their source, checks order status, registers returns, and hands over to a human when it should not decide.

**The model understands and writes. Plain Python decides.** Identity checks, return eligibility and refund limits never depend on the language model.

> Every customer, order, phone and policy here is invented. "Sharara Store" is not a real company.

## How it works

```mermaid
flowchart LR
    U[Customer message] --> A[Understand: model labels the request, Python reads the numbers]
    A -->|policy question| P[Search policies, model writes, Python checks numbers and source]
    A -->|order status| O[Python matches order and phone]
    A -->|return| R[Python matches order and phone, then applies the return rules]
    A -->|greeting, off-topic, unclear| S[Fixed reply]
    A -->|angry or asks for a person| H[Human handoff]
    P -->|no answer or invented number| H
    R -->|refund above 5000 EGP| H
    O -->|3 wrong checks| H
    H --> D[(SQLite)]
    H --> N[n8n notifies a human]
```

| Decision | Who makes it |
|---|---|
| What the customer wants, the return reason, whether they are angry | Model |
| Order number and phone in the message | Python rules |
| Whether this person may see this order | Python: number and phone must match in SQLite |
| Whether a return is allowed, and whether a human must approve it | Python ([`check_return`](src/store.py)) |
| Text of a policy answer | Model, from the retrieved passages only |
| Text about an order or a return | Fixed sentences filled from the database |

## Quick start

Needs Python 3.12 or newer.

```bash
./setup.sh
```

Write your free keys in `.env` (`GEMINI_API_KEY`, `GROQ_API_KEY`), then:

```bash
./run.sh
```

Chat page: http://localhost:8501. API docs: http://localhost:8000/docs. With Docker, use `docker compose up --build` after creating `.env`.

Try the fake order `10008` with the phone `01922633920`.

## Models

| Role | Provider | Model |
|---|---|---|
| Primary | Gemini API, free tier | `gemini-3.5-flash-lite` |
| Fallback | Groq, free plan | `qwen/qwen3.8-27b` |

- All model calls go through [`src/llm.py`](src/llm.py). `LLM_PRIMARY` and `LLM_FALLBACK` in `.env` choose the order. `ollama_local` is also accepted.
- Rate limit, timeout or server error: one short retry, then the fallback. If both fail, the customer goes to a human.
- Wrong key or bad request: no switching. The error names the line to fix.
- Logs hold the provider, model, time and reason for switching. They never hold keys or messages.
- Keep billing off in both accounts. On the Gemini free tier, Google may use the content to improve its products, so do not send real customer data.

## Search

44 separate questions, including typos and Franco-Arabic ([`reports/retrieval.json`](reports/retrieval.json)):

| Method | Right policy first | Right policy in first 4 |
|---|---|---|
| Keyword (BM25) | 36.4% | 59.1% |
| **Vector (multilingual E5 small, Chroma)** | **59.1%** | **86.4%** |
| Hybrid | 56.8% | 79.5% |

Hybrid lost to vector search: Egyptian words often differ from the formal words in the policies, so keyword matches added noise. Raw Franco-Arabic is weak with every method, so the agent first rewrites the question in Arabic letters.

## Evaluation

Not run yet. The 40 development and 80 final messages are written and frozen in `eval/`. `python -m eval.run --plan` shows how many model calls each part needs.

## Human handoff with n8n

Import [`automation/n8n_handoff.json`](automation/n8n_handoff.json), publish it, and set `HANDOFF_WEBHOOK_URL=http://localhost:5678/webhook/support-handoff`. Tested on n8n 2.8.4 with [`automation/mock_endpoint.py`](automation/mock_endpoint.py), including a failed notification. The handoff is saved in SQLite first, so nothing is lost if n8n is down. Phone numbers are removed from the message.

## Tests

```bash
.venv/bin/python -m pytest -q
```

They use fake models and need no key and no network. GitHub Actions runs the same command.

## Limitations

- All data is invented, and one person wrote the test messages. Real customers will be harder.
- Dates are fixed: "today" is 2026-12-20, so results can be reproduced.
- Order number plus phone is a light identity check. A real store should add a one-time code and limit attempts per order, not only per conversation.
- The number check blocks invented digits. It does not catch a wrong statement without digits.
- Conversation memory is lost when the API restarts.
- The n8n webhook has no authentication. Keep it on a private network or add a header check.
- The Groq model is marked "preview" by Groq and may be removed.

## Credits

Inspired by [arabic-multiagent-support](https://github.com/IyadKouloughli/arabic-multiagent-support) by Iyad Kouloughli (MIT). No code, data or tests were copied. Embeddings: [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT).
