from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.config import BacktestConfig


def generate_random_entries(frame: pd.DataFrame, config: BacktestConfig, symbol_seed_offset: int = 0) -> pd.Series:
    rng = np.random.default_rng(config.random_seed + symbol_seed_offset)
    mask = rng.random(len(frame)) < config.entry_probability
    return pd.Series(mask, index=frame.index, name="entry_signal")
