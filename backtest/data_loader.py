from __future__ import annotations

import time
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import requests

from backtest.config import BacktestConfig, SymbolMetadata


KLINE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_asset_volume",
    "number_of_trades",
    "taker_buy_base_asset_volume",
    "taker_buy_quote_asset_volume",
    "ignore",
]


def interval_to_millis(interval: str) -> int:
    unit = interval[-1]
    value = int(interval[:-1])
    if unit == "m":
        return value * 60_000
    if unit == "h":
        return value * 60 * 60_000
    if unit == "d":
        return value * 24 * 60 * 60_000
    raise ValueError(f"Nicht unterstuetztes Interval: {interval}")


class BinanceFuturesDataLoader:
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "cursor-backtest/1.0"})

    def _get(self, path: str, params: dict) -> list | dict:
        response = self.session.get(
            f"{self.config.futures_base_url}{path}",
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        return response.json()

    def ensure_directories(self) -> None:
        self.config.data_dir.mkdir(parents=True, exist_ok=True)
        self.config.cache_dir.mkdir(parents=True, exist_ok=True)
        self.config.results_dir.mkdir(parents=True, exist_ok=True)

    def get_top_symbols(self) -> list[SymbolMetadata]:
        if self.config.symbols_override:
            return [SymbolMetadata(symbol=symbol, quote_volume=0.0) for symbol in self.config.symbols_override]

        exchange_info = self._get("/fapi/v1/exchangeInfo", {})
        ticker_rows = self._get("/fapi/v1/ticker/24hr", {})

        tradable_symbols = {
            row["symbol"]: row
            for row in exchange_info["symbols"]
            if row["contractType"] == "PERPETUAL"
            and row["status"] == "TRADING"
            and row["quoteAsset"] == self.config.quote_asset
        }

        ranked: list[SymbolMetadata] = []
        for ticker in ticker_rows:
            symbol = ticker["symbol"]
            if symbol not in tradable_symbols:
                continue
            if not symbol.isascii():
                continue
            if symbol in self.config.excluded_symbols:
                continue
            if any(token in symbol for token in ("BULL", "BEAR", "UP", "DOWN")):
                continue

            info = tradable_symbols[symbol]
            ranked.append(
                SymbolMetadata(
                    symbol=symbol,
                    quote_volume=float(ticker.get("quoteVolume", 0.0)),
                    price_precision=info.get("pricePrecision"),
                    quantity_precision=info.get("quantityPrecision"),
                )
            )

        ranked.sort(key=lambda item: item.quote_volume, reverse=True)
        return ranked[: self.config.top_n_symbols]

    def _cache_path(self, symbol: str) -> Path:
        return self.config.cache_dir / f"{symbol}_{self.config.interval}_{self.config.lookback_days}d.csv"

    def fetch_klines(self, symbol: str) -> pd.DataFrame:
        end_ms = int(time.time() * 1000)
        start_ms = end_ms - (self.config.lookback_days * 24 * 60 * 60 * 1000)
        interval_ms = interval_to_millis(self.config.interval)
        rows: list[list] = []
        cursor = start_ms

        while cursor < end_ms:
            batch = self._get(
                "/fapi/v1/klines",
                {
                    "symbol": symbol,
                    "interval": self.config.interval,
                    "startTime": cursor,
                    "endTime": end_ms,
                    "limit": self.config.max_candles_per_request,
                },
            )
            if not batch:
                break

            rows.extend(batch)
            last_open_time = int(batch[-1][0])
            next_cursor = last_open_time + interval_ms
            if next_cursor <= cursor:
                break
            cursor = next_cursor

            if len(batch) < self.config.max_candles_per_request:
                break

            time.sleep(0.05)

        frame = pd.DataFrame(rows, columns=KLINE_COLUMNS)
        if frame.empty:
            raise RuntimeError(f"Keine Kline-Daten fuer {symbol} erhalten.")

        numeric_columns = [
            "open",
            "high",
            "low",
            "close",
            "volume",
            "quote_asset_volume",
            "taker_buy_base_asset_volume",
            "taker_buy_quote_asset_volume",
        ]
        frame[numeric_columns] = frame[numeric_columns].astype(float)
        frame["open_time"] = pd.to_datetime(frame["open_time"], unit="ms", utc=True)
        frame["close_time"] = pd.to_datetime(frame["close_time"], unit="ms", utc=True)
        frame = frame.drop_duplicates(subset=["open_time"]).sort_values("open_time").reset_index(drop=True)
        return frame

    def load_symbol_history(self, symbol: str, refresh: bool = False) -> tuple[pd.DataFrame, Path]:
        self.ensure_directories()
        cache_path = self._cache_path(symbol)
        if cache_path.exists() and not refresh:
            frame = pd.read_csv(cache_path, parse_dates=["open_time", "close_time"])
            return frame, cache_path

        frame = self.fetch_klines(symbol)
        frame.to_csv(cache_path, index=False)
        return frame, cache_path

    def save_symbol_manifest(self, symbols: list[SymbolMetadata]) -> Path:
        self.ensure_directories()
        manifest_path = self.config.data_dir / "symbol_manifest.csv"
        pd.DataFrame([asdict(item) for item in symbols]).to_csv(manifest_path, index=False)
        return manifest_path
