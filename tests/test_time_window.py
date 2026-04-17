from __future__ import annotations

import unittest

import pandas as pd

from backtest.strategy_dip_buy import generate_dip_buy_entries
from backtest.time_window import clip_ohlcv_to_simulation_window


def _hourly_frame(num_hours: int, start: pd.Timestamp) -> pd.DataFrame:
    times = pd.date_range(start, periods=num_hours, freq="h", tz="UTC")
    close_times = times + pd.Timedelta(hours=1) - pd.Timedelta(milliseconds=1)
    return pd.DataFrame(
        {
            "open_time": times,
            "close_time": close_times,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 1.0,
        }
    )


class ClipSimulationWindowTests(unittest.TestCase):
    def test_long_history_clips_to_window_plus_one_padding_hour(self) -> None:
        start = pd.Timestamp("2020-01-01", tz="UTC")
        hours = 500 * 24
        frame = _hourly_frame(hours, start)
        clipped = clip_ohlcv_to_simulation_window(frame, "1h", 365)
        # Eine Padding-Kerze vor window_start, dann jede Stunde von window_start bis window_end (365d): 1 + 8760 + 1
        expected_rows = 365 * 24 + 2
        self.assertEqual(len(clipped), expected_rows)

        window_end = frame["open_time"].max()
        window_start = window_end - pd.Timedelta(days=365)
        pad_start = window_start - pd.Timedelta(hours=1)
        self.assertEqual(clipped["open_time"].iloc[0], pad_start)
        self.assertEqual(clipped["open_time"].iloc[-1], window_end)

    def test_short_history_keeps_all_rows(self) -> None:
        start = pd.Timestamp("2025-01-01", tz="UTC")
        frame = _hourly_frame(400, start)
        clipped = clip_ohlcv_to_simulation_window(frame, "1h", 365)
        self.assertEqual(len(clipped), 400)

    def test_first_in_window_row_has_previous_candle_for_dip_signal(self) -> None:
        start = pd.Timestamp("2020-01-01", tz="UTC")
        frame = _hourly_frame(500 * 24, start)
        clipped = clip_ohlcv_to_simulation_window(frame, "1h", 365)
        window_end = clipped["open_time"].max()
        window_start = window_end - pd.Timedelta(days=365)
        idx_first = int(clipped["open_time"].searchsorted(window_start))
        self.assertGreater(idx_first, 0)
        self.assertEqual(clipped["open_time"].iloc[idx_first - 1], window_start - pd.Timedelta(hours=1))
        signals = generate_dip_buy_entries(clipped, dip_threshold=-0.06)
        self.assertEqual(len(signals), len(clipped))

    def test_non_positive_window_returns_unchanged(self) -> None:
        frame = _hourly_frame(10, pd.Timestamp("2025-01-01", tz="UTC"))
        self.assertIs(clip_ohlcv_to_simulation_window(frame, "1h", 0), frame)


if __name__ == "__main__":
    unittest.main()
