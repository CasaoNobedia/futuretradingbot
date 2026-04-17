from __future__ import annotations

from typing import Any


def parse_kline_row(row: list[Any]) -> dict[str, Any]:
    return {
        "open_time_ms": int(row[0]),
        "open": float(row[1]),
        "high": float(row[2]),
        "low": float(row[3]),
        "close": float(row[4]),
        "close_time_ms": int(row[6]),
    }


def candle_return(candle: dict[str, Any]) -> float:
    o = candle["open"]
    if o == 0:
        return 0.0
    return (candle["close"] / o) - 1.0


def classify_hour_poll(
    last_seen_current_open_ms: int | None,
    current_open_ms: int,
) -> str:
    """
    warmup: erstes Mal — nur State setzen, kein Trade.
    same_bar: keine neue Stunde.
    new_bar: neue 1h-Kerze begonnen — Dip-Regel prüfen.
    """
    if last_seen_current_open_ms is None:
        return "warmup"
    if current_open_ms == last_seen_current_open_ms:
        return "same_bar"
    if current_open_ms > last_seen_current_open_ms:
        return "new_bar"
    # Uhr zurück (selten) — wie warmup behandeln
    return "warmup"
