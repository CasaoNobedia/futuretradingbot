from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from backtest.simulator import calculate_liquidation_price, calculate_target_price

from live.binance_client import BinanceFuturesClient
from live.config import LiveTradingConfig
from live.signals import candle_return, classify_hour_poll, parse_kline_row
from live.state_store import BotState
from live.symbols import (
    filters_for_symbol,
    load_symbols_ranked_by_backtest_pnl,
    notional_ok,
    pick_symbols_for_live,
    round_price_for_order,
    round_quantity_for_order,
    tradable_usdt_perpetuals,
)

log = logging.getLogger(__name__)


def _position_amt(client: BinanceFuturesClient, symbol: str, config: LiveTradingConfig) -> float:
    if config.dry_run and (not config.api_key or not config.api_secret):
        return 0.0
    rows = client.position_risk(symbol)
    for row in rows:
        if row.get("symbol") == symbol:
            return float(row.get("positionAmt", 0.0) or 0.0)
    return 0.0


def _ignore_margin_leverage_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    if "no need to change" in msg:
        return True
    if "margin type cannot be changed" in msg:
        return True
    if "leverage not changed" in msg:
        return True
    return False


def _leverage_int(config: LiveTradingConfig) -> int:
    return max(1, min(int(round(config.leverage)), 125))


def ensure_isolated_and_leverage(
    client: BinanceFuturesClient,
    symbol: str,
    leverage: int,
    dry_run: bool,
) -> None:
    if dry_run:
        return
    try:
        client.change_margin_type(symbol, "ISOLATED")
    except Exception as e:
        if not _ignore_margin_leverage_error(e):
            log.warning("marginType %s: %s", symbol, e)
    try:
        client.change_leverage(symbol, leverage)
    except Exception as e:
        log.warning("leverage %s: %s", symbol, e)


def ensure_setup(client: BinanceFuturesClient, symbols: list[str], leverage: int, dry_run: bool) -> None:
    for sym in symbols:
        ensure_isolated_and_leverage(client, sym, leverage, dry_run)


def resolve_universe(config: LiveTradingConfig, client: BinanceFuturesClient) -> tuple[list[str], dict[str, Any]]:
    ranked = load_symbols_ranked_by_backtest_pnl(config.symbol_stats_path)
    info = client.exchange_info()
    tradable = tradable_usdt_perpetuals(info)
    symbols = pick_symbols_for_live(ranked, tradable, config.top_n_symbols)
    log.info("Live-Universum (%d): %s", len(symbols), ", ".join(symbols))
    return symbols, info


def process_symbol_hour(
    client: BinanceFuturesClient,
    exchange_info: dict[str, Any],
    symbol: str,
    state: BotState,
    config: LiveTradingConfig,
) -> None:
    sym_state = state.get_symbol(symbol)
    raw_klines = client.klines(symbol, "1h", limit=3)
    if len(raw_klines) < 2:
        log.warning("%s: zu wenige Klines", symbol)
        return

    cur = parse_kline_row(raw_klines[-1])
    prev = parse_kline_row(raw_klines[-2])
    current_open_ms = cur["open_time_ms"]
    phase = classify_hour_poll(sym_state.last_seen_current_open_ms, current_open_ms)

    if phase == "warmup":
        log.info("%s: Warmup — setze last_seen auf %s", symbol, current_open_ms)
        sym_state.last_seen_current_open_ms = current_open_ms
        return

    if phase == "same_bar":
        return

    # new_bar
    dip = candle_return(prev) <= config.dip_threshold
    log.info(
        "%s: neue 1h-Kerze open_ms=%s; Vor-Kerze return=%.6f dip=%s",
        symbol,
        current_open_ms,
        candle_return(prev),
        dip,
    )

    pos = _position_amt(client, symbol, config)
    if abs(pos) > 0.0:
        log.info("%s: bereits Position %.8f — kein neuer Entry", symbol, pos)
        sym_state.last_seen_current_open_ms = current_open_ms
        return

    if not dip:
        sym_state.last_seen_current_open_ms = current_open_ms
        return

    if config.dry_run:
        log.info("%s: DRY_RUN — würde LONG eröffnen (Dip-Entry)", symbol)
        sym_state.last_seen_current_open_ms = current_open_ms
        return

    filt = filters_for_symbol(exchange_info, symbol)
    mark = float(client.mark_price(symbol)["markPrice"])
    entry_ref = mark * (1.0 + config.slippage_rate)
    raw_qty = config.position_notional_usdt / entry_ref
    qty_str = round_quantity_for_order(raw_qty, filt)
    if not notional_ok(qty_str, mark, filt):
        log.warning("%s: Notional zu klein (qty=%s mark=%s)", symbol, qty_str, mark)
        return

    entry_client_id = f"liveE{uuid.uuid4().hex[:20]}"
    sym_state.last_signal_client_order_id = entry_client_id

    client.new_order(
        {
            "symbol": symbol,
            "side": "BUY",
            "type": "MARKET",
            "quantity": qty_str,
            "newClientOrderId": entry_client_id,
        }
    )
    log.info("%s: MARKET BUY qty=%s", symbol, qty_str)

    time.sleep(0.5)
    pos = _position_amt(client, symbol, config)
    if pos <= 0:
        log.error("%s: nach Entry keine Long-Position sichtbar", symbol)
        return

    sym_state.last_seen_current_open_ms = current_open_ms

    entry_price = mark
    target = calculate_target_price(entry_price, config.target_price_change_pct)
    liq = calculate_liquidation_price(
        entry_price,
        config.leverage,
        config.maintenance_margin_rate,
        config.taker_fee_rate,
    )
    log.info("%s: TP-Ziel ~%.8f Liq-Modell ~%.8f (Exchange kann abweichen)", symbol, target, liq)

    tp_client_id = f"liveT{uuid.uuid4().hex[:20]}"
    sym_state.last_tp_client_order_id = tp_client_id
    stop_price = round_price_for_order(target, filt)
    try:
        client.new_order(
            {
                "symbol": symbol,
                "side": "SELL",
                "type": "TAKE_PROFIT_MARKET",
                "stopPrice": stop_price,
                "closePosition": "true",
                "workingType": "MARK_PRICE",
                "newClientOrderId": tp_client_id,
            }
        )
    except Exception:
        log.exception("%s: TP-Order fehlgeschlagen — Position bitte manuell prüfen", symbol)
        return

    log.info("%s: TAKE_PROFIT_MARKET stopPrice=%s closePosition", symbol, stop_price)


def run_forever(config: LiveTradingConfig) -> None:
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config.require_credentials()
    client = BinanceFuturesClient(config)
    symbols, exchange_info = resolve_universe(config, client)
    ensure_setup(client, symbols, _leverage_int(config), config.dry_run)
    bot_state = BotState.load(config.state_path)

    log.info(
        "Live-Loop start (dry_run=%s, base_url=%s, state=%s)",
        config.dry_run,
        config.futures_base_url,
        config.state_path,
    )
    while True:
        try:
            exchange_info = client.exchange_info()
            for sym in symbols:
                try:
                    process_symbol_hour(client, exchange_info, sym, bot_state, config)
                except Exception:
                    log.exception("Fehler bei %s", sym)
            bot_state.save(config.state_path)
        except Exception:
            log.exception("Schleifenfehler")
        time.sleep(config.poll_interval_sec)
