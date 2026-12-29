"""Forward paper-trade log for the frozen Dukascopy Nasdaq-100 CFD rules.

Usage:
    .venv/bin/python scripts/forward_paper_log.py --lock   # create frozen snapshot + initialize
    .venv/bin/python scripts/forward_paper_log.py          # update log from newest local bars

The script refuses to run if the rule-bearing config sections differ from
``paper_trade_log/frozen_rules.json``. Forward records start at
``paper_trade.start_date``; historical bars before that date are never logged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime

import pandas as pd

from opening_range.backtest.bidask import build_bid_ask_sessions, run_backtest_bidask
from opening_range.backtest.engine import EngineParams
from opening_range.config import PROJECT_ROOT, get_config
from opening_range.data.loader import load_ohlc

LOG_DIR = PROJECT_ROOT / "paper_trade_log"
FROZEN_PATH = LOG_DIR / "frozen_rules.json"
TRADES_PATH = LOG_DIR / "paper_trades.csv"
EQUITY_PATH = LOG_DIR / "paper_equity.csv"
STATE_PATH = LOG_DIR / "paper_state.json"
LOCK_SECTIONS = ("session", "regimes", "scale", "backtest", "paper_trade")

TRADE_COLUMNS = [
    "session_date",
    "assigned_regime",
    "rule_regime",
    "leg",
    "direction",
    "entry_ts",
    "entry_price",
    "exit_ts",
    "exit_price",
    "exit_reason",
    "spread_usd",
    "commission_usd",
    "net_usd",
    "equity_after",
]
EQUITY_COLUMNS = ["date", "daily_pnl_usd", "equity_usd", "trades"]


def _rules_snapshot() -> dict:
    cfg = get_config()._data
    return {key: cfg.get(key, {}) for key in LOCK_SECTIONS}


def _hash(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(blob).hexdigest()


def _load_ask() -> pd.DataFrame:
    cache = PROJECT_ROOT / "data" / "cache"
    raw_files = sorted((cache / "dukascopy").glob("usatechidxusd-m5-ask-*.csv"))
    if raw_files:
        frame = pd.read_csv(raw_files[-1])
        frame["timestamp"] = pd.to_datetime(frame.pop("timestamp"), unit="ms", utc=True)
        return frame.set_index("timestamp").sort_index()
    parquet = cache / "USATECH_ASK_M5.parquet"
    if parquet.exists():
        return load_ohlc("USATECH_ASK", granularity="M5", cache_dir=cache)
    raise FileNotFoundError("No ask file found in data/cache/dukascopy or USATECH_ASK_M5.parquet")


def _write_empty(meta: dict) -> None:
    pd.DataFrame(columns=TRADE_COLUMNS).to_csv(TRADES_PATH, index=False)
    start = pd.Timestamp(meta["start_date"]).date()
    pd.DataFrame(
        [{"date": start.isoformat(), "daily_pnl_usd": 0.0, "equity_usd": meta["capital"], "trades": 0}]
    ).to_csv(EQUITY_PATH, index=False)
    STATE_PATH.write_text(
        json.dumps(
            {
                **meta,
                "last_processed_session": None,
                "trades_logged": 0,
                "equity_usd": meta["capital"],
                "updated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            },
            indent=2,
        )
    )


def lock() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    snapshot = {"locked_at_utc": datetime.now(UTC).isoformat(timespec="seconds"), "rules": _rules_snapshot()}
    snapshot["sha256"] = _hash(snapshot["rules"])
    FROZEN_PATH.write_text(json.dumps(snapshot, indent=2, default=str))
    meta = {
        "start_date": str(get_config().get("paper_trade.start_date")),
        "symbol": str(get_config().get("paper_trade.symbol")),
        "scale": str(get_config().get("paper_trade.scale")),
        "profile": str(get_config().get("paper_trade.profile")),
        "capital": float(get_config().get("paper_trade.capital", 10000.0)),
        "rules_sha256": snapshot["sha256"],
    }
    _write_empty(meta)
    print(f"Locked rules sha256={snapshot['sha256']}")
    print(f"Forward start {meta['start_date']} | {meta['symbol']} {meta['scale']} {meta['profile']}")


def update() -> None:
    if not FROZEN_PATH.exists():
        raise SystemExit("No frozen rules snapshot; run with --lock first")
    frozen = json.loads(FROZEN_PATH.read_text())
    current = _rules_snapshot()
    if _hash(current) != frozen["sha256"]:
        raise SystemExit(
            "Config rule sections differ from paper_trade_log/frozen_rules.json; "
            "refusing to append to the locked forward record"
        )
    meta = {
        "start_date": str(frozen["rules"]["paper_trade"]["start_date"]),
        "symbol": str(frozen["rules"]["paper_trade"]["symbol"]),
        "scale": str(frozen["rules"]["paper_trade"]["scale"]),
        "profile": str(frozen["rules"]["paper_trade"]["profile"]),
        "capital": float(frozen["rules"]["paper_trade"].get("capital", 10000.0)),
        "rules_sha256": frozen["sha256"],
    }
    start = pd.Timestamp(meta["start_date"]).date()
    cache = PROJECT_ROOT / "data" / "cache"
    bid = load_ohlc(meta["symbol"], granularity="M5", cache_dir=cache)
    ask = _load_ask()
    sessions = build_bid_ask_sessions(bid, ask, scale=meta["scale"])
    forward = [s for s in sessions if s.bid.date >= start]

    if not forward:
        _write_empty(meta)
        print(f"No complete sessions on/after {start}; forward log initialized with 0 trades.")
        return

    params = replace(
        EngineParams.from_config(profile=meta["profile"]),
        fees_per_trade=0.0,
        slippage_scenario="price_scaled",
    )
    params.capital_per_contract = meta["capital"]
    result = run_backtest_bidask(forward, params=params)
    trades = result.trades_df.copy()
    # Equity after each trade, in entry order within a session.
    trades = trades.sort_values(["session_date", "entry_ts", "leg"]).reset_index(drop=True)
    trades["equity_after"] = meta["capital"] + trades["net_usd"].cumsum()
    out_trades = trades[TRADE_COLUMNS].copy()
    out_trades.to_csv(TRADES_PATH, index=False)

    by_day = result.daily_pnl.sort_index()
    trade_counts = trades.groupby("session_date").size()
    rows = []
    first_day = by_day.index[0].date()
    if first_day > start:
        rows.append(
            {"date": start.isoformat(), "daily_pnl_usd": 0.0, "equity_usd": meta["capital"], "trades": 0}
        )
    equity = meta["capital"]
    for ts, pnl in by_day.items():
        equity += float(pnl)
        rows.append(
            {
                "date": ts.date().isoformat(),
                "daily_pnl_usd": float(pnl),
                "equity_usd": equity,
                "trades": int(trade_counts.get(ts.date(), 0)),
            }
        )
    pd.DataFrame(rows, columns=EQUITY_COLUMNS).to_csv(EQUITY_PATH, index=False)
    STATE_PATH.write_text(
        json.dumps(
            {
                **meta,
                "last_processed_session": by_day.index[-1].date().isoformat(),
                "trades_logged": int(len(trades)),
                "equity_usd": float(equity),
                "updated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            },
            indent=2,
        )
    )
    print(
        f"Updated forward log through {by_day.index[-1].date()}: "
        f"{len(trades)} trades, equity ${equity:,.2f}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock", action="store_true", help="create frozen rules snapshot and reset log")
    args = parser.parse_args()
    if args.lock:
        lock()
    else:
        update()


if __name__ == "__main__":
    main()
