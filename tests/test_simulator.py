from __future__ import annotations

import math
import unittest

from backtest.simulator import (
    calculate_entry_fee,
    calculate_liquidation_price,
    calculate_target_price,
)


class SimulatorMathTests(unittest.TestCase):
    def test_entry_fee_uses_notional(self) -> None:
        self.assertAlmostEqual(calculate_entry_fee(375.0, 0.0005), 0.1875)

    def test_target_price_matches_plus_9_percent_price_move(self) -> None:
        target_price = calculate_target_price(100.0, target_price_change_pct=0.09)
        self.assertAlmostEqual(target_price, 109.0, places=6)

    def test_liquidation_price_is_below_entry_for_long(self) -> None:
        liquidation_price = calculate_liquidation_price(
            100.0,
            leverage=75.0,
            maintenance_margin_rate=0.005,
            taker_fee_rate=0.0005,
        )
        self.assertTrue(liquidation_price < 100.0)
        self.assertTrue(math.isclose(liquidation_price, 99.21666666666667, rel_tol=1e-9))


if __name__ == "__main__":
    unittest.main()
