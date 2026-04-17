from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class LiveTradingConfig:
    """Konfiguration für Demo-Futures (siehe LIVE_TESTNET.md)."""

    futures_base_url: str
    api_key: str
    api_secret: str
    symbol_stats_path: Path
    top_n_symbols: int
    dip_threshold: float
    target_price_change_pct: float
    leverage: float
    initial_margin_usdt: float
    taker_fee_rate: float
    maintenance_margin_rate: float
    slippage_bps: float
    recv_window_ms: int
    poll_interval_sec: float
    dry_run: bool
    state_path: Path
    log_level: str

    @property
    def slippage_rate(self) -> float:
        return self.slippage_bps / 10_000.0

    @property
    def position_notional_usdt(self) -> float:
        return self.initial_margin_usdt * self.leverage

    @classmethod
    def from_environment(cls, project_root: Path | None = None) -> LiveTradingConfig:
        root = project_root or _project_root()
        try:
            from dotenv import load_dotenv
        except ImportError:
            pass
        else:
            load_dotenv(root / ".env", override=False)
        base = os.environ.get(
            "BINANCE_FUTURES_BASE_URL",
            "https://demo-fapi.binance.com",
        ).rstrip("/")
        key = os.environ.get("BINANCE_FUTURES_TESTNET_API_KEY", os.environ.get("BINANCE_FUTURES_API_KEY", ""))
        secret = os.environ.get(
            "BINANCE_FUTURES_TESTNET_API_SECRET",
            os.environ.get("BINANCE_FUTURES_API_SECRET", ""),
        )
        stats = Path(
            os.environ.get(
                "LIVE_SYMBOL_STATS_PATH",
                str(root / "runs" / "test2_1h_dipminus6_buy" / "latest" / "symbol_stats.csv"),
            )
        )
        if not stats.is_absolute():
            stats = (root / stats).resolve()
        state_path = Path(os.environ.get("LIVE_STATE_PATH", str(root / "live" / "state.json")))
        if not state_path.is_absolute():
            state_path = (root / state_path).resolve()

        return cls(
            futures_base_url=base,
            api_key=key.strip(),
            api_secret=secret.strip(),
            symbol_stats_path=stats,
            top_n_symbols=_env_int("LIVE_TOP_N", 5),
            dip_threshold=_env_float("LIVE_DIP_THRESHOLD", -0.06),
            target_price_change_pct=_env_float("LIVE_TARGET_PRICE_CHANGE_PCT", 0.09),
            leverage=_env_float("LIVE_LEVERAGE", 75.0),
            initial_margin_usdt=_env_float("LIVE_INITIAL_MARGIN_USDT", 5.0),
            taker_fee_rate=_env_float("LIVE_TAKER_FEE_RATE", 0.0005),
            maintenance_margin_rate=_env_float("LIVE_MAINTENANCE_MARGIN_RATE", 0.005),
            slippage_bps=_env_float("LIVE_SLIPPAGE_BPS", 2.0),
            recv_window_ms=_env_int("LIVE_RECV_WINDOW_MS", 10_000),
            poll_interval_sec=_env_float("LIVE_POLL_INTERVAL_SEC", 20.0),
            dry_run=_env_bool("LIVE_DRY_RUN", True),
            state_path=state_path,
            log_level=os.environ.get("LIVE_LOG_LEVEL", "INFO").upper(),
        )

    def require_credentials(self) -> None:
        if self.dry_run:
            return
        if not self.api_key or not self.api_secret:
            raise RuntimeError(
                "API-Zugangsdaten fehlen. Setze BINANCE_FUTURES_TESTNET_API_KEY und "
                "BINANCE_FUTURES_TESTNET_API_SECRET oder LIVE_DRY_RUN=1."
            )
