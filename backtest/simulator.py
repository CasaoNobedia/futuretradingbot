from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from backtest.config import BacktestConfig


@dataclass
class TradeRecord:
    symbol: str
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    entry_price: float
    exit_price: float
    quantity: float
    margin_usdt: float
    notional_usdt: float
    leverage: float
    entry_fee_usdt: float
    exit_fee_usdt: float
    gross_pnl_usdt: float
    net_pnl_usdt: float
    roi_on_margin: float
    holding_minutes: float
    exit_reason: str
    target_price: float
    liquidation_price: float


def calculate_entry_fee(notional_usdt: float, taker_fee_rate: float) -> float:
    return notional_usdt * taker_fee_rate


def calculate_target_price(entry_price: float, target_price_change_pct: float) -> float:
    return entry_price * (1.0 + target_price_change_pct)


def calculate_liquidation_price(
    entry_price: float,
    leverage: float,
    maintenance_margin_rate: float,
    taker_fee_rate: float,
) -> float:
    effective_margin_ratio = max((1.0 / leverage) - taker_fee_rate, 0.0)
    return entry_price * (1.0 - effective_margin_ratio + maintenance_margin_rate)


class FuturesBacktester:
    def __init__(self, config: BacktestConfig):
        self.config = config

    def run_symbol_backtest(self, symbol: str, frame: pd.DataFrame, entry_signal: pd.Series) -> pd.DataFrame:
        trades: list[TradeRecord] = []
        position_open = False
        active_trade: dict | None = None

        for idx, candle in frame.iterrows():
            if position_open and active_trade is not None:
                hit_liq = candle["low"] <= active_trade["liquidation_price"]
                hit_tp = candle["high"] >= active_trade["target_price"]

                if hit_liq:
                    trades.append(self._close_trade(symbol, active_trade, candle, active_trade["liquidation_price"], "liquidation"))
                    position_open = False
                    active_trade = None
                    continue

                if hit_tp:
                    trades.append(self._close_trade(symbol, active_trade, candle, active_trade["target_price"], "take_profit"))
                    position_open = False
                    active_trade = None
                    continue

            if not position_open and bool(entry_signal.iloc[idx]):
                active_trade = self._open_trade(candle)
                position_open = True

        if position_open and active_trade is not None:
            final_candle = frame.iloc[-1]
            trades.append(self._close_trade(symbol, active_trade, final_candle, float(final_candle["close"]), "end_of_data"))

        if not trades:
            return pd.DataFrame(columns=list(TradeRecord.__dataclass_fields__.keys()))

        return pd.DataFrame([asdict(trade) for trade in trades])

    def _open_trade(self, candle: pd.Series) -> dict:
        entry_price = float(candle["open"]) * (1.0 + self.config.slippage_rate)
        quantity = self.config.position_notional_usdt / entry_price
        target_price = calculate_target_price(entry_price, self.config.target_price_change_pct)
        liquidation_price = calculate_liquidation_price(
            entry_price,
            self.config.leverage,
            self.config.maintenance_margin_rate,
            self.config.taker_fee_rate,
        )
        entry_fee = calculate_entry_fee(self.config.position_notional_usdt, self.config.taker_fee_rate)

        return {
            "entry_time": candle["open_time"],
            "entry_price": entry_price,
            "quantity": quantity,
            "target_price": target_price,
            "liquidation_price": liquidation_price,
            "entry_fee_usdt": entry_fee,
        }

    def _close_trade(
        self,
        symbol: str,
        trade: dict,
        candle: pd.Series,
        exit_price: float,
        exit_reason: str,
    ) -> TradeRecord:
        adjusted_exit_price = float(exit_price)
        if exit_reason == "end_of_data":
            adjusted_exit_price *= 1.0 - self.config.slippage_rate

        gross_pnl = trade["quantity"] * (adjusted_exit_price - trade["entry_price"])
        exit_notional = trade["quantity"] * adjusted_exit_price
        exit_fee = calculate_entry_fee(exit_notional, self.config.taker_fee_rate)
        net_pnl = gross_pnl - trade["entry_fee_usdt"] - exit_fee
        if exit_reason == "liquidation" and self.config.liquidation_pnl_mode == "full_margin_loss":
            net_pnl = -self.config.initial_margin_usdt
            # Keep net = gross - fees relation stable in reports.
            gross_pnl = net_pnl + trade["entry_fee_usdt"] + exit_fee
        holding_minutes = (candle["close_time"] - trade["entry_time"]).total_seconds() / 60.0

        return TradeRecord(
            symbol=symbol,
            entry_time=trade["entry_time"],
            exit_time=candle["close_time"],
            entry_price=trade["entry_price"],
            exit_price=adjusted_exit_price,
            quantity=trade["quantity"],
            margin_usdt=self.config.initial_margin_usdt,
            notional_usdt=self.config.position_notional_usdt,
            leverage=self.config.leverage,
            entry_fee_usdt=trade["entry_fee_usdt"],
            exit_fee_usdt=exit_fee,
            gross_pnl_usdt=gross_pnl,
            net_pnl_usdt=net_pnl,
            roi_on_margin=net_pnl / self.config.initial_margin_usdt,
            holding_minutes=holding_minutes,
            exit_reason=exit_reason,
            target_price=trade["target_price"],
            liquidation_price=trade["liquidation_price"],
        )
