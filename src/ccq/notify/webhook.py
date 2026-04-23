"""Generic webhook notifier (Discord, Slack, custom)."""

from __future__ import annotations

import logging

import aiohttp

from ccq.notify.base import Notifier

logger = logging.getLogger(__name__)


class WebhookNotifier(Notifier):
    """Send notifications via generic HTTP webhook POST."""

    def __init__(self, url: str) -> None:
        self._url = url

    @property
    def name(self) -> str:
        return "webhook"

    async def send(self, title: str, body: str, severity: str = "info") -> bool:
        payload = {
            "title": title,
            "body": body,
            "severity": severity,
            # Discord-compatible format
            "content": f"**{title}**\n{body}",
        }

        try:
            async with aiohttp.ClientSession() as session, session.post(
                self._url,
                json=payload,
                headers={"Content-Type": "application/json"},
            ) as resp:
                if resp.status < 300:
                    return True
                logger.warning("Webhook send failed (%d)", resp.status)
                return False
        except Exception:
            logger.exception("Webhook notification error")
            return False
