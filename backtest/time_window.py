from __future__ import annotations

import pandas as pd

from backtest.data_loader import interval_to_millis


def clip_ohlcv_to_simulation_window(
    frame: pd.DataFrame,
    interval: str,
    simulation_window_days: int,
) -> pd.DataFrame:
    """
    Schneidet OHLCV auf ein rollierendes Fenster [window_end - N Tage, window_end],
    wobei window_end = max(open_time). Eine Kerze vor dem Fensterstart bleibt erhalten,
    damit generate_dip_buy_entries (shift(1)) fuer die erste Kerze im Fenster eine
    Vor-Kerze hat.
    """
    if simulation_window_days <= 0:
        return frame
    if frame.empty or "open_time" not in frame.columns:
        return frame

    one_step = pd.Timedelta(milliseconds=interval_to_millis(interval))
    window_end = frame["open_time"].max()
    window_start = window_end - pd.Timedelta(days=simulation_window_days)
    pad_start = window_start - one_step

    clipped = frame.loc[frame["open_time"] >= pad_start].copy()
    return clipped.reset_index(drop=True)
