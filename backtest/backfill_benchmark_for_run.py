"""
Erzeugt benchmark_equity.csv + benchmark_summary fuer einen bestehenden Run,
ohne den kompletten Backtest neu zu simulieren.

Voraussetzung: metadata.json mit trades_csv_path und cache_manifest (wie bei Test 2).

Beispiel (Projektroot):
    python -m backtest.backfill_benchmark_for_run
    python -m backtest.backfill_benchmark_for_run runs/test1_randomentry_priceplus9_exit/latest
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.report import build_passive_benchmark_series, compute_isolated_capital_requirements


def _resolve(root: Path, path_str: str) -> Path:
    p = Path(path_str)
    if p.is_absolute():
        return p
    return (root / p).resolve()


def backfill(run_dir: Path, project_root: Path) -> None:
    meta_path = run_dir / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"metadata.json fehlt: {meta_path}")

    metadata: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))
    trades_path = metadata.get("trades_csv_path")
    if not trades_path:
        raise ValueError("metadata ohne trades_csv_path")

    trades = pd.read_csv(_resolve(project_root, str(trades_path)), low_memory=False)
    if trades.empty:
        raise ValueError("trades.csv ist leer")

    cache_manifest = metadata.get("cache_manifest")
    if not isinstance(cache_manifest, dict) or not cache_manifest:
        raise ValueError("metadata ohne cache_manifest (Symbol-Caches)")

    symbol_frames: dict[str, pd.DataFrame] = {}
    for symbol, rel in cache_manifest.items():
        cp = _resolve(project_root, str(rel))
        if not cp.exists():
            raise FileNotFoundError(f"Cache fehlt fuer {symbol}: {cp}")
        symbol_frames[str(symbol)] = pd.read_csv(cp, low_memory=False)

    cfg = metadata.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("metadata ohne config")

    try:
        im_eur = float(cfg.get("initial_margin_eur", 0.0))
        eur_usdt = float(cfg.get("eur_usdt_rate", 1.0))
        initial_margin = im_eur * eur_usdt
    except (TypeError, ValueError):
        initial_margin = 0.0

    capital_requirements = compute_isolated_capital_requirements(trades)
    benchmark_start = float(capital_requirements.get("min_initial_wallet_usdt", 0.0) or 0.0)
    if benchmark_start <= 0.0:
        benchmark_start = float(initial_margin or 0.0)
    if benchmark_start <= 0.0:
        raise ValueError("Startkapital fuer Benchmark ist 0 (min_initial_wallet / initial_margin)")

    try:
        mm = float(cfg.get("maintenance_margin_rate", "0.005"))
    except (TypeError, ValueError):
        mm = 0.005
    benchmark_equity, benchmark_summary = build_passive_benchmark_series(
        trades=trades,
        symbol_frames=symbol_frames,
        start_capital_usdt=benchmark_start,
        maintenance_margin_rate=mm,
        leverage_passive_10x=10.0,
    )

    out_csv = run_dir / "benchmark_equity.csv"
    benchmark_equity.to_csv(out_csv, index=False)

    metadata["capital_requirements"] = capital_requirements
    metadata["benchmark_mode"] = "passive_1x_and_10x_isolated_liquidation"
    metadata["benchmark_summary"] = benchmark_summary
    metadata["benchmark_equity_path"] = str(out_csv.resolve())

    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"OK: {out_csv}")
    print(f"OK: metadata aktualisiert: {meta_path}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Benchmark-Daten fuer einen Run nachziehen.")
    parser.add_argument(
        "run_dir",
        nargs="?",
        default="runs/test2_1h_dipminus6_buy/latest",
        help="Pfad zum Run-Ordner (mit metadata.json)",
    )
    args = parser.parse_args()

    project_root = Path.cwd().resolve()
    run_dir = (project_root / args.run_dir).resolve()
    if not run_dir.is_dir():
        raise SystemExit(f"Run-Ordner nicht gefunden: {run_dir}")

    backfill(run_dir, project_root)


if __name__ == "__main__":
    main()
