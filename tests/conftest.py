"""Synthetic ET sessions for tests: 90 five-minute bars, 09:30-16:55 ET."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


def make_day(
    date: str, width: float = 80.0, base: float = 22000.0, mode: str = "up"
) -> pd.DataFrame:
    idx = pd.date_range(f"{date} 09:30", periods=90, freq="5min", tz="America/New_York")
    closes = np.full(90, base, dtype=float)
    if mode == "up":
        for i in range(6, 90):
            closes[i] = base + width + 50 + (i - 6) * 10
    elif mode == "down":
        for i in range(6, 90):
            closes[i] = base - width - 50 - (i - 6) * 10
    elif mode == "fade_r2":
        # break up by 10:15-10:45, back inside at the 11:00 close (bar 17), then drift down
        for i in range(6, 17):
            closes[i] = base + width + 80
        closes[17] = base
        for i in range(18, 90):
            closes[i] = base - (i - 17) * 10
    elif mode == "lock_r2":
        for i in range(6, 17):
            closes[i] = base + width + 40
        closes[17] = base
        for i in range(18, 22):
            closes[i] = base - (i - 17) * 50  # down to -200, triggers lock at -150
        for i in range(22, 30):
            closes[i] = base - 200 + (i - 21) * 35  # rebound through lock stop -50
        for i in range(30, 90):
            closes[i] = base + 20
    elif mode == "retest_r3":
        edge = base + width / 2
        for i in range(6, 12):
            closes[i] = edge + 60  # above range (break up)
        closes[12] = edge  # touch the broken edge
        for i in range(13, 90):
            closes[i] = edge + 20 + (i - 12) * 15
    elif mode == "up_then_down":
        for i in range(6, 18):
            closes[i] = base + width + 50 + (i - 6) * 30
        for i in range(18, 90):
            closes[i] = closes[17] - (i - 17) * 40
    df = pd.DataFrame(
        {"open": closes, "high": closes + 5, "low": closes - 5, "close": closes, "volume": 1.0},
        index=idx,
    )
    # opening range: bar0 spans the full width
    df.iloc[0, df.columns.get_loc("high")] = base + width / 2
    df.iloc[0, df.columns.get_loc("low")] = base - width / 2
    df.iloc[0, df.columns.get_loc("close")] = base
    df.iloc[0, df.columns.get_loc("open")] = base
    return df


def make_frame(*days: pd.DataFrame) -> pd.DataFrame:
    return pd.concat(list(days)).tz_convert("UTC")


@pytest.fixture
def up_day() -> pd.DataFrame:
    return make_day("2024-01-02", width=80, mode="up")
