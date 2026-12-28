"""OHLC loading from the local parquet cache. No network, no TV code in the pipeline.

Bars are dropped into ``data/cache/<PAIR>_<GRANULARITY>.parquet`` once (see
``scripts/pull_tv.py`` for the one-off TV pull) and every run reads them from
disk.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from opening_range.config import get_config
from opening_range.data.schema import empty_ohlc, validate_ohlc

log = logging.getLogger(__name__)


def cache_path(cache_dir: Path, pair: str, granularity: str) -> Path:
    return cache_dir / f"{pair}_{granularity}.parquet"


def load_ohlc(
    pair: str,
    granularity: str = "M5",
    cache_dir: Path | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> pd.DataFrame:
    """Load OHLC for ``pair`` from the local parquet cache within ``[start, end]`` (UTC)."""
    cache_dir = cache_dir or Path(get_config().get("data.cache_dir", "data/cache"))
    path = cache_path(cache_dir, pair, granularity)
    if not path.exists():
        raise FileNotFoundError(f"No local data at {path}; drop a parquet there first")
    out = validate_ohlc(_read_cache(path))
    if start is not None:
        out = out[out.index >= _as_utc(start)]
    if end is not None:
        out = out[out.index <= _as_utc(end)]
    return out


# Back-compat alias for older notebook cells.
load_local_ohlc = load_ohlc


def _read_cache(path: Path) -> pd.DataFrame:
    try:
        return pd.read_parquet(path)
    except Exception:
        log.warning("Corrupt cache %s", path)
        return empty_ohlc()


def _as_utc(ts: datetime) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tz is None else t.tz_convert("UTC")
