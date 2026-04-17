"""
Einmaliger Check: .env laden, Demo-REST ping, optional signierter Account-Call.

Aufruf im Projektroot: python -m live.smoke_demo
"""

from __future__ import annotations

import sys

from live.binance_client import BinanceFuturesClient
from live.config import LiveTradingConfig


def main() -> int:
    cfg = LiveTradingConfig.from_environment()
    print("futures_base_url:", cfg.futures_base_url)
    print("dry_run:", cfg.dry_run)
    print("api_key gesetzt:", bool(cfg.api_key))
    print("api_secret gesetzt:", bool(cfg.api_secret))

    client = BinanceFuturesClient(cfg)
    client.public_get("/fapi/v1/ping")
    print("GET /fapi/v1/ping: OK")

    if not cfg.api_key or not cfg.api_secret:
        print(
            "Hinweis: Keine Demo-Keys in Umgebung/.env — signierter Test übersprungen. "
            "Trage BINANCE_FUTURES_TESTNET_API_KEY und BINANCE_FUTURES_TESTNET_API_SECRET in .env ein.",
        )
        return 0

    try:
        client.signed_request("GET", "/fapi/v2/account", {})
    except Exception as exc:
        print("Signed /fapi/v2/account: FEHLGESCHLAGEN - Keys/Base-URL passen vermutlich nicht zur Demo-Instanz.")
        print(type(exc).__name__, exc)
        return 1

    print("GET /fapi/v2/account (signed): OK - Demo-API akzeptiert die Keys.")
    if cfg.dry_run:
        print("LIVE_DRY_RUN ist aktiv — der Live-Loop platziert keine Orders bis LIVE_DRY_RUN=0.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
