from __future__ import annotations

import unittest
from decimal import Decimal
from pathlib import Path

import pandas as pd

from backtest.strategy_dip_buy import generate_dip_buy_entries

from live.signals import candle_return, classify_hour_poll, parse_kline_row
from live.config import LiveTradingConfig
from live.state_store import BotState
from live.symbols import (
    SymbolFilters,
    filters_for_symbol,
    notional_ok,
    pick_symbols_for_live,
    round_price_for_order,
    round_quantity_for_order,
    tradable_usdt_perpetuals,
)


class TestStrategyReuse(unittest.TestCase):
    def test_dip_signal_matches_backtest_rule(self) -> None:
        frame = pd.DataFrame(
            {
                "open": [100.0, 100.0],
                "close": [90.0, 101.0],
            }
        )
        sig = generate_dip_buy_entries(frame, dip_threshold=-0.06)
        self.assertFalse(bool(sig.iloc[0]))
        self.assertTrue(bool(sig.iloc[1]))


class TestSignals(unittest.TestCase):
    def test_parse_and_return(self) -> None:
        row = [1_700_000_000_000, "100", "110", "90", "95", "0", 1_700_003_600_000, "0", "0", "0", "0", "0"]
        c = parse_kline_row(row)
        self.assertAlmostEqual(candle_return(c), -0.05)

    def test_classify_hour(self) -> None:
        self.assertEqual(classify_hour_poll(None, 1000), "warmup")
        self.assertEqual(classify_hour_poll(1000, 1000), "same_bar")
        self.assertEqual(classify_hour_poll(1000, 2000), "new_bar")


class TestSymbols(unittest.TestCase):
    def test_floor_and_round_qty(self) -> None:
        f = SymbolFilters(
            step_size=Decimal("0.1"),
            tick_size=Decimal("0.01"),
            min_qty=Decimal("0.1"),
            min_notional=Decimal("5"),
        )
        q = round_quantity_for_order(1.234, f)
        self.assertEqual(q, "1.2")
        self.assertTrue(notional_ok(q, 50.0, f))

    def test_pick_symbols_fallback_order(self) -> None:
        ranked = [("AAAUSDT", 10.0), ("BBBUSDT", 9.0), ("CCCUSDT", 8.0)]
        tradable = {"BBBUSDT", "CCCUSDT"}
        got = pick_symbols_for_live(ranked, tradable, 2)
        self.assertEqual(got, ["BBBUSDT", "CCCUSDT"])

    def test_tradable_filter(self) -> None:
        info = {
            "symbols": [
                {
                    "symbol": "FOOUSDT",
                    "contractType": "PERPETUAL",
                    "status": "TRADING",
                    "quoteAsset": "USDT",
                    "filters": [],
                },
                {
                    "symbol": "BARUSD_PERP",
                    "contractType": "PERPETUAL",
                    "status": "TRADING",
                    "quoteAsset": "USD",
                    "filters": [],
                },
            ]
        }
        self.assertEqual(tradable_usdt_perpetuals(info), {"FOOUSDT"})

    def test_filters_for_symbol(self) -> None:
        info = {
            "symbols": [
                {
                    "symbol": "ZZZUSDT",
                    "filters": [
                        {"filterType": "LOT_SIZE", "minQty": "0.01", "maxQty": "100", "stepSize": "0.01"},
                        {"filterType": "PRICE_FILTER", "tickSize": "0.001"},
                        {"filterType": "MIN_NOTIONAL", "notional": "6"},
                    ],
                }
            ]
        }
        f = filters_for_symbol(info, "ZZZUSDT")
        self.assertEqual(round_price_for_order(1.23456, f), "1.234")


class TestStateStore(unittest.TestCase):
    def test_roundtrip(self) -> None:
        st = BotState()
        st.get_symbol("BTCUSDT").last_seen_current_open_ms = 42
        p = Path(__file__).parent / "_tmp_live_state.json"
        try:
            st.save(p)
            st2 = BotState.load(p)
            self.assertEqual(st2.get_symbol("BTCUSDT").last_seen_current_open_ms, 42)
        finally:
            if p.exists():
                p.unlink()


class TestDotenvLoading(unittest.TestCase):
    def test_env_file_populates_api_vars(self) -> None:
        root = Path(self._temp_root())
        (root / ".env").write_text(
            "BINANCE_FUTURES_TESTNET_API_KEY=demokey\n"
            "BINANCE_FUTURES_TESTNET_API_SECRET=demosecret\n"
            "LIVE_DRY_RUN=0\n",
            encoding="utf-8",
        )
        stats_dir = root / "runs" / "test2_1h_dipminus6_buy" / "latest"
        stats_dir.mkdir(parents=True)
        (stats_dir / "symbol_stats.csv").write_text(
            "symbol,total_net_pnl_usdt\nBTCUSDT,1.0\n",
            encoding="utf-8",
        )
        cfg = LiveTradingConfig.from_environment(project_root=root)
        self.assertEqual(cfg.api_key, "demokey")
        self.assertEqual(cfg.api_secret, "demosecret")
        self.assertFalse(cfg.dry_run)

    def _temp_root(self) -> str:
        import tempfile

        return tempfile.mkdtemp()


class TestPickSymbolsErrors(unittest.TestCase):
    def test_raises_when_not_enough(self) -> None:
        ranked = [("AAAUSDT", 1.0)]
        tradable: set[str] = set()
        with self.assertRaises(RuntimeError):
            pick_symbols_for_live(ranked, tradable, 1)


if __name__ == "__main__":
    unittest.main()
