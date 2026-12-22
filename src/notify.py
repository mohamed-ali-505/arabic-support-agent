"""Tell a human about a handoff through an n8n webhook."""

import logging

import httpx

from src.config import HANDOFF_WEBHOOK_URL

log = logging.getLogger(__name__)


def notify_human(handoff_id, conversation_id, reason, order_number, last_message, url=HANDOFF_WEBHOOK_URL) -> bool:
    """True when the webhook accepted it. A failure is safe: the handoff is already saved in SQLite."""
    if not url:
        return False
    payload = {
        "handoff_id": handoff_id,
        "conversation_id": conversation_id,
        "reason": reason,
        "order_number": order_number,
        "last_message": last_message,
    }
    try:
        return httpx.post(url, json=payload, timeout=5).is_success
    except httpx.HTTPError as error:
        log.error("handoff webhook failed: %s", type(error).__name__)
        return False
