"""Trade-level bid/ask execution for the Dukascopy Nasdaq-100 CFD.

Signals and opening-range widths use the canonical bid bars (same as the
single-price engine), but every fill is priced on the correct side of the
book using aligned bid/ask data:

- long entry: buy at ask; long exit: sell at bid
- short entry: sell at bid; short exit: buy at ask

The ask file is used at the same timestamp as the bid bar. For close-based
entries/exits the spread of the completed bar immediately before the clock
time is used; for intrabar stop/limit/target fills the bar's close spread is
used. Stop orders gap-fill at the bar open when the bar opens through the
stop. This module is additive: the original single-price engine is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import pandas as pd

from opening_range.backtest.engine import (
    TRADE_COLUMNS,
    BacktestResult,
    EngineParams,
    _bar_end,
    _between,
    _path,
    _stop_price,
)
from opening_range.data.sessions import Session, build_sessions, et_zone, execution_bars
from opening_range.signals.regimes import assign_regime
from opening_range.signals.rules import plain_breakout_spec, session_specs

BIDASK_COLUMNS = TRADE_COLUMNS + [
    "entry_bid",
    "entry_ask",
    "exit_bid",
    "exit_ask",
    "spread_usd",
    "commission_usd",
    "total_cost_usd",
    "initial_stop_price",
    "risk_usd_1x",
]


@dataclass
class BidAskSession:
    """Bid session used for signals plus aligned ask bars in working scale."""

    bid: Session
    ask_bars: pd.DataFrame
    ask_exec: pd.DataFrame


def build_bid_ask_sessions(
    bid_df: pd.DataFrame, ask_df: pd.DataFrame, scale: str = "points"
) -> list[BidAskSession]:
    """Build sessions from bid bars and align ask bars on the exact same index."""
    bid_sessions = build_sessions(bid_df, scale=scale)
    ask_et = ask_df.tz_convert(et_zone())
    ask_groups = {d: day for d, day in ask_et.groupby(ask_et.index.date)}
    out: list[BidAskSession] = []
    for sess in bid_sessions:
        day = ask_groups.get(sess.date)
        if day is None:
            continue
        day = day[(day.index.time >= time(9, 30)) & (day.index.time < time(17, 0))]
        if not day.index.equals(sess.bars.index):
            continue
        ask_bars = day[["open", "high", "low", "close", "volume"]].astype(float).copy()
        if sess.k != 1.0:
            ask_bars = ask_bars.assign(
                open=ask_bars["open"] * sess.k,
                high=ask_bars["high"] * sess.k,
                low=ask_bars["low"] * sess.k,
                close=ask_bars["close"] * sess.k,
            )
        ask_exec = execution_bars(ask_bars)
        if not ask_exec.index.equals(sess.exec_bars.index):
            continue
        out.append(BidAskSession(bid=sess, ask_bars=ask_bars, ask_exec=ask_exec))
    return out


def _side_prices(side: str, fill: float, spread: float) -> tuple[float, float]:
    """Return (bid, ask) for a fill on ``side`` ('buy' or 'sell')."""
    if side == "buy":
        return fill - spread, fill
    return fill, fill + spread


def _resolve_entry_ba(sess: BidAskSession, spec: dict) -> dict | None:
    bid_bars = sess.bid.exec_bars
    ask_bars = sess.ask_exec
    kind = spec["entry_kind"]
    if kind == "close":
        ts = pd.Timestamp(spec["entry_ts"])
        pos = int(bid_bars.index.searchsorted(ts))
        if pos >= len(bid_bars) or bid_bars.index[pos] != ts or pos == 0:
            return None
        prev = pos - 1
        bid_px = float(bid_bars.iloc[prev]["close"])
        ask_px = float(ask_bars.iloc[prev]["close"])
        spread = ask_px - bid_px
        d = int(spec["direction"])
        fill = ask_px if d > 0 else bid_px
        entry_bid, entry_ask = bid_px, ask_px
        return {
            "entry_ts": ts,
            "entry_price": fill,
            "direction": d,
            "entry_idx": pos,
            "intrabar": False,
            "entry_spread": spread,
            "entry_bid": entry_bid,
            "entry_ask": entry_ask,
        }
    if kind == "limit":
        px, d = float(spec["entry_price"]), int(spec["direction"])
        for i in range(len(bid_bars)):
            ts = bid_bars.index[i]
            if ts < spec["entry_from"] or ts >= spec["latest_ts"]:
                continue
            bb, ab = bid_bars.iloc[i], ask_bars.iloc[i]
            touched = float(ab["low"]) <= px if d > 0 else float(bb["high"]) >= px
            if touched:
                spread = float(ab["close"]) - float(bb["close"])
                fill = px
                entry_bid, entry_ask = _side_prices("buy" if d > 0 else "sell", fill, spread)
                return {
                    "entry_ts": ts,
                    "entry_price": fill,
                    "direction": d,
                    "entry_idx": i,
                    "intrabar": True,
                    "entry_spread": spread,
                    "entry_bid": entry_bid,
                    "entry_ask": entry_ask,
                }
        return None
    if kind == "oco":
        buy, sell = float(spec["buy_price"]), float(spec["sell_price"])
        for i in range(len(bid_bars)):
            ts = bid_bars.index[i]
            if ts < spec["entry_from"] or ts >= spec["latest_ts"]:
                continue
            bb, ab = bid_bars.iloc[i], ask_bars.iloc[i]
            hit_buy = float(ab["high"]) >= buy
            hit_sell = float(bb["low"]) <= sell
            if not (hit_buy or hit_sell):
                continue
            if hit_buy and hit_sell:
                prev_bid = float(bid_bars.iloc[i - 1]["close"]) if i > 0 else buy
                choose_buy = abs(buy - prev_bid) <= abs(sell - prev_bid)
            else:
                choose_buy = bool(hit_buy)
            spread = float(ab["close"]) - float(bb["close"])
            if choose_buy:
                # Stop becomes a market order; gap through the stop fills at the open.
                fill = max(buy, float(ab["open"]))
                entry_bid, entry_ask = _side_prices("buy", fill, spread)
                d = 1
            else:
                fill = min(sell, float(bb["open"]))
                entry_bid, entry_ask = _side_prices("sell", fill, spread)
                d = -1
            return {
                "entry_ts": ts,
                "entry_price": fill,
                "direction": d,
                "entry_idx": i,
                "intrabar": True,
                "entry_spread": spread,
                "entry_bid": entry_bid,
                "entry_ask": entry_ask,
            }
        return None
    raise ValueError(f"Unknown entry_kind: {kind}")


def _exit_payload(
    price: float,
    ts: pd.Timestamp,
    reason: str,
    spread: float,
    d: int,
    extra: dict | None = None,
) -> dict:
    bid_px, ask_px = _side_prices("sell" if d > 0 else "buy", price, spread)
    out = {
        "exit_price": price,
        "exit_ts": ts,
        "exit_reason": reason,
        "flipped": False,
        "exit_spread": spread,
        "exit_bid": bid_px,
        "exit_ask": ask_px,
    }
    if extra:
        out.update(extra)
    return out


def _scan_exit_ba(sess: BidAskSession, st: dict) -> dict:
    bid_bars = sess.bid.exec_bars
    ask_bars = sess.ask_exec
    d = int(st["direction"])
    entry = float(st["entry_price"])
    stop = st["stop_price"]
    target = st["target_price"]
    be_applied = False
    lock_applied = False
    flip_checked = False
    stop_reason = "stop"
    # Long exits are evaluated on the bid; short exits on the ask.
    active_bars = bid_bars if d > 0 else ask_bars
    idxs = [i for i in range(st["start_idx"], len(active_bars)) if active_bars.index[i] < st["out_ts"]]
    for i in idxs:
        bar = active_bars.iloc[i]
        bb, ab = bid_bars.iloc[i], ask_bars.iloc[i]
        close_spread = float(ab["close"]) - float(bb["close"])
        open_spread = float(ab["open"]) - float(bb["open"])
        prev_close = float(active_bars.iloc[i - 1]["close"]) if i > 0 else entry
        if i == st["start_idx"] and st.get("entry_intrabar"):
            prev_close = entry
        # Gap through a resting stop at the open: fill at the open, not the stop.
        if stop is not None and not (i == st["start_idx"] and st.get("entry_intrabar")):
            open_px = float(bar["open"])
            if (d > 0 and open_px <= stop) or (d < 0 and open_px >= stop):
                return _exit_payload(
                    open_px, active_bars.index[i], stop_reason, open_spread, d
                )
        path = _path(prev_close, bar)
        for a, b in zip(path[:-1], path[1:], strict=False):
            cur = a
            guard = 0
            while guard < 6:
                guard += 1
                events = []
                if stop is not None and _between(stop, cur, b):
                    events.append((abs(stop - cur), "stop_exit", stop))
                if target is not None and _between(target, cur, b):
                    events.append((abs(target - cur), "target", target))
                if st.get("be_at_pts") and not be_applied:
                    lvl = entry + d * st["be_at_pts"]
                    if _between(lvl, cur, b):
                        events.append((abs(lvl - cur), "be", lvl))
                if st.get("lock_at_pts") and not lock_applied:
                    lvl = entry + d * st["lock_at_pts"]
                    if _between(lvl, cur, b):
                        events.append((abs(lvl - cur), "lock", lvl))
                if not events:
                    break
                events.sort(key=lambda e: e[0])
                _dist, kind, lvl = events[0]
                if kind == "be":
                    stop = entry
                    stop_reason = "breakeven"
                    be_applied = True
                    cur = lvl
                    continue
                if kind == "lock":
                    stop = entry + d * st["lock_to_pts"]
                    stop_reason = "lock"
                    lock_applied = True
                    cur = lvl
                    continue
                reason = stop_reason if kind == "stop_exit" else kind
                return _exit_payload(lvl, active_bars.index[i], reason, close_spread, d)
        if (
            st.get("flip")
            and not flip_checked
            and _bar_end(bid_bars.index[i]) == st["flip_check_ts"]
        ):
            flip_checked = True
            close_signal = float(bb["close"])
            bd = int(st["break_direction"])
            outside = (
                close_signal > sess.bid.range_high if bd > 0 else close_signal < sess.bid.range_low
            )
            if outside:
                exit_active = float(bar["close"])
                return _exit_payload(
                    exit_active,
                    st["flip_check_ts"],
                    "flip",
                    close_spread,
                    d,
                    {
                        "flipped": True,
                        "flip_entry_price": exit_active,
                        "flip_entry_idx": i + 1,
                        "flip_spread": close_spread,
                    },
                )
    if idxs:
        last_i = idxs[-1]
        last_active = active_bars.iloc[last_i]
        bb, ab = bid_bars.iloc[last_i], ask_bars.iloc[last_i]
        last_spread = float(ab["close"]) - float(bb["close"])
        return _exit_payload(
            float(last_active["close"]), st["out_ts"], "time", last_spread, d
        )
    return _exit_payload(entry, st["out_ts"], "time", float(st.get("entry_spread", 0.0)), d)


def _simulate_spec_ba(
    sess: BidAskSession, spec: dict, params: EngineParams
) -> list[tuple[dict, pd.Timestamp, dict, dict]]:
    resolved = _resolve_entry_ba(sess, spec)
    if resolved is None:
        return []
    d = resolved["direction"]
    entry_px = resolved["entry_price"]
    entry_ts = resolved["entry_ts"]
    target = spec.get("target_price")
    st = {
        "direction": d,
        "entry_price": entry_px,
        "start_idx": resolved["entry_idx"],
        "entry_intrabar": resolved["intrabar"],
        "stop_price": _stop_price(spec, d, entry_px, sess.bid),
        "target_price": float(target) if target is not None else None,
        "be_at_pts": spec.get("be_at_pts"),
        "lock_at_pts": spec.get("lock_at_pts"),
        "lock_to_pts": spec.get("lock_to_pts"),
        "out_ts": spec["out_ts"],
        "flip": bool(spec.get("flip")),
        "flip_check_ts": spec.get("flip_check_ts"),
        "break_direction": spec.get("break_direction", d),
        "entry_spread": resolved["entry_spread"],
        "entry_bid": resolved["entry_bid"],
        "entry_ask": resolved["entry_ask"],
    }
    legs = []
    cur_spec, cur_st, cur_entry_ts = spec, st, entry_ts
    while True:
        res = _scan_exit_ba(sess, cur_st)
        legs.append((cur_spec, cur_entry_ts, cur_st, res))
        if not res.get("flipped"):
            break
        bd = int(cur_spec["break_direction"])
        entry_px2 = float(res["flip_entry_price"])
        follow_st = {
            "direction": bd,
            "entry_price": entry_px2,
            "start_idx": int(res["flip_entry_idx"]),
            "entry_intrabar": False,
            "stop_price": entry_px2 - bd * float(cur_spec["follow_stop_pts"]),
            "target_price": entry_px2 + bd * float(cur_spec["follow_target_pts"]),
            "be_at_pts": None,
            "lock_at_pts": float(cur_spec.get("flip_lock_at_pts", 200.0)),
            "lock_to_pts": float(cur_spec.get("flip_lock_to_pts", 100.0)),
            "out_ts": cur_spec["flip_out_ts"],
            "flip": False,
            "flip_check_ts": None,
            "break_direction": bd,
            "entry_spread": float(res["flip_spread"]),
            "entry_bid": float(res["exit_bid"]),
            "entry_ask": float(res["exit_ask"]),
        }
        cur_spec = dict(cur_spec)
        cur_spec["leg"] = "follow"
        cur_st = follow_st
        cur_entry_ts = res["exit_ts"]
    return legs


def _trade_record_ba(
    sess: BidAskSession,
    spec: dict,
    entry_ts: pd.Timestamp,
    st: dict,
    res: dict,
    params: EngineParams,
) -> dict:
    d = int(st["direction"])
    k = sess.bid.k
    entry_scaled = float(st["entry_price"])
    exit_scaled = float(res["exit_price"])
    gross_usd = d * (exit_scaled - entry_scaled) * params.contract_multiplier / k
    commission = params.costs_usd(sess.bid.open_actual)
    spread_working = float(st["entry_spread"] if d > 0 else res["exit_spread"])
    spread_usd = spread_working * params.contract_multiplier / k
    entry_actual = entry_scaled / k
    exit_actual = exit_scaled / k
    initial_stop_scaled = st.get("stop_price")
    initial_stop_actual = (
        None if initial_stop_scaled is None else float(initial_stop_scaled) / k
    )
    risk_usd_1x = (
        abs(entry_actual - initial_stop_actual) * params.contract_multiplier
        if initial_stop_actual is not None
        else float("nan")
    )
    net = gross_usd - commission
    return {
        "session_date": sess.bid.date,
        "assigned_regime": spec.get("assigned_regime", spec["regime"]),
        "rule_regime": spec["regime"],
        "leg": spec["leg"],
        "direction": "long" if d > 0 else "short",
        "entry_ts": entry_ts,
        "entry_price": entry_actual,
        "exit_ts": res["exit_ts"],
        "exit_price": exit_actual,
        "exit_reason": res["exit_reason"],
        "gross_usd": gross_usd,
        "costs_usd": commission,
        "net_usd": net,
        "net_pct": 100.0 * net / params.capital_per_contract,
        "entry_bid": float(st["entry_bid"]) / k,
        "entry_ask": float(st["entry_ask"]) / k,
        "exit_bid": float(res["exit_bid"]) / k,
        "exit_ask": float(res["exit_ask"]) / k,
        "spread_usd": spread_usd,
        "commission_usd": commission,
        "total_cost_usd": spread_usd + commission,
        "initial_stop_price": initial_stop_actual,
        "risk_usd_1x": risk_usd_1x,
    }


def run_backtest_bidask(
    sessions: list[BidAskSession],
    mapping: dict[str, str] | None = None,
    plain_breakout: bool = False,
    params: EngineParams | None = None,
) -> BacktestResult:
    """Run the frozen rules with trade-level bid/ask execution.

    ``params.costs_usd`` should contain only explicit fees/commission; the
    spread is embedded in the bid/ask fills. Set ``fees_per_trade=0`` and
    ``slippage_scenario='fees_only'`` for spread-only results, or use the CFD
    profile with ``fees_per_trade=0`` and ``slippage_scenario='price_scaled'``
    for spread + volume commission.
    """
    params = params or EngineParams.from_config()
    records: list[dict] = []
    daily: dict = {}
    for sess in sessions:
        assigned = assign_regime(sess.bid.width)
        if plain_breakout:
            specs = plain_breakout_spec(sess.bid)
        else:
            eff = mapping.get(assigned, assigned) if mapping else assigned
            specs = session_specs(sess.bid, assigned, eff) if eff is not None else []
        busy_until = None
        day_net = 0.0
        for spec in specs:
            legs = _simulate_spec_ba(sess, spec, params)
            for leg_spec, entry_ts, st, res in legs:
                if busy_until is not None and pd.Timestamp(entry_ts) < busy_until:
                    continue
                rec = _trade_record_ba(sess, leg_spec, entry_ts, st, res, params)
                records.append(rec)
                day_net += rec["net_usd"]
                busy_until = pd.Timestamp(res["exit_ts"])
        daily[sess.bid.date] = day_net
    trades = pd.DataFrame(records, columns=BIDASK_COLUMNS)
    daily_pnl = pd.Series(daily, dtype=float).sort_index()
    daily_pnl.index = pd.DatetimeIndex(daily_pnl.index)
    return BacktestResult(trades, daily_pnl)
