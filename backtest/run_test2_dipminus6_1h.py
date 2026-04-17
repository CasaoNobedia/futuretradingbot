from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone

import pandas as pd

from backtest.config import BacktestConfig
from backtest.data_loader import BinanceFuturesDataLoader
from backtest.report import (
    build_passive_benchmark_series,
    build_sensitivity_report,
    compute_isolated_capital_requirements,
    summarize_trades,
    write_outputs,
)
from backtest.simulator import FuturesBacktester
from backtest.strategy_dip_buy import generate_dip_buy_entries
from backtest.time_window import clip_ohlcv_to_simulation_window


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test 2: 1h Dip -6% Buy Backtest")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Kline-Cache pro Symbol neu von der API laden.",
    )
    parser.add_argument(
        "--simulation-window-days",
        type=int,
        default=365,
        metavar="N",
        help=(
            "Rollierendes Simulationsfenster in Tagen (relativ zur juengsten Kerze). "
            "Standard: 365. Mit 0 wird die gesamte geladene Historie simuliert."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = _parse_args(argv)
    sim_days: int | None = None if args.simulation_window_days == 0 else int(args.simulation_window_days)

    lookback_days = 2500 if sim_days is None else max(sim_days + 60, 450)
    display_name = (
        "Test 2 1h Candle Dip -6% Buy (Long History)"
        if sim_days is None
        else f"Test 2 1h Candle Dip -6% Buy ({sim_days}d Window)"
    )

    config = BacktestConfig(
        interval="1h",
        lookback_days=lookback_days,
        simulation_window_days=sim_days,
        top_n_symbols=20,
        test_name="test2_1h_dipminus6_buy",
        display_name=display_name,
    )
    loader = BinanceFuturesDataLoader(config)
    backtester = FuturesBacktester(config)

    symbols = loader.get_top_symbols()
    manifest_path = loader.save_symbol_manifest(symbols)
    all_trades: list[pd.DataFrame] = []
    cache_manifest: dict[str, str] = {}
    symbol_frames: dict[str, pd.DataFrame] = {}

    for metadata in symbols:
        frame, cache_path = loader.load_symbol_history(metadata.symbol, refresh=args.refresh)
        if config.simulation_window_days is not None:
            frame = clip_ohlcv_to_simulation_window(
                frame,
                config.interval,
                config.simulation_window_days,
            )
        symbol_frames[metadata.symbol] = frame
        signals = generate_dip_buy_entries(frame, dip_threshold=-0.06)
        trades = backtester.run_symbol_backtest(metadata.symbol, frame, signals)
        if not trades.empty:
            all_trades.append(trades)
        cache_manifest[metadata.symbol] = str(cache_path)
        print(f"{metadata.symbol}: candles={len(frame)} dip_signals={int(signals.sum())} trades={len(trades)}")

    trades = pd.concat(all_trades, ignore_index=True) if all_trades else pd.DataFrame()
    summary = summarize_trades(trades, config)
    sensitivity = build_sensitivity_report(trades, config)
    output_paths = write_outputs(trades, summary, sensitivity, config)

    metadata_path = output_paths.run_dir / config.metadata_filename
    capital_requirements = compute_isolated_capital_requirements(trades)
    benchmark_start_capital = float(capital_requirements.get("min_initial_wallet_usdt", 0.0) or 0.0)
    if benchmark_start_capital <= 0.0:
        benchmark_start_capital = float(config.initial_margin_usdt)
    benchmark_equity, benchmark_summary = build_passive_benchmark_series(
        trades=trades,
        symbol_frames=symbol_frames,
        start_capital_usdt=benchmark_start_capital,
        maintenance_margin_rate=float(config.maintenance_margin_rate),
        leverage_passive_10x=10.0,
    )
    benchmark_equity.to_csv(output_paths.benchmark_equity_path, index=False)
    metadata_path.write_text(
        json.dumps(
            {
                "test_name": config.test_name,
                "display_name": config.display_name,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "entry_rule": "buy if previous 1h candle return <= -6%",
                "config": {key: str(value) for key, value in asdict(config).items()},
                "capital_requirements": capital_requirements,
                "benchmark_mode": "passive_1x_and_10x_isolated_liquidation",
                "benchmark_summary": benchmark_summary,
                "symbol_manifest": str(manifest_path),
                "cache_manifest": cache_manifest,
                "run_dir": str(output_paths.run_dir),
                "summary_path": str(output_paths.summary_path),
                "trades_csv_path": str(output_paths.trades_csv_path),
                "trades_parquet_path": str(output_paths.trades_parquet_path),
                "sensitivity_path": str(output_paths.sensitivity_path),
                "equity_path": str(output_paths.equity_path),
                "benchmark_equity_path": str(output_paths.benchmark_equity_path),
                "symbol_stats_path": str(output_paths.symbol_stats_path),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("Topline summary:")
    print(summary.to_string(index=False))
    print()
    print(f"Run directory: {output_paths.run_dir}")
    print(f"Summary saved to: {output_paths.summary_path}")
    print(f"Trades saved to: {output_paths.trades_csv_path}")
    print(f"Parquet target: {output_paths.trades_parquet_path}")
    print(f"Run metadata: {metadata_path}")


if __name__ == "__main__":
    main()
