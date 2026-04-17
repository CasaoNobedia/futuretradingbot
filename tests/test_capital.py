from __future__ import annotations

import unittest

import pandas as pd

from backtest.report import compute_isolated_capital_requirements


class IsolatedCapitalTests(unittest.TestCase):
    def test_empty_trades(self) -> None:
        out = compute_isolated_capital_requirements(pd.DataFrame())
        self.assertEqual(out["min_initial_wallet_usdt"], 0.0)
        self.assertEqual(out["peak_concurrent_positions"], 0)

    def test_sequential_non_overlapping(self) -> None:
        trades = pd.DataFrame(
            {
                "entry_time": pd.to_datetime(["2020-01-01", "2020-01-10"], utc=True),
                "exit_time": pd.to_datetime(["2020-01-02", "2020-01-11"], utc=True),
                "margin_usdt": [5.0, 5.0],
                "net_pnl_usdt": [0.0, 0.0],
            }
        )
        out = compute_isolated_capital_requirements(trades)
        self.assertAlmostEqual(float(out["min_initial_wallet_usdt"]), 5.0)
        self.assertEqual(int(out["peak_concurrent_positions"]), 1)
        self.assertAlmostEqual(float(out["peak_margin_usdt"]), 5.0)

    def test_two_overlapping_positions(self) -> None:
        trades = pd.DataFrame(
            {
                "entry_time": pd.to_datetime(["2020-01-01", "2020-01-01"], utc=True),
                "exit_time": pd.to_datetime(["2020-01-02", "2020-01-03"], utc=True),
                "margin_usdt": [5.0, 5.0],
                "net_pnl_usdt": [0.0, 0.0],
            }
        )
        out = compute_isolated_capital_requirements(trades)
        self.assertAlmostEqual(float(out["min_initial_wallet_usdt"]), 10.0)
        self.assertEqual(int(out["peak_concurrent_positions"]), 2)
        self.assertAlmostEqual(float(out["peak_margin_usdt"]), 10.0)

    def test_same_timestamp_open_before_close_pessimistic(self) -> None:
        """Close and open same time: open is processed first -> need both margins briefly."""
        trades = pd.DataFrame(
            {
                "entry_time": pd.to_datetime(["2020-01-01", "2020-01-02"], utc=True),
                "exit_time": pd.to_datetime(["2020-01-02", "2020-01-02"], utc=True),
                "margin_usdt": [5.0, 5.0],
                "net_pnl_usdt": [0.0, 0.0],
            }
        )
        out = compute_isolated_capital_requirements(trades)
        self.assertAlmostEqual(float(out["min_initial_wallet_usdt"]), 10.0)


if __name__ == "__main__":
    unittest.main()
