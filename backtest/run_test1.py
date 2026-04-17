from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from dataclasses import asdict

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
from backtest.strategy_random_entry import generate_random_entries


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    config = BacktestConfig()
    loader = BinanceFuturesDataLoader(config)
    backtester = FuturesBacktester(config)

    symbols = loader.get_top_symbols()
    manifest_path = loader.save_symbol_manifest(symbols)
    all_trades: list[pd.DataFrame] = []
    cache_manifest: dict[str, str] = {}
    symbol_frames: dict[str, pd.DataFrame] = {}

    for offset, metadata in enumerate(symbols):
        frame, cache_path = loader.load_symbol_history(metadata.symbol)
        symbol_frames[metadata.symbol] = frame
        signals = generate_random_entries(frame, config, symbol_seed_offset=offset)
        trades = backtester.run_symbol_backtest(metadata.symbol, frame, signals)
        if not trades.empty:
            all_trades.append(trades)
        cache_manifest[metadata.symbol] = str(cache_path)
        print(f"{metadata.symbol}: candles={len(frame)} trades={len(trades)}")

    if all_trades:
        trades = pd.concat(all_trades, ignore_index=True)
    else:
        trades = pd.DataFrame()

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

    # Legacy pointer for convenience.
    (config.results_dir / f"{config.test_name}_run_metadata.json").write_text(
        metadata_path.read_text(encoding="utf-8"),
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
    print(f"Equity saved to: {output_paths.equity_path}")
    print(f"Run metadata: {metadata_path}")


if __name__ == "__main__":
    main()
