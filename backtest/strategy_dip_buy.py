from __future__ import annotations

import pandas as pd


def generate_dip_buy_entries(frame: pd.DataFrame, dip_threshold: float = -0.06) -> pd.Series:
    """
    Entry rule:
    - Buy at current candle open if the PREVIOUS candle closed <= -6% vs its open.
    - This avoids lookahead bias.
    """
    candle_return = (frame["close"] / frame["open"]) - 1.0
    prev_dip = candle_return.shift(1) <= dip_threshold
    return prev_dip.fillna(False).astype(bool).rename("entry_signal")
