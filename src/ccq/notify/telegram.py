"""Telegram Bot API notifier."""

from __future__ import annotations

import logging

import aiohttp

from ccq.notify.base import Notifier

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


class TelegramNotifier(Notifier):
    """Send notifications via Telegram Bot API."""

    def __init__(self, bot_token: str, chat_id: str) -> None:
        self._token = bot_token
        self._chat_id = chat_id

    @property
    def name(self) -> str:
        return "telegram"

    async def send(self, title: str, body: str, severity: str = "info") -> bool:
        severity_emoji = {"info": "ℹ️", "warning": "⚠️", "critical": "🚨"}.get(severity, "📌")
        text = f"{severity_emoji} *{title}*\n{body}"

        url = f"{TELEGRAM_API}/bot{self._token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "Markdown",
        }

        try:
            async with (
                aiohttp.ClientSession() as session,
                session.post(url, json=payload) as resp,
            ):
                if resp.status == 200:
                    return True
                data = await resp.text()
                logger.warning("Telegram send failed (%d): %s", resp.status, data)
                return False
        except Exception:
            logger.exception("Telegram notification error")
            return False
