import re

import pytest

from src import config
from src.make_orders import make_orders
from src.store import check_return


def order(**changes):
    base = {"status": "delivered", "delivered_date": "2026-12-15", "category": "accessory", "final_sale": 0, "amount": 420}
    return base | changes


def test_orders_are_fake_and_reproducible():
    orders = make_orders()
    assert orders == make_orders()
    assert len({o["order_number"] for o in orders}) == 200
    assert len({o["phone"] for o in orders}) == 200
    assert all(re.fullmatch(r"019\d{8}", o["phone"]) for o in orders)
    assert all(o["delivered_date"] <= config.TODAY.isoformat() for o in orders)


def test_order_needs_the_right_phone(store):
    first, second = make_orders()[:2]
    assert store.find_order(first["order_number"], first["phone"])["product"] == first["product"]
    assert store.find_order(first["order_number"], second["phone"]) is None
    assert store.find_order(99999, first["phone"]) is None


def test_one_return_per_order(store):
    store.create_return(10001, "defective")
    assert store.has_return(10001)
    with pytest.raises(Exception, match="UNIQUE"):
        store.create_return(10001, "defective")


@pytest.mark.parametrize(
    ("changes", "reason", "opened", "expected"),
    [
        ({}, "changed_mind", False, "ok"),
        ({}, "changed_mind", None, "ask_opened"),
        ({}, "changed_mind", True, "opened"),
        ({}, "defective", True, "ok"),
        ({"delivered_date": "2026-12-06"}, "changed_mind", False, "ok"),  # day 14
        ({"delivered_date": "2026-12-05"}, "changed_mind", False, "too_late_changed_mind"),  # day 15
        ({"delivered_date": "2026-11-20"}, "defective", None, "ok"),  # day 30
        ({"delivered_date": "2026-11-19"}, "defective", None, "too_late_defective"),  # day 31
        ({"final_sale": 1}, "changed_mind", False, "not_returnable"),
        ({"category": "gift_card"}, "changed_mind", False, "not_returnable"),
        ({"final_sale": 1}, "defective", None, "ok"),
        ({"amount": 5000}, "defective", None, "ok"),
        ({"amount": 5001}, "defective", None, "human_review"),
        ({"status": "shipped", "delivered_date": ""}, "defective", None, "not_delivered"),
    ],
)
def test_return_rules(changes, reason, opened, expected):
    assert check_return(order(**changes), reason, opened) == expected


def test_policy_documents_match_the_rules_in_code():
    returns = (config.POLICY_DIR / "returns.md").read_text()
    refunds = (config.POLICY_DIR / "refunds.md").read_text()
    assert f"خلال {config.CHANGED_MIND_DAYS} يوم" in returns
    assert f"خلال {config.DEFECT_DAYS} يوم" in returns
    assert f"أكبر من {config.REFUND_REVIEW_LIMIT} جنيه" in refunds


def test_delivery_days_match_the_policy():
    text = (config.POLICY_DIR / "shipping_time.md").read_text()
    for low, high in set(config.DELIVERY_DAYS.values()):
        assert f"من {low} إلى {high} أيام عمل" in text
    assert {o["governorate"] for o in make_orders()} <= set(config.DELIVERY_DAYS)
