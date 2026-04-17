from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class SymbolFilters:
    step_size: Decimal
    tick_size: Decimal
    min_qty: Decimal
    min_notional: Decimal


def load_symbols_ranked_by_backtest_pnl(stats_path: Path) -> list[tuple[str, float]]:
    if not stats_path.exists():
        raise FileNotFoundError(f"symbol_stats nicht gefunden: {stats_path}")
    frame = pd.read_csv(stats_path)
    if "symbol" not in frame.columns or "total_net_pnl_usdt" not in frame.columns:
        raise ValueError("symbol_stats.csv braucht Spalten symbol und total_net_pnl_usdt")
    frame = frame.sort_values("total_net_pnl_usdt", ascending=False)
    return [(str(row.symbol), float(row.total_net_pnl_usdt)) for row in frame.itertuples(index=False)]


def tradable_usdt_perpetuals(exchange_info: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for row in exchange_info.get("symbols", []):
        if (
            row.get("contractType") == "PERPETUAL"
            and row.get("status") == "TRADING"
            and row.get("quoteAsset") == "USDT"
        ):
            out.add(str(row["symbol"]))
    return out


def pick_symbols_for_live(
    ranked: list[tuple[str, float]],
    tradable: set[str],
    want: int,
) -> list[str]:
    """Nimm die ersten want Symbole aus ranked, die auf der Börse handelbar sind; sonst weiter nach unten."""
    chosen: list[str] = []
    for sym, _pnl in ranked:
        if sym not in tradable:
            continue
        chosen.append(sym)
        if len(chosen) >= want:
            break
    if len(chosen) < want:
        raise RuntimeError(
            f"Nur {len(chosen)} von {want} Symbolen auf dieser Instanz handelbar. "
            "Demo/Testnet listet oft weniger Märkte — LIVE_TOP_N senken oder anderes Konto."
        )
    return chosen


def filters_for_symbol(exchange_info: dict[str, Any], symbol: str) -> SymbolFilters:
    for row in exchange_info.get("symbols", []):
        if row.get("symbol") != symbol:
            continue
        step = Decimal("0.001")
        tick = Decimal("0.01")
        min_q = Decimal("0")
        min_notional = Decimal("5")
        for f in row.get("filters", []):
            ft = f.get("filterType")
            if ft == "LOT_SIZE":
                step = Decimal(str(f["stepSize"]))
                min_q = Decimal(str(f["minQty"]))
            elif ft == "PRICE_FILTER":
                tick = Decimal(str(f["tickSize"]))
            elif ft == "MIN_NOTIONAL":
                if "notional" in f:
                    min_notional = Decimal(str(f["notional"]))
        return SymbolFilters(step_size=step, tick_size=tick, min_qty=min_q, min_notional=min_notional)
    raise KeyError(symbol)


def floor_to_step(value: float, step: Decimal) -> Decimal:
    if step <= 0:
        raise ValueError("stepSize muss positiv sein")
    d = Decimal(str(value))
    n = (d / step).to_integral_value(rounding=ROUND_DOWN)
    return n * step


def format_decimal(d: Decimal) -> str:
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def round_quantity_for_order(quantity: float, f: SymbolFilters) -> str:
    q = floor_to_step(quantity, f.step_size)
    if q < f.min_qty:
        q = f.min_qty
    return format_decimal(q)


def round_price_for_order(price: float, f: SymbolFilters) -> str:
    p = floor_to_step(price, f.tick_size)
    return format_decimal(p)


def notional_ok(quantity_str: str, mark_price: float, f: SymbolFilters) -> bool:
    q = Decimal(quantity_str)
    notional = q * Decimal(str(mark_price))
    return notional >= f.min_notional
