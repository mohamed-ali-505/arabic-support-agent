"""Create about 200 fake orders. Names, products and phones are invented.

Phones start with 019, a prefix that Egyptian mobile networks do not use.
"""

import csv
import random
from datetime import timedelta

from src.config import ORDERS_CSV, TODAY

NAMES = ["أحمد", "منى", "كريم", "سارة", "محمود", "هبة", "يوسف", "نورهان", "طارق", "دينا", "عمر", "ريهام", "حسام", "آية"]
PLACES = ["القاهرة", "الجيزة", "الإسكندرية", "الدقهلية", "الغربية", "أسيوط", "سوهاج", "البحر الأحمر", "بورسعيد"]
PRODUCTS = [  # name, category, price in EGP
    ("موبايل 128 جيجا", "device", 8900),
    ("موبايل اقتصادي 64 جيجا", "device", 4200),
    ("لابتوب 15 بوصة", "device", 24500),
    ("تابلت 10 بوصة", "device", 6700),
    ("شاشة كمبيوتر 24 بوصة", "device", 4800),
    ("سماعة بلوتوث", "accessory", 950),
    ("شاحن سريع", "accessory", 420),
    ("باور بانك", "accessory", 780),
    ("ماوس لاسلكي", "accessory", 350),
    ("كارت هدايا", "gift_card", 500),
]
STATUSES = ["processing", "shipped", "delivered", "cancelled"]


def make_orders(count: int = 200, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    phones = rng.sample(range(10_000_000, 99_999_999), count)
    orders = []
    for i in range(count):
        name, category, price = rng.choice(PRODUCTS)
        status = rng.choices(STATUSES, weights=[15, 20, 58, 7])[0]
        # Older orders are delivered; recent ones are still on the way.
        age = rng.randint(6, 60) if status == "delivered" else rng.randint(0, 5)
        order_date = TODAY - timedelta(days=age)
        delivered = order_date + timedelta(days=rng.randint(2, 6)) if status == "delivered" else None
        orders.append(
            {
                "order_number": 10001 + i,
                "customer_name": rng.choice(NAMES),
                "phone": f"019{phones[i]}",
                "governorate": rng.choice(PLACES),
                "product": name,
                "category": category,
                "final_sale": int(category != "gift_card" and rng.random() < 0.1),
                "amount": price,
                "payment": rng.choice(["cash", "card", "wallet"]) if price <= 10_000 else "card",
                "status": status,
                "order_date": order_date.isoformat(),
                "delivered_date": delivered.isoformat() if delivered else "",
            }
        )
    return orders


if __name__ == "__main__":
    rows = make_orders()
    with open(ORDERS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} orders to {ORDERS_CSV.name}")
