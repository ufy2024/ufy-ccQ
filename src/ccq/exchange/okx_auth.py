"""OKX API v5 HMAC-SHA256 authentication."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import UTC, datetime


class OKXAuth:
    """Generates authentication headers for OKX API v5 requests."""

    def __init__(self, api_key: str, secret_key: str, passphrase: str) -> None:
        self._api_key = api_key
        self._secret_key = secret_key
        self._passphrase = passphrase

    def headers(
        self,
        method: str,
        request_path: str,
        body: str = "",
        simulated: bool = False,
    ) -> dict[str, str]:
        """Build authenticated headers for an OKX API request.

        Args:
            method: HTTP method (GET, POST, etc.)
            request_path: API path (e.g. /api/v5/market/ticker)
            body: Request body string (empty for GET)
            simulated: If True, adds x-simulated-trading header
        """
        timestamp = self._get_timestamp()
        signature = self._sign(timestamp, method.upper(), request_path, body)

        hdrs = {
            "OK-ACCESS-KEY": self._api_key,
            "OK-ACCESS-SIGN": signature,
            "OK-ACCESS-TIMESTAMP": timestamp,
            "OK-ACCESS-PASSPHRASE": self._passphrase,
            "Content-Type": "application/json",
        }
        if simulated:
            hdrs["x-simulated-trading"] = "1"
        return hdrs

    def ws_login_params(self) -> dict[str, str]:
        """Generate parameters for WebSocket login."""
        timestamp = str(int(datetime.now(UTC).timestamp()))
        sign = self._sign_ws(timestamp)
        return {
            "apiKey": self._api_key,
            "passphrase": self._passphrase,
            "timestamp": timestamp,
            "sign": sign,
        }

    def _sign(self, timestamp: str, method: str, request_path: str, body: str) -> str:
        prehash = timestamp + method + request_path + body
        mac = hmac.new(
            self._secret_key.encode("utf-8"),
            prehash.encode("utf-8"),
            hashlib.sha256,
        )
        return base64.b64encode(mac.digest()).decode("utf-8")

    def _sign_ws(self, timestamp: str) -> str:
        prehash = timestamp + "GET" + "/users/self/verify"
        mac = hmac.new(
            self._secret_key.encode("utf-8"),
            prehash.encode("utf-8"),
            hashlib.sha256,
        )
        return base64.b64encode(mac.digest()).decode("utf-8")

    @staticmethod
    def _get_timestamp() -> str:
        return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
