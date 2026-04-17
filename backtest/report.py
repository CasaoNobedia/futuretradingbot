from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.config import BacktestConfig


@dataclass
class OutputPaths:
    run_dir: Path
    summary_path: Path
    trades_csv_path: Path
    trades_parquet_path: Path
    sensitivity_path: Path
    equity_path: Path
    benchmark_equity_path: Path
    symbol_stats_path: Path


def _safe_ratio(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def compute_isolated_capital_requirements(trades: pd.DataFrame) -> dict[str, float | int | str]:
    """
    Minimum USDT free-wallet balance (isolated-style) so the event path never goes negative,
    assuming: on open, margin is reserved from free balance; on close, margin + net_pnl returns.

    Cross-margin and intra-trade maintenance top-ups are not modeled.

    Same-timestamp ordering: open before close (pessimistic / planning-safe).
    """
    empty: dict[str, float | int | str] = {
        "min_initial_wallet_usdt": 0.0,
        "peak_concurrent_positions": 0,
        "peak_margin_usdt": 0.0,
        "model": "isolated_wallet_events",
        "tie_break_policy": "same_timestamp_open_before_close",
    }
    required = ("entry_time", "exit_time", "margin_usdt", "net_pnl_usdt")
    if trades.empty or any(col not in trades.columns for col in required):
        return empty

    frame = trades.loc[:, list(required)].copy()
    frame["entry_time"] = pd.to_datetime(frame["entry_time"], utc=True, errors="coerce")
    frame["exit_time"] = pd.to_datetime(frame["exit_time"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["entry_time", "exit_time"])
    if frame.empty:
        return empty

    events: list[tuple[pd.Timestamp, int, str, float, float]] = []
    for _, row in frame.iterrows():
        margin = float(row["margin_usdt"])
        net_pnl = float(row["net_pnl_usdt"])
        events.append((row["entry_time"], 0, "open", margin, 0.0))
        events.append((row["exit_time"], 1, "close", margin, net_pnl))

    events.sort(key=lambda item: (item[0], item[1]))

    balance = 0.0
    min_balance = 0.0
    open_count = 0
    peak_open = 0
    peak_margin = 0.0
    margin_sum = 0.0

    for _ts, _prio, kind, margin, net_pnl in events:
        if kind == "open":
            balance -= margin
            open_count += 1
            margin_sum += margin
            peak_open = max(peak_open, open_count)
            peak_margin = max(peak_margin, margin_sum)
        else:
            balance += margin + net_pnl
            open_count -= 1
            margin_sum -= margin
        min_balance = min(min_balance, balance)

    return {
        "min_initial_wallet_usdt": float(-min_balance) if min_balance < 0 else 0.0,
        "peak_concurrent_positions": int(peak_open),
        "peak_margin_usdt": float(peak_margin),
        "model": "isolated_wallet_events",
        "tie_break_policy": "same_timestamp_open_before_close",
    }


# Plan-/API-Alias (gleiche Implementierung)
compute_isolated_min_wallet_usdt = compute_isolated_capital_requirements


def compute_drawdown(trades: pd.DataFrame) -> float:
    equity_curve = trades["net_pnl_usdt"].cumsum()
    running_peak = equity_curve.cummax()
    drawdown = equity_curve - running_peak
    return float(drawdown.min()) if not drawdown.empty else 0.0


def summarize_trades(trades: pd.DataFrame, config: BacktestConfig) -> pd.DataFrame:
    rows: list[dict] = []

    def summarize_slice(label: str, subset: pd.DataFrame) -> None:
        if subset.empty:
            rows.append(
                {
                    "symbol": label,
                    "trades": 0,
                    "win_rate": 0.0,
                    "liquidation_rate": 0.0,
                    "avg_gross_pnl_usdt": 0.0,
                    "avg_net_pnl_usdt": 0.0,
                    "median_net_pnl_usdt": 0.0,
                    "total_gross_pnl_usdt": 0.0,
                    "total_net_pnl_usdt": 0.0,
                    "total_fees_usdt": 0.0,
                    "net_return_on_margin": 0.0,
                    "max_drawdown_usdt": 0.0,
                    "profit_factor": 0.0,
                    "expectancy_usdt": 0.0,
                }
            )
            return

        profits = subset.loc[subset["net_pnl_usdt"] > 0, "net_pnl_usdt"].sum()
        losses = subset.loc[subset["net_pnl_usdt"] < 0, "net_pnl_usdt"].sum()
        total_margin = subset["margin_usdt"].sum()
        total_fees = subset["entry_fee_usdt"].sum() + subset["exit_fee_usdt"].sum()

        rows.append(
            {
                "symbol": label,
                "trades": int(len(subset)),
                "win_rate": float((subset["net_pnl_usdt"] > 0).mean()),
                "liquidation_rate": float((subset["exit_reason"] == "liquidation").mean()),
                "avg_gross_pnl_usdt": float(subset["gross_pnl_usdt"].mean()),
                "avg_net_pnl_usdt": float(subset["net_pnl_usdt"].mean()),
                "median_net_pnl_usdt": float(subset["net_pnl_usdt"].median()),
                "total_gross_pnl_usdt": float(subset["gross_pnl_usdt"].sum()),
                "total_net_pnl_usdt": float(subset["net_pnl_usdt"].sum()),
                "total_fees_usdt": float(total_fees),
                "net_return_on_margin": _safe_ratio(float(subset["net_pnl_usdt"].sum()), float(total_margin)),
                "max_drawdown_usdt": compute_drawdown(subset),
                "profit_factor": _safe_ratio(float(profits), abs(float(losses))),
                "expectancy_usdt": float(subset["net_pnl_usdt"].mean()),
            }
        )

    for symbol, subset in trades.groupby("symbol"):
        summarize_slice(symbol, subset.reset_index(drop=True))

    summarize_slice("ALL", trades.reset_index(drop=True))
    return pd.DataFrame(rows)


def build_equity_curve(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(
            columns=[
                "trade_index",
                "exit_time",
                "symbol",
                "gross_pnl_usdt",
                "net_pnl_usdt",
                "fees_usdt",
                "cumulative_gross_pnl_usdt",
                "cumulative_net_pnl_usdt",
                "drawdown_usdt",
            ]
        )

    equity = trades.sort_values(["exit_time", "entry_time", "symbol"]).reset_index(drop=True).copy()
    equity["trade_index"] = np.arange(1, len(equity) + 1)
    equity["fees_usdt"] = equity["entry_fee_usdt"] + equity["exit_fee_usdt"]
    equity["cumulative_gross_pnl_usdt"] = equity["gross_pnl_usdt"].cumsum()
    equity["cumulative_net_pnl_usdt"] = equity["net_pnl_usdt"].cumsum()
    equity["drawdown_usdt"] = equity["cumulative_net_pnl_usdt"] - equity["cumulative_net_pnl_usdt"].cummax()
    return equity[
        [
            "trade_index",
            "exit_time",
            "symbol",
            "gross_pnl_usdt",
            "net_pnl_usdt",
            "fees_usdt",
            "cumulative_gross_pnl_usdt",
            "cumulative_net_pnl_usdt",
            "drawdown_usdt",
        ]
    ]


def build_sensitivity_report(trades: pd.DataFrame, config: BacktestConfig) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(columns=["scenario", "avg_net_pnl_usdt", "total_net_pnl_usdt"])

    rows: list[dict] = []
    qty = trades["quantity"]
    entry = trades["entry_price"]
    raw_exit = trades["exit_price"]

    for slippage_bps in config.sensitivity_slippage_bps:
        slip_rate = slippage_bps / 10_000.0
        adj_exit = np.where(trades["exit_reason"] == "end_of_data", raw_exit * (1.0 - slip_rate), raw_exit)
        gross = qty * (adj_exit - entry)
        for fee_rate in config.sensitivity_fee_rates:
            entry_fee = trades["notional_usdt"] * fee_rate
            exit_fee = qty * adj_exit * fee_rate
            net = gross - entry_fee - exit_fee
            rows.append(
                {
                    "scenario": f"slippage_{slippage_bps:.1f}bps_fee_{fee_rate:.4f}",
                    "avg_net_pnl_usdt": float(net.mean()),
                    "total_net_pnl_usdt": float(net.sum()),
                }
            )

    return pd.DataFrame(rows)


def _to_utc_timestamp(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, errors="coerce")


def build_buy_and_hold_benchmark(
    trades: pd.DataFrame,
    symbol_frames: dict[str, pd.DataFrame],
    leverage: float,
    start_capital_usdt: float,
) -> tuple[pd.DataFrame, dict]:
    columns = [
        "timestamp",
        "benchmark_pnl_usdt",
        "benchmark_equity_usdt",
        "strategy_cumulative_net_pnl_usdt",
        "strategy_equity_usdt",
    ]
    empty_info = {
        "start_capital_usdt": float(start_capital_usdt),
        "leverage": float(leverage),
        "start_time": None,
        "end_time": None,
        "strategy_end_value_usdt": float(start_capital_usdt),
        "benchmark_end_value_usdt": float(start_capital_usdt),
        "strategy_return_pct": 0.0,
        "benchmark_return_pct": 0.0,
        "outperformance_pct": 0.0,
        "outperformance_usdt": 0.0,
        "symbol_weights": {},
        "weighting_source": "trades_notional_share",
        "liquidation_model": "disabled_constant_leverage_reference",
    }
    if trades.empty or start_capital_usdt <= 0.0:
        return pd.DataFrame(columns=columns), empty_info

    working_trades = trades.copy()
    working_trades["entry_time"] = _to_utc_timestamp(working_trades["entry_time"])
    working_trades["exit_time"] = _to_utc_timestamp(working_trades["exit_time"])
    working_trades = working_trades.dropna(subset=["entry_time", "exit_time"])
    if working_trades.empty:
        return pd.DataFrame(columns=columns), empty_info

    start_time = working_trades["entry_time"].min()
    strategy_end_time = working_trades["exit_time"].max()

    by_symbol = working_trades.groupby("symbol", as_index=False)["notional_usdt"].sum()
    by_symbol = by_symbol[by_symbol["notional_usdt"] > 0.0]
    total_notional = float(by_symbol["notional_usdt"].sum())
    if by_symbol.empty or total_notional <= 0.0:
        return pd.DataFrame(columns=columns), empty_info

    by_symbol["weight"] = by_symbol["notional_usdt"] / total_notional
    symbol_weights = {str(row["symbol"]): float(row["weight"]) for _, row in by_symbol.iterrows()}

    timeline_parts: list[pd.DataFrame] = []
    end_time_candidates = [strategy_end_time]
    for symbol, weight in symbol_weights.items():
        frame = symbol_frames.get(symbol)
        if frame is None or frame.empty:
            continue
        if "open_time" not in frame.columns or "close" not in frame.columns:
            continue
        series = frame.loc[:, ["open_time", "close"]].copy()
        series["open_time"] = _to_utc_timestamp(series["open_time"])
        series["close"] = pd.to_numeric(series["close"], errors="coerce")
        series = series.dropna(subset=["open_time", "close"]).sort_values("open_time")
        series = series[series["open_time"] >= start_time]
        if series.empty:
            continue
        entry_row = series.iloc[0]
        entry_price = float(entry_row["close"])
        if entry_price <= 0.0:
            continue
        symbol_notional = start_capital_usdt * leverage * float(weight)
        series = series.rename(columns={"open_time": "timestamp"})
        series[f"{symbol}_pnl"] = symbol_notional * (series["close"] / entry_price - 1.0)
        timeline_parts.append(series.loc[:, ["timestamp", f"{symbol}_pnl"]])
        end_time_candidates.append(series["timestamp"].max())

    if not timeline_parts:
        return pd.DataFrame(columns=columns), empty_info

    timeline = timeline_parts[0]
    for part in timeline_parts[1:]:
        timeline = timeline.merge(part, on="timestamp", how="outer")
    timeline = timeline.sort_values("timestamp").reset_index(drop=True)
    pnl_cols = [col for col in timeline.columns if col.endswith("_pnl")]
    timeline[pnl_cols] = timeline[pnl_cols].ffill().fillna(0.0)
    timeline["benchmark_pnl_usdt"] = timeline[pnl_cols].sum(axis=1)
    timeline["benchmark_equity_usdt"] = start_capital_usdt + timeline["benchmark_pnl_usdt"]

    strategy_equity = (
        working_trades.sort_values("exit_time")
        .groupby("exit_time", as_index=False)["net_pnl_usdt"]
        .sum()
        .rename(columns={"exit_time": "timestamp"})
    )
    strategy_equity["strategy_cumulative_net_pnl_usdt"] = strategy_equity["net_pnl_usdt"].cumsum()
    strategy_equity["strategy_equity_usdt"] = start_capital_usdt + strategy_equity["strategy_cumulative_net_pnl_usdt"]
    strategy_equity = strategy_equity.drop(columns=["net_pnl_usdt"])

    full = timeline.merge(strategy_equity, on="timestamp", how="outer").sort_values("timestamp").reset_index(drop=True)
    full["benchmark_pnl_usdt"] = full["benchmark_pnl_usdt"].ffill().fillna(0.0)
    full["benchmark_equity_usdt"] = full["benchmark_equity_usdt"].ffill().fillna(start_capital_usdt)
    full["strategy_cumulative_net_pnl_usdt"] = full["strategy_cumulative_net_pnl_usdt"].ffill().fillna(0.0)
    full["strategy_equity_usdt"] = full["strategy_equity_usdt"].ffill().fillna(start_capital_usdt)

    end_time = min(end_time_candidates)
    clipped = full[full["timestamp"] <= end_time].copy()
    if clipped.empty:
        clipped = full.copy()
    clipped = clipped.loc[:, columns]

    strategy_end_value = float(clipped["strategy_equity_usdt"].iloc[-1])
    benchmark_end_value = float(clipped["benchmark_equity_usdt"].iloc[-1])
    strategy_return = _safe_ratio(strategy_end_value - start_capital_usdt, start_capital_usdt)
    benchmark_return = _safe_ratio(benchmark_end_value - start_capital_usdt, start_capital_usdt)

    info = {
        "start_capital_usdt": float(start_capital_usdt),
        "leverage": float(leverage),
        "start_time": start_time.isoformat(),
        "end_time": pd.Timestamp(end_time).isoformat(),
        "strategy_end_value_usdt": strategy_end_value,
        "benchmark_end_value_usdt": benchmark_end_value,
        "strategy_return_pct": float(strategy_return * 100.0),
        "benchmark_return_pct": float(benchmark_return * 100.0),
        "outperformance_pct": float((strategy_return - benchmark_return) * 100.0),
        "outperformance_usdt": float(strategy_end_value - benchmark_end_value),
        "symbol_weights": symbol_weights,
        "weighting_source": "trades_notional_share",
        "liquidation_model": "disabled_constant_leverage_reference",
    }
    return clipped, info


def build_passive_benchmark_series(
    trades: pd.DataFrame,
    symbol_frames: dict[str, pd.DataFrame],
    start_capital_usdt: float,
    maintenance_margin_rate: float,
    leverage_passive_10x: float = 10.0,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Zwei passive Referenzen (gleiche Symbol-Gewichte wie Strategie-Notional-Anteil):

    - **1×:** Notional je Symbol = Startkapital × Gewicht (kein Hebel).
    - **10× mit Liquidation:** Isoliertes Teil-Wallet je Symbol (Margin = Start × Gewicht),
      Notional = Margin × 10, Ausstieg wenn Equity <= Notional × maintenance_margin_rate
      (vereinfachtes Maintenance-Modell, danach 0 USDT fuer dieses Symbol bis Periodenende).

    Zusaetzlich weiterhin Spalten `benchmark_pnl_usdt` / `benchmark_equity_usdt` = 1×-Pfad
    fuer Abwaertskompatibilitaet mit aelterem CSV-Schema.
    """
    empty_summary: dict[str, Any] = {
        "start_capital_usdt": float(start_capital_usdt),
        "strategy_end_value_usdt": float(start_capital_usdt),
        "symbol_weights": {},
        "weighting_source": "trades_notional_share",
        "benchmark_mode": "passive_1x_and_10x_isolated_liquidation",
        "passive_1x": {},
        "passive_10x_liquidation": {},
    }
    out_columns = [
        "timestamp",
        "strategy_cumulative_net_pnl_usdt",
        "strategy_equity_usdt",
        "passive_1x_pnl_usdt",
        "passive_1x_equity_usdt",
        "passive_10x_liquidation_pnl_usdt",
        "passive_10x_liquidation_equity_usdt",
        "benchmark_pnl_usdt",
        "benchmark_equity_usdt",
    ]
    if trades.empty or start_capital_usdt <= 0.0:
        return pd.DataFrame(columns=out_columns), empty_summary

    working = trades.copy()
    working["entry_time"] = _to_utc_timestamp(working["entry_time"])
    working["exit_time"] = _to_utc_timestamp(working["exit_time"])
    working = working.dropna(subset=["entry_time", "exit_time"])
    if working.empty:
        return pd.DataFrame(columns=out_columns), empty_summary

    start_time = working["entry_time"].min()
    strategy_end_time = working["exit_time"].max()

    by_symbol = working.groupby("symbol", as_index=False)["notional_usdt"].sum()
    by_symbol = by_symbol[by_symbol["notional_usdt"] > 0.0]
    total_notional = float(by_symbol["notional_usdt"].sum())
    if by_symbol.empty or total_notional <= 0.0:
        return pd.DataFrame(columns=out_columns), empty_summary

    by_symbol["weight"] = by_symbol["notional_usdt"] / total_notional
    symbol_weights = {str(row["symbol"]): float(row["weight"]) for _, row in by_symbol.iterrows()}

    # --- 1× passive (PnL = Summe Notional_i * (P/P0 - 1)) ---
    parts_1x: list[pd.DataFrame] = []
    end_candidates: list[pd.Timestamp] = [strategy_end_time]
    for symbol, weight in symbol_weights.items():
        frame = symbol_frames.get(symbol)
        if frame is None or frame.empty or "open_time" not in frame.columns or "close" not in frame.columns:
            continue
        s = frame.loc[:, ["open_time", "close"]].copy()
        s["open_time"] = _to_utc_timestamp(s["open_time"])
        s["close"] = pd.to_numeric(s["close"], errors="coerce")
        s = s.dropna(subset=["open_time", "close"]).sort_values("open_time")
        s = s[s["open_time"] >= start_time]
        if s.empty:
            continue
        entry_price = float(s.iloc[0]["close"])
        if entry_price <= 0.0:
            continue
        notion_1x = start_capital_usdt * float(weight)
        s = s.rename(columns={"open_time": "timestamp"})
        s[f"pnl1x__{symbol}"] = notion_1x * (s["close"] / entry_price - 1.0)
        parts_1x.append(s.loc[:, ["timestamp", f"pnl1x__{symbol}"]])
        end_candidates.append(s["timestamp"].max())

    if not parts_1x:
        return pd.DataFrame(columns=out_columns), empty_summary

    t1 = parts_1x[0]
    for p in parts_1x[1:]:
        t1 = t1.merge(p, on="timestamp", how="outer")
    t1 = t1.sort_values("timestamp").reset_index(drop=True)
    pnl1x_cols = [c for c in t1.columns if c.startswith("pnl1x__")]
    t1[pnl1x_cols] = t1[pnl1x_cols].ffill().fillna(0.0)
    t1["passive_1x_pnl_usdt"] = t1[pnl1x_cols].sum(axis=1)
    t1["passive_1x_equity_usdt"] = start_capital_usdt + t1["passive_1x_pnl_usdt"]

    # --- 10× isolated je Symbol mit Maintenance-Liquidation ---
    parts_10: list[pd.DataFrame] = []
    margins: dict[str, float] = {}
    for symbol, weight in symbol_weights.items():
        frame = symbol_frames.get(symbol)
        if frame is None or frame.empty or "open_time" not in frame.columns or "close" not in frame.columns:
            continue
        s = frame.loc[:, ["open_time", "close"]].copy()
        s["open_time"] = _to_utc_timestamp(s["open_time"])
        s["close"] = pd.to_numeric(s["close"], errors="coerce")
        s = s.dropna(subset=["open_time", "close"]).sort_values("open_time")
        s = s[s["open_time"] >= start_time]
        if s.empty:
            continue
        entry_price = float(s.iloc[0]["close"])
        if entry_price <= 0.0:
            continue
        margin = start_capital_usdt * float(weight)
        notional = margin * float(leverage_passive_10x)
        margins[str(symbol)] = float(margin)
        maint = abs(notional) * float(maintenance_margin_rate)
        liquidated = False
        eq_list: list[float] = []
        for close in s["close"].astype(float):
            if liquidated:
                eq_list.append(0.0)
                continue
            unreal = notional * (close / entry_price - 1.0)
            eq = margin + unreal
            if eq <= maint:
                liquidated = True
                eq_list.append(0.0)
            else:
                eq_list.append(float(eq))
        col = f"eq10__{symbol}"
        ts_utc = pd.to_datetime(s["open_time"], utc=True)
        parts_10.append(pd.DataFrame({"timestamp": ts_utc, col: eq_list}))
        end_candidates.append(s["open_time"].max())

    if not parts_10:
        return pd.DataFrame(columns=out_columns), empty_summary

    t10 = parts_10[0]
    for p in parts_10[1:]:
        t10 = t10.merge(p, on="timestamp", how="outer")
    t10 = t10.sort_values("timestamp").reset_index(drop=True)
    eq10_cols = [c for c in t10.columns if c.startswith("eq10__")]
    for col in eq10_cols:
        sym = col.split("__", 1)[1]
        m = margins.get(sym, 0.0)
        t10[col] = t10[col].ffill().fillna(m)
    t10["passive_10x_liquidation_equity_usdt"] = t10[eq10_cols].sum(axis=1)
    t10["passive_10x_liquidation_pnl_usdt"] = t10["passive_10x_liquidation_equity_usdt"] - start_capital_usdt

    # --- Strategie-Equity (wie bisher) ---
    strategy_equity = (
        working.sort_values("exit_time")
        .groupby("exit_time", as_index=False)["net_pnl_usdt"]
        .sum()
        .rename(columns={"exit_time": "timestamp"})
    )
    strategy_equity["strategy_cumulative_net_pnl_usdt"] = strategy_equity["net_pnl_usdt"].cumsum()
    strategy_equity["strategy_equity_usdt"] = start_capital_usdt + strategy_equity["strategy_cumulative_net_pnl_usdt"]
    strategy_equity = strategy_equity.drop(columns=["net_pnl_usdt"])

    t10_out = t10.loc[:, ["timestamp", "passive_10x_liquidation_equity_usdt", "passive_10x_liquidation_pnl_usdt"]].copy()
    merged = t1.merge(t10_out, on="timestamp", how="outer")
    merged = merged.merge(strategy_equity, on="timestamp", how="outer").sort_values("timestamp").reset_index(drop=True)

    merged["passive_1x_pnl_usdt"] = merged["passive_1x_pnl_usdt"].ffill().fillna(0.0)
    merged["passive_1x_equity_usdt"] = merged["passive_1x_equity_usdt"].ffill().fillna(start_capital_usdt)
    merged["passive_10x_liquidation_equity_usdt"] = merged["passive_10x_liquidation_equity_usdt"].ffill().fillna(start_capital_usdt)
    merged["passive_10x_liquidation_pnl_usdt"] = merged["passive_10x_liquidation_pnl_usdt"].ffill().fillna(0.0)
    merged["strategy_cumulative_net_pnl_usdt"] = merged["strategy_cumulative_net_pnl_usdt"].ffill().fillna(0.0)
    merged["strategy_equity_usdt"] = merged["strategy_equity_usdt"].ffill().fillna(start_capital_usdt)

    merged["benchmark_pnl_usdt"] = merged["passive_1x_pnl_usdt"]
    merged["benchmark_equity_usdt"] = merged["passive_1x_equity_usdt"]

    end_time = min(end_candidates)
    clipped = merged[merged["timestamp"] <= end_time].copy()
    if clipped.empty:
        clipped = merged.copy()

    keep_cols = [c for c in out_columns if c in clipped.columns]
    clipped = clipped.loc[:, keep_cols]

    strat_end = float(clipped["strategy_equity_usdt"].iloc[-1])
    p1_end = float(clipped["passive_1x_equity_usdt"].iloc[-1])
    p10_end = float(clipped["passive_10x_liquidation_equity_usdt"].iloc[-1])
    sr = _safe_ratio(strat_end - start_capital_usdt, start_capital_usdt)
    r1 = _safe_ratio(p1_end - start_capital_usdt, start_capital_usdt)
    r10 = _safe_ratio(p10_end - start_capital_usdt, start_capital_usdt)

    summary: dict[str, Any] = {
        "start_capital_usdt": float(start_capital_usdt),
        "strategy_end_value_usdt": strat_end,
        "strategy_return_pct": float(sr * 100.0),
        "symbol_weights": symbol_weights,
        "weighting_source": "trades_notional_share",
        "benchmark_mode": "passive_1x_and_10x_isolated_liquidation",
        "maintenance_margin_rate": float(maintenance_margin_rate),
        "leverage_passive_10x": float(leverage_passive_10x),
        "start_time": start_time.isoformat(),
        "end_time": pd.Timestamp(end_time).isoformat(),
        "passive_1x": {
            "end_value_usdt": p1_end,
            "return_pct": float(r1 * 100.0),
            "outperformance_usdt": float(strat_end - p1_end),
            "outperformance_pct": float((sr - r1) * 100.0),
        },
        "passive_10x_liquidation": {
            "end_value_usdt": p10_end,
            "return_pct": float(r10 * 100.0),
            "outperformance_usdt": float(strat_end - p10_end),
            "outperformance_pct": float((sr - r10) * 100.0),
        },
        # Legacy flache Keys (Dashboard / alte Ableitungen)
        "benchmark_end_value_usdt": p1_end,
        "benchmark_return_pct": float(r1 * 100.0),
        "outperformance_usdt": float(strat_end - p1_end),
        "outperformance_pct": float((sr - r1) * 100.0),
        "leverage": 1.0,
    }
    return clipped, summary


def write_outputs(
    trades: pd.DataFrame,
    summary: pd.DataFrame,
    sensitivity: pd.DataFrame,
    config: BacktestConfig,
) -> OutputPaths:
    run_dir = config.run_output_dir
    config.results_dir.mkdir(parents=True, exist_ok=True)
    config.runs_dir.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=True)

    summary_path = run_dir / config.summary_filename
    trades_csv_path = run_dir / config.trades_csv_filename
    sensitivity_path = run_dir / config.sensitivity_filename
    equity_path = run_dir / config.equity_filename
    benchmark_equity_path = run_dir / "benchmark_equity.csv"
    symbol_stats_path = run_dir / config.symbol_stats_filename

    summary.to_csv(summary_path, index=False)
    trades.to_csv(trades_csv_path, index=False)
    sensitivity.to_csv(sensitivity_path, index=False)
    build_equity_curve(trades).to_csv(equity_path, index=False)
    summary.loc[summary["symbol"] != "ALL"].to_csv(symbol_stats_path, index=False)

    parquet_path = run_dir / config.trades_parquet_filename
    try:
        trades.to_parquet(parquet_path, index=False)
    except Exception:
        parquet_path = trades_csv_path

    # Legacy compatibility for quick file access.
    summary.to_csv(config.results_dir / f"{config.test_name}_summary.csv", index=False)
    trades.to_csv(config.results_dir / f"{config.test_name}_trades.csv", index=False)
    sensitivity.to_csv(config.results_dir / f"{config.test_name}_sensitivity.csv", index=False)
    pd.DataFrame(
        columns=[
            "timestamp",
            "strategy_cumulative_net_pnl_usdt",
            "strategy_equity_usdt",
            "passive_1x_pnl_usdt",
            "passive_1x_equity_usdt",
            "passive_10x_liquidation_pnl_usdt",
            "passive_10x_liquidation_equity_usdt",
            "benchmark_pnl_usdt",
            "benchmark_equity_usdt",
        ]
    ).to_csv(benchmark_equity_path, index=False)

    return OutputPaths(
        run_dir=run_dir,
        summary_path=summary_path,
        trades_csv_path=trades_csv_path,
        trades_parquet_path=parquet_path,
        sensitivity_path=sensitivity_path,
        equity_path=equity_path,
        benchmark_equity_path=benchmark_equity_path,
        symbol_stats_path=symbol_stats_path,
    )
