"""ET session slicing: opening range, completeness filter, close series."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pandas as pd

from opening_range.config import get_config


def et_zone() -> ZoneInfo:
    return ZoneInfo(str(get_config().get("session.timezone", "America/New_York")))


@dataclass
class Session:
    date: date
    bars: pd.DataFrame  # 5-min bars, ET index, prices in working scale
    open_actual: float  # 09:30 open, actual (unscaled) price
    range_high: float
    range_low: float
    width: float  # points, working scale
    k: float = 1.0  # percent-scale factor (1.0 for points scale)
    exec_bars: pd.DataFrame | None = None  # paper §3.2 execution resolution

    def __post_init__(self) -> None:
        if self.exec_bars is None:
            self.exec_bars = execution_bars(self.bars)

    def at(self, hhmm: str) -> pd.Timestamp:
        h, m = (int(x) for x in hhmm.split(":"))
        return pd.Timestamp(datetime.combine(self.date, time(h, m), tzinfo=et_zone()))


def _complete(day: pd.DataFrame) -> bool:
    """Paper completeness: bars 10:00-13:00 present; quarter closes 13:00-16:00."""
    starts = set(day.index)
    tz = et_zone()
    d = day.index[0].date()

    def ts(h: int, m: int) -> pd.Timestamp:
        return pd.Timestamp(datetime.combine(d, time(h, m), tzinfo=tz))

    opening = [ts(9, 30 + 5 * i) for i in range(6)]  # 09:30-09:55, full range
    if any(t not in starts for t in opening):
        return False
    morning = [ts(10, 0) + pd.Timedelta(minutes=5 * i) for i in range(36)]  # 10:00-12:55
    if any(t not in starts for t in morning):
        return False
    # closing 5m bar of every quarter hour 13:00-16:00 starts 12:55, 13:10, ..., 15:55
    quarter_closes = [ts(12, 55) + pd.Timedelta(minutes=15 * i) for i in range(13)]
    return all(t in starts for t in quarter_closes)


def build_sessions(df: pd.DataFrame, scale: str = "percent") -> list[Session]:
    """Slice UTC OHLC into complete ET sessions with opening ranges assigned."""
    if df.empty:
        return []
    et = df.tz_convert(et_zone())
    ref = float(get_config().get("scale.reference_price", 22000))
    sessions: list[Session] = []
    for d, day in et.groupby(et.index.date):
        day = day[(day.index.time >= time(9, 30)) & (day.index.time < time(17, 0))]
        if day.empty or not _complete(day):
            continue
        opening = day[(day.index.time >= time(9, 30)) & (day.index.time < time(10, 0))]
        open_actual = float(day.iloc[0]["open"])
        k = ref / open_actual if scale == "percent" and open_actual > 0 else 1.0
        bars = day.copy()
        if k != 1.0:
            bars = bars.assign(
                open=bars["open"] * k,
                high=bars["high"] * k,
                low=bars["low"] * k,
                close=bars["close"] * k,
            )
        sessions.append(
            Session(
                date=d,
                bars=bars,
                open_actual=open_actual,
                range_high=float(opening["high"].max() * k),
                range_low=float(opening["low"].min() * k),
                width=float((opening["high"].max() - opening["low"].min()) * k),
                k=k,
            )
        )
    return sessions


def audit_sessions(df: pd.DataFrame, scale: str = "percent") -> dict:
    """Counts for the data audit: ET dates seen vs complete sessions kept."""
    if df.empty:
        return {"dates_seen": 0, "sessions_complete": 0}
    et = df.tz_convert(et_zone())
    dates = set(et.index.date)
    kept = build_sessions(df, scale=scale)
    return {"dates_seen": len(dates), "sessions_complete": len(kept)}


def bucket_closes(bars: pd.DataFrame, minutes: int) -> pd.Series:
    """Close of each aggregation bucket, indexed by bucket end time (ET)."""
    if bars.empty:
        return pd.Series(dtype=float)
    span = pd.Timedelta(minutes=minutes)
    ends = bars.index.floor(f"{minutes}min") + span
    return bars["close"].groupby(ends).last().sort_index()


def fifteen_min_closes(bars: pd.DataFrame) -> pd.Series:
    return bucket_closes(bars, 15)


def hourly_closes(bars: pd.DataFrame) -> pd.Series:
    return bucket_closes(bars, 60)


def hourly_bar(bars: pd.DataFrame, close_time: pd.Timestamp) -> pd.DataFrame:
    """5-min bars in the hourly bucket ending at ``close_time``."""
    start = close_time - pd.Timedelta(hours=1)
    return bars[(bars.index >= start) & (bars.index < close_time)]


def execution_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Paper §3.2 engine resolution, indexed by bar start (ET).

    5-min bars 10:00-12:55, 15-min bars 13:00-15:45, one hourly bar 16:00-17:00.
    """
    if bars.empty:
        return bars[["open", "high", "low", "close"]].copy()
    t = bars.index.time
    morning = bars[(t >= time(10, 0)) & (t < time(13, 0))]
    afternoon = bars[(t >= time(13, 0)) & (t < time(16, 0))]
    last_hour = bars[(t >= time(16, 0)) & (t < time(17, 0))]
    parts = [morning[["open", "high", "low", "close"]]]
    if not afternoon.empty:
        afternoon = (
            afternoon.resample("15min", label="left", closed="left")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
            .dropna(subset=["open"])
        )
        parts.append(afternoon[["open", "high", "low", "close"]])
    if not last_hour.empty:
        hour_ts = pd.Timestamp(
            datetime.combine(bars.index[0].date(), time(16, 0), tzinfo=bars.index.tz)
        )
        hour = pd.DataFrame(
            {
                "open": [float(last_hour.iloc[0]["open"])],
                "high": [float(last_hour["high"].max())],
                "low": [float(last_hour["low"].min())],
                "close": [float(last_hour.iloc[-1]["close"])],
            },
            index=pd.DatetimeIndex([hour_ts], name="timestamp"),
        )
        parts.append(hour)
    return pd.concat(parts)
