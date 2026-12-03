from dataclasses import dataclass

from backend.app.core.config import WHATSAPP_API_TOKEN


@dataclass(frozen=True)
class WhatsAppConfiguration:
    configured: bool


def get_whatsapp_configuration() -> WhatsAppConfiguration:
    return WhatsAppConfiguration(configured=bool(WHATSAPP_API_TOKEN))
