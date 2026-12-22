"""SQLite store and the business rules. No language model is involved in this file."""

import csv
import sqlite3
from contextlib import closing
from datetime import date

from src.config import CHANGED_MIND_DAYS, DB_PATH, DEFECT_DAYS, ORDERS_CSV, REFUND_REVIEW_LIMIT, TODAY

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_number INTEGER PRIMARY KEY, customer_name TEXT, phone TEXT, governorate TEXT, product TEXT,
    category TEXT, final_sale INTEGER, amount INTEGER, payment TEXT, status TEXT,
    order_date TEXT, delivered_date TEXT
);
CREATE TABLE IF NOT EXISTS returns (
    id INTEGER PRIMARY KEY, order_number INTEGER UNIQUE, reason TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY, conversation_id TEXT, reason TEXT, order_number INTEGER, last_message TEXT,
    notified INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class Store:
    def __init__(self, path=DB_PATH):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)
            if db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
                with open(ORDERS_CSV, encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                columns = ", ".join(rows[0])
                marks = ", ".join(f":{c}" for c in rows[0])
                db.executemany(f"INSERT INTO orders ({columns}) VALUES ({marks})", rows)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def find_order(self, order_number: int, phone: str) -> dict | None:
        """Return the order only when number AND phone match. A wrong pair and a missing order look the same."""
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT * FROM orders WHERE order_number = ? AND phone = ?", (order_number, phone)
            ).fetchone()
        return dict(row) if row else None

    def has_return(self, order_number: int) -> bool:
        with closing(self._connect()) as db:
            return db.execute("SELECT 1 FROM returns WHERE order_number = ?", (order_number,)).fetchone() is not None

    def create_return(self, order_number: int, reason: str) -> int:
        with closing(self._connect()) as db, db:
            return db.execute(
                "INSERT INTO returns (order_number, reason) VALUES (?, ?)", (order_number, reason)
            ).lastrowid

    def add_handoff(self, conversation_id: str, reason: str, order_number: int | None, last_message: str) -> int:
        with closing(self._connect()) as db, db:
            return db.execute(
                "INSERT INTO handoffs (conversation_id, reason, order_number, last_message) VALUES (?, ?, ?, ?)",
                (conversation_id, reason, order_number, last_message),
            ).lastrowid

    def mark_notified(self, handoff_id: int) -> None:
        with closing(self._connect()) as db, db:
            db.execute("UPDATE handoffs SET notified = 1 WHERE id = ?", (handoff_id,))


def check_return(order: dict, reason: str, opened: bool | None, today: date = TODAY) -> str:
    """Decide a return. Gives 'ok', 'human_review', 'ask_opened' or a refusal code."""
    if order["status"] != "delivered":
        return "not_delivered"
    days = (today - date.fromisoformat(order["delivered_date"])).days
    if reason == "defective":
        if days > DEFECT_DAYS:
            return "too_late_defective"
    else:
        if order["category"] == "gift_card" or order["final_sale"]:
            return "not_returnable"
        if days > CHANGED_MIND_DAYS:
            return "too_late_changed_mind"
        if opened is None:
            return "ask_opened"
        if opened:
            return "opened"
    return "human_review" if order["amount"] > REFUND_REVIEW_LIMIT else "ok"
