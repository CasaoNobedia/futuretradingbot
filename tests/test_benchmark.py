from __future__ import annotations

import unittest

import pandas as pd

from backtest.report import build_buy_and_hold_benchmark


class BuyAndHoldBenchmarkTests(unittest.TestCase):
    def test_builds_constant_leverage_reference_without_liquidation(self) -> None:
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

        equity, summary = build_buy_and_hold_benchmark(
            trades=trades,
            symbol_frames=symbol_frames,
            leverage=10.0,
            start_capital_usdt=70.0,
        )

        self.assertFalse(equity.empty)
        self.assertAlmostEqual(float(summary["start_capital_usdt"]), 70.0)
        self.assertAlmostEqual(float(summary["leverage"]), 10.0)
        self.assertEqual(set(summary["symbol_weights"].keys()), {"A", "B"})
        self.assertAlmostEqual(float(summary["symbol_weights"]["A"]), 0.7, places=6)
        self.assertAlmostEqual(float(summary["symbol_weights"]["B"]), 0.3, places=6)
        # benchmark_end: 70 + 490*(+10%) + 210*(-20%) = 77
        self.assertAlmostEqual(float(summary["benchmark_end_value_usdt"]), 77.0, places=6)
        # strategy_end: 70 + (5 - 2) = 73
        self.assertAlmostEqual(float(summary["strategy_end_value_usdt"]), 73.0, places=6)
        self.assertAlmostEqual(float(summary["outperformance_usdt"]), -4.0, places=6)


if __name__ == "__main__":
    unittest.main()
