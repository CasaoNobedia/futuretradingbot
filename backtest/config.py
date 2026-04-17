from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class BacktestConfig:
    data_dir: Path = Path("data")
    cache_dir: Path = Path("data/cache")
    results_dir: Path = Path("results")
    runs_dir: Path = Path("runs")
    quote_asset: str = "USDT"
    excluded_symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT", "XAUTUSDT", "PAXGUSDT")
    top_n_symbols: int = 10
    lookback_days: int = 90
    simulation_window_days: int | None = None
    interval: str = "1m"
    initial_margin_eur: float = 5.0
    eur_usdt_rate: float = 1.0
    leverage: float = 75.0
    target_price_change_pct: float = 0.09
    taker_fee_rate: float = 0.0005
    slippage_bps: float = 2.0
    maintenance_margin_rate: float = 0.005
    liquidation_pnl_mode: str = "full_margin_loss"
    random_seed: int = 42
    entry_probability: float = 0.5
    max_candles_per_request: int = 1500
    futures_base_url: str = "https://fapi.binance.com"
    test_name: str = "test1_randomentry_priceplus9_exit"
    display_name: str = "Test 1 Random Entry Price +9% Exit"
    summary_filename: str = "summary.csv"
    trades_csv_filename: str = "trades.csv"
    trades_parquet_filename: str = "trades.parquet"
    sensitivity_filename: str = "sensitivity.csv"
    equity_filename: str = "equity.csv"
    symbol_stats_filename: str = "symbol_stats.csv"
    metadata_filename: str = "metadata.json"
    sensitivity_slippage_bps: tuple[float, ...] = (1.0, 2.0, 3.0)
    sensitivity_fee_rates: tuple[float, ...] = (0.0004, 0.0005, 0.0006)
    symbols_override: tuple[str, ...] | None = None

    @property
    def initial_margin_usdt(self) -> float:
        return self.initial_margin_eur * self.eur_usdt_rate

    @property
    def position_notional_usdt(self) -> float:
        return self.initial_margin_usdt * self.leverage

    @property
    def slippage_rate(self) -> float:
        return self.slippage_bps / 10_000.0

    @property
    def run_output_dir(self) -> Path:
        return self.runs_dir / self.test_name / "latest"


@dataclass(frozen=True)
class SymbolMetadata:
    symbol: str
    quote_volume: float
    price_precision: int | None = None
    quantity_precision: int | None = None


@dataclass
class ExperimentArtifacts:
    symbol_data_paths: dict[str, Path] = field(default_factory=dict)
    summary_path: Path | None = None
    trades_csv_path: Path | None = None
    trades_parquet_path: Path | None = None
