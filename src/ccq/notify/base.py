"""Abstract notifier base class."""

from __future__ import annotations

from abc import ABC, abstractmethod


class Notifier(ABC):
    """Base class for notification backends."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Notifier identifier."""

    @abstractmethod
    async def send(self, title: str, body: str, severity: str = "info") -> bool:
        """Send a notification. Returns True if successful."""
