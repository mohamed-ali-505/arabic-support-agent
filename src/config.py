"""Settings and business rules. The rules here must match the policy documents (tests check this)."""

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

POLICY_DIR = ROOT / "data" / "policies"
ORDERS_CSV = ROOT / "data" / "orders.csv"
DB_PATH = Path(os.getenv("DB_PATH") or ROOT / "data" / "store.db")
INDEX_DIR = ROOT / "data" / "index"

# The orders are fake and have fixed dates, so "today" is fixed too. Results stay reproducible.
TODAY = date(2026, 12, 20)

CHANGED_MIND_DAYS = 14
DEFECT_DAYS = 30
REFUND_REVIEW_LIMIT = 5000  # EGP. Above this, a human approves the return.
DELIVERY_DAYS = {  # working days, by governorate used in the orders
    **dict.fromkeys(["القاهرة", "الجيزة"], (2, 3)),
    **dict.fromkeys(["الإسكندرية", "الدقهلية", "الغربية", "بورسعيد"], (3, 5)),
    **dict.fromkeys(["أسيوط", "سوهاج", "البحر الأحمر"], (5, 7)),
}
MAX_FAILED_CHECKS = 3  # wrong order/phone pairs in one conversation before a human takes over

# interval: seconds between calls during an evaluation, to stay under the free requests-per-minute limit.
PROVIDERS = {
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_name": "GEMINI_API_KEY",
        "model": "gemini-3.5-flash-lite",
        "interval": 5,
        "options": {},
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_name": "GROQ_API_KEY",
        "model": "qwen/qwen3.8-27b",
        "interval": 7,  # free plan: 10 requests per minute
        "options": {"reasoning_effort": "none"},
    },
    "ollama_local": {
        "base_url": os.getenv("OLLAMA_LOCAL_URL") or "http://localhost:11434/v1",
        "key_name": None,
        "model": "gemma4:e2b",
        "interval": 0,
        "options": {},
    },
}
LLM_PRIMARY = os.getenv("LLM_PRIMARY") or "gemini"
LLM_FALLBACK = os.getenv("LLM_FALLBACK") or None
HANDOFF_WEBHOOK_URL = os.getenv("HANDOFF_WEBHOOK_URL") or ""
