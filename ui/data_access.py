from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st


RUNS_DIR = Path("runs")


def discover_runs(runs_dir: Path = RUNS_DIR) -> list[dict]:
    runs: list[dict] = []
    if not runs_dir.exists():
        return runs

    for test_dir in sorted([path for path in runs_dir.iterdir() if path.is_dir()]):
        latest_dir = test_dir / "latest"
        metadata_path = latest_dir / "metadata.json"
        if not metadata_path.exists():
            continue

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        try:
            sort_mtime = float(metadata_path.stat().st_mtime)
        except OSError:
            sort_mtime = 0.0
        runs.append(
            {
                "test_name": metadata.get("test_name", test_dir.name),
                "display_name": metadata.get("display_name", test_dir.name),
                "created_at": metadata.get("created_at", ""),
                "run_dir": latest_dir,
                "metadata": metadata,
                "_sort_mtime": sort_mtime,
            }
        )

    def _created_at_key(item: dict) -> datetime:
        raw = item.get("created_at") or ""
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except Exception:
            return datetime.min

    # Neueste Runs zuerst: Datei-mtime (zuverlässig), bei Gleichstand created_at aus metadata.
    runs.sort(key=lambda item: (float(item.get("_sort_mtime", 0.0)), _created_at_key(item)), reverse=True)
    for item in runs:
        item.pop("_sort_mtime", None)
    return runs


def _load_csv(path_str: str | None) -> pd.DataFrame:
    if not path_str:
        return pd.DataFrame()
    path = Path(path_str)
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, low_memory=False)


@st.cache_data(show_spinner=False)
def load_run_bundle(run_input: str | dict) -> dict[str, pd.DataFrame | dict]:
    # Backward compatible: accept either metadata path (new) or run dict (old callers).
    if isinstance(run_input, dict):
        metadata = run_input.get("metadata")
        if not isinstance(metadata, dict):
            metadata_path = run_input.get("metadata_path")
            if isinstance(metadata_path, str):
                metadata = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
            else:
                raise ValueError("Ungueltiger Run-Input: metadata fehlt.")
    elif isinstance(run_input, str):
        metadata = json.loads(Path(run_input).read_text(encoding="utf-8"))
    else:
        raise TypeError("run_input muss str oder dict sein.")

    bundle = {
        "metadata": metadata,
        "summary": _load_csv(metadata.get("summary_path")),
        "trades": _load_csv(metadata.get("trades_csv_path")),
        "sensitivity": _load_csv(metadata.get("sensitivity_path")),
        "equity": _load_csv(metadata.get("equity_path")),
        "benchmark_equity": _load_csv(metadata.get("benchmark_equity_path")),
        "symbol_stats": _load_csv(metadata.get("symbol_stats_path")),
    }

    trades = bundle["trades"]
    if isinstance(trades, pd.DataFrame) and not trades.empty:
        for col in ("entry_time", "exit_time"):
            if col in trades.columns:
                trades[col] = pd.to_datetime(trades[col], utc=True, errors="coerce")

    equity = bundle["equity"]
    if isinstance(equity, pd.DataFrame) and not equity.empty and "exit_time" in equity.columns:
        equity["exit_time"] = pd.to_datetime(equity["exit_time"], utc=True, errors="coerce")
    benchmark_equity = bundle["benchmark_equity"]
    if isinstance(benchmark_equity, pd.DataFrame) and not benchmark_equity.empty and "timestamp" in benchmark_equity.columns:
        benchmark_equity["timestamp"] = pd.to_datetime(benchmark_equity["timestamp"], utc=True, errors="coerce")

    return bundle


def filter_trades(
    trades: pd.DataFrame,
    symbols: list[str] | None = None,
    exit_reasons: list[str] | None = None,
    only_winners: bool = False,
    only_losers: bool = False,
) -> pd.DataFrame:
    filtered = trades
    if symbols:
        filtered = filtered[filtered["symbol"].isin(symbols)]
    if exit_reasons:
        filtered = filtered[filtered["exit_reason"].isin(exit_reasons)]
    if only_winners:
        filtered = filtered[filtered["net_pnl_usdt"] > 0]
    if only_losers:
        filtered = filtered[filtered["net_pnl_usdt"] < 0]
    return filtered
