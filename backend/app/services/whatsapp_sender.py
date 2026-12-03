import re
import secrets
from dataclasses import dataclass
from typing import Any

import httpx

from backend.app.core.config import (
    WHATSAPP_API_TOKEN,
    WHATSAPP_GRAPH_API_VERSION,
    WHATSAPP_PHONE_NUMBER_ID,
)


@dataclass(frozen=True)
class WhatsAppDeliveryReceipt:
    provider: str
    status: str
    message_id: str


def _normalized_recipient(to_number: str) -> str:
    recipient = re.sub(r"\D", "", to_number)
    if not recipient:
        raise ValueError("A valid WhatsApp recipient number is required")
    return recipient


def send_whatsapp_message(to_number: str, message_body: str) -> WhatsAppDeliveryReceipt:
    if not message_body.strip():
        raise ValueError("WhatsApp message body cannot be empty")
    if len(message_body) > 2000:
        raise ValueError("WhatsApp message body cannot exceed 2000 characters")

    recipient = _normalized_recipient(to_number)
    if not WHATSAPP_API_TOKEN:
        return WhatsAppDeliveryReceipt(
            provider="sandbox",
            status="DELIVERED_SANDBOX",
            message_id=f"wamid.demo.{secrets.token_hex(12)}",
        )
    if not WHATSAPP_PHONE_NUMBER_ID:
        raise RuntimeError(
            "WHATSAPP_PHONE_NUMBER_ID is required when WHATSAPP_API_TOKEN is configured"
        )
    if not WHATSAPP_GRAPH_API_VERSION:
        raise RuntimeError("WHATSAPP_GRAPH_API_VERSION cannot be empty")

    endpoint = (
        "https://graph.facebook.com/"
        f"{WHATSAPP_GRAPH_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    try:
        response = httpx.post(
            endpoint,
            headers={"Authorization": f"Bearer {WHATSAPP_API_TOKEN}"},
            json={
                "messaging_product": "whatsapp",
                "to": recipient,
                "type": "text",
                "text": {"preview_url": False, "body": message_body},
            },
            timeout=15.0,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"WhatsApp Cloud API rejected the message (HTTP {exc.response.status_code})"
        ) from exc
    except httpx.HTTPError as exc:
        raise RuntimeError("WhatsApp Cloud API request failed") from exc

    try:
        response_data: dict[str, Any] = response.json()
        message_id = response_data["messages"][0]["id"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("WhatsApp Cloud API returned an invalid send receipt") from exc
    if not isinstance(message_id, str) or not message_id:
        raise RuntimeError("WhatsApp Cloud API returned an empty message ID")
    return WhatsAppDeliveryReceipt(
        provider="meta_cloud",
        status="ACCEPTED",
        message_id=message_id,
    )
