from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any
from urllib.parse import urlencode

import requests

from live.config import LiveTradingConfig


def _raise_for_status(r: requests.Response) -> None:
    try:
        r.raise_for_status()
    except requests.HTTPError as exc:
        snippet = (r.text or "")[:500]
        raise requests.HTTPError(f"{exc} | body={snippet!r}", response=r) from exc


class BinanceFuturesClient:
    """Minimaler REST-Client für USDT-M Futures (Demo oder Mainnet via Base-URL)."""

    def __init__(self, config: LiveTradingConfig):
        self._config = config
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "empty-window-live/1.0"})

    def _url(self, path: str) -> str:
        return f"{self._config.futures_base_url}{path}"

    def _sign(self, query: str) -> str:
        return hmac.new(
            self._config.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def public_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        r = self._session.get(self._url(path), params=params or {}, timeout=30)
        _raise_for_status(r)
        return r.json()

    def signed_request(self, method: str, path: str, params: dict[str, Any]) -> Any:
        p = {k: v for k, v in params.items() if v is not None}
        p["timestamp"] = int(time.time() * 1000)
        p["recvWindow"] = self._config.recv_window_ms
        query = urlencode(p, doseq=True)
        signature = self._sign(query)
        full_query = f"{query}&signature={signature}"
        headers = {"X-MBX-APIKEY": self._config.api_key}
        url = self._url(path)
        if method.upper() == "GET":
            r = self._session.get(f"{url}?{full_query}", headers=headers, timeout=30)
        elif method.upper() == "POST":
            r = self._session.post(
                url,
                data=full_query,
                headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
                timeout=30,
            )
        elif method.upper() == "DELETE":
            r = self._session.delete(f"{url}?{full_query}", headers=headers, timeout=30)
        else:
            raise ValueError(method)
        if r.status_code == 429:
            time.sleep(1.0)
        _raise_for_status(r)
        if not r.text:
            return {}
        return r.json()

    def exchange_info(self) -> dict[str, Any]:
        return self.public_get("/fapi/v1/exchangeInfo", {})

    def klines(self, symbol: str, interval: str, limit: int = 3) -> list[list[Any]]:
        raw = self.public_get(
            "/fapi/v1/klines",
            {"symbol": symbol, "interval": interval, "limit": limit},
        )
        return raw

    def mark_price(self, symbol: str) -> dict[str, Any]:
        rows = self.public_get("/fapi/v1/premiumIndex", {"symbol": symbol})
        return rows if isinstance(rows, dict) else rows[0]

    def position_risk(self, symbol: str) -> list[dict[str, Any]]:
        return self.signed_request("GET", "/fapi/v2/positionRisk", {"symbol": symbol})

    def change_margin_type(self, symbol: str, margin_type: str = "ISOLATED") -> Any:
        return self.signed_request(
            "POST",
            "/fapi/v1/marginType",
            {"symbol": symbol, "marginType": margin_type},
        )

    def change_leverage(self, symbol: str, leverage: int) -> Any:
        return self.signed_request(
            "POST",
            "/fapi/v1/leverage",
            {"symbol": symbol, "leverage": leverage},
        )

    def new_order(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.signed_request("POST", "/fapi/v1/order", params)

    def open_orders(self, symbol: str) -> list[dict[str, Any]]:
        return self.signed_request("GET", "/fapi/v1/openOrders", {"symbol": symbol})
