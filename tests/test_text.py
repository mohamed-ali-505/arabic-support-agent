import pytest

from src.text import find_order_number, find_phone, normalize


@pytest.mark.parametrize(
    ("text", "order", "phone"),
    [
        ("طلبي 10008 وموبايلي 01922633920", 10008, "01922633920"),
        ("الأوردر ١٠٠٠٩ الرقم ٠١٩٥٩٠٨١٩٣٥", 10009, "01959081935"),
        ("10010 01988220482", 10010, "01988220482"),
        ("01937643310 و 10060", 10060, "01937643310"),
        ("019 5908 1935", None, "01959081935"),
        ("+201959081935", None, "01959081935"),
        ("عندي 15000 جنيه", None, None),
        ("طلب10012", 10012, None),
        ("بقالي 3 أيام مستني", None, None),
    ],
)
def test_order_number_and_phone(text, order, phone):
    assert find_order_number(text) == order
    assert find_phone(text) == phone


def test_normalize_arabic():
    assert normalize("إرجاعُ الشَّاشة ١٤") == "ارجاع الشاشه 14"
