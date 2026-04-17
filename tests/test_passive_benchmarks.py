from __future__ import annotations

import unittest

import pandas as pd

from backtest.report import build_passive_benchmark_series


class PassiveBenchmarkTests(unittest.TestCase):
    def test_passive_1x_matches_notional_weighted_buy_hold(self) -> None:
        trades = pd.DataFrame(
            {
                "symbol": ["A", "B"],
                "entry_time": pd.to_datetime(["2024-01-01 00:00:00+00:00", "2024-01-01 00:00:00+00:00"], utc=True),
                "exit_time": pd.to_datetime(["2024-01-01 02:00:00+00:00", "2024-01-01 02:00:00+00:00"], utc=True),
                "notional_usdt": [700.0, 300.0],
                "net_pnl_usdt": [5.0, -2.0],
            }
        )
        symbol_frames = {
            "A": pd.DataFrame(
                {
                    "open_time": pd.to_datetime(
                        ["2024-01-01 00:00:00+00:00", "2024-01-01 01:00:00+00:00", "2024-01-01 02:00:00+00:00"], utc=True
                    ),
                    "close": [100.0, 105.0, 110.0],
                }
            ),
            "B": pd.DataFrame(
                {
                    "open_time": pd.to_datetime(
                        ["2024-01-01 00:00:00+00:00", "2024-01-01 01:00:00+00:00", "2024-01-01 02:00:00+00:00"], utc=True
                    ),
                    "close": [100.0, 90.0, 80.0],
                }
            ),
        }
        equity, summary = build_passive_benchmark_series(
            trades=trades,
            symbol_frames=symbol_frames,
            start_capital_usdt=70.0,
            maintenance_margin_rate=0.005,
            leverage_passive_10x=10.0,
        )
        self.assertFalse(equity.empty)
        p1 = summary["passive_1x"]
        # 49 * 10% + 21 * (-20%) = 4.9 - 4.2 = 0.7
        self.assertAlmostEqual(float(p1["end_value_usdt"]), 70.7, places=5)
        self.assertAlmostEqual(float(summary["strategy_end_value_usdt"]), 73.0, places=5)
        self.assertIn("passive_10x_liquidation", summary)
        self.assertIn("passive_1x_equity_usdt", equity.columns)
        self.assertIn("passive_10x_liquidation_equity_usdt", equity.columns)


if __name__ == "__main__":
    unittest.main()
