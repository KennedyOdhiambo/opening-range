"""Intraday session engine.

Close-based entries fill at the signal close; stop/limit/target/protective
orders fill at their price when touched. Within a bar, price travels
prior close -> nearer extreme -> far extreme -> close, which decides
stop-vs-target order when both lie in one bar. Management (breakeven /
locked-profit stops) and time-outs follow the regime spec. One position
at a time per session; R8 fade->flip produces two sequential legs.
All simulation prices are in the session working scale; $ P&L converts
scaled points via multiplier / k.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import pandas as pd

from opening_range.config import get_config
from opening_range.data.sessions import Session
from opening_range.signals.regimes import assign_regime
from opening_range.signals.rules import plain_breakout_spec, session_specs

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
    "gross_usd",
    "costs_usd",
    "net_usd",
    "net_pct",
]


@dataclass
class EngineParams:
    fees_per_trade: float = 15.0
    slippage_scenario: str = "flat50"  # fees_only | flat50 | price_scaled
    slippage_flat: float = 50.0
    slippage_scaled_base: float = 50.0
    slippage_scaled_floor: float = 10.0
    contract_multiplier: float = 20.0  # $ per point
    capital_per_contract: float = 50000.0
    reference_price: float = 22000.0

    @classmethod
    def from_config(cls, profile: str | None = None) -> EngineParams:
        """Load base backtest settings, optionally overlaying an instrument profile.

        ``profile="MNQ"`` gives the Micro E-mini profile ($2/point, 0.1x costs);
        default/None uses the NQ (full E-mini) base settings.
        """
        cfg = get_config()
        bt = cfg.section("backtest")
        vals = {
            "fees_per_trade": float(bt.get("fees_per_trade", 15.0)),
            "slippage_scenario": str(bt.get("slippage", "flat50")),
            "slippage_flat": float(bt.get("slippage_flat", 50.0)),
            "slippage_scaled_base": float(bt.get("slippage_scaled_base", 50.0)),
            "slippage_scaled_floor": float(bt.get("slippage_scaled_floor", 10.0)),
            "contract_multiplier": float(bt.get("contract_multiplier", 20.0)),
            "capital_per_contract": float(bt.get("capital_per_contract", 50000.0)),
            "reference_price": float(cfg.get("scale.reference_price", 22000)),
        }
        if profile is not None:
            profiles = bt.get("profiles", {})
            if profile not in profiles:
                raise ValueError(f"Unknown backtest profile: {profile}")
            for key, value in profiles[profile].items():
                if key in vals:
                    vals[key] = float(value)
        return cls(**vals)

    def costs_usd(self, open_actual: float) -> float:
        slip = 0.0
        if self.slippage_scenario == "flat50":
            slip = self.slippage_flat
        elif self.slippage_scenario == "price_scaled":
            slip = max(
                self.slippage_scaled_floor,
                self.slippage_scaled_base * open_actual / self.reference_price,
            )
        elif self.slippage_scenario != "fees_only":
            raise ValueError(f"Unknown slippage scenario: {self.slippage_scenario}")
        return self.fees_per_trade + slip


@dataclass
class BacktestResult:
    trades_df: pd.DataFrame
    daily_pnl: pd.Series  # net $ per session date (0 for no-trade sessions)


def _path(prev_close: float, bar: pd.Series) -> list[float]:
    hi, lo, cl = float(bar["high"]), float(bar["low"]), float(bar["close"])
    extremes = sorted([hi, lo], key=lambda x: abs(x - prev_close))
    return [prev_close, extremes[0], extremes[1], cl]


def _between(level: float, a: float, b: float) -> bool:
    return min(a, b) <= level <= max(a, b)


def _bar_end(ts: pd.Timestamp) -> pd.Timestamp:
    """End timestamp of an execution bar (5m -> 13:00, 15m -> 16:00, 1h -> 17:00)."""
    t = ts.time()
    if t < time(13, 0):
        return ts + pd.Timedelta(minutes=5)
    if t < time(16, 0):
        return ts + pd.Timedelta(minutes=15)
    return ts + pd.Timedelta(hours=1)


def _scan_exit(sess: Session, st: dict, bars: pd.DataFrame | None = None) -> dict:
    """Scan execution bars for exits.

    st keys: direction, entry_price, start_idx, stop_price, target_price,
    be_at_pts, lock_at_pts, lock_to_pts, out_ts, flip, flip_check_ts,
    break_direction, follow_* (flip leg params).
    """
    bars = sess.exec_bars if bars is None else bars
    d = st["direction"]
    entry = st["entry_price"]
    stop = st["stop_price"]
    target = st["target_price"]
    be_applied = False
    lock_applied = False
    flip_checked = False
    stop_reason = "stop"
    idxs = [i for i in range(st["start_idx"], len(bars)) if bars.index[i] < st["out_ts"]]
    for i in idxs:
        bar = bars.iloc[i]
        prev_close = float(bars.iloc[i - 1]["close"]) if i > 0 else entry
        if i == st["start_idx"] and st.get("entry_intrabar"):
            prev_close = entry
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
                return {
                    "exit_price": lvl,
                    "exit_ts": bars.index[i],
                    "exit_reason": stop_reason if kind == "stop_exit" else kind,
                    "flipped": False,
                }
        # R8 flip check at the clock-hour close ending this bar
        if (
            st.get("flip")
            and not flip_checked
            and _bar_end(bars.index[i]) == st["flip_check_ts"]
        ):
            flip_checked = True
            close_px = float(bar["close"])
            bd = st["break_direction"]
            outside = close_px > sess.range_high if bd > 0 else close_px < sess.range_low
            if outside:
                return {
                    "exit_price": close_px,
                    "exit_ts": st["flip_check_ts"],
                    "exit_reason": "flip",
                    "flipped": True,
                    "flip_entry_price": close_px,
                    "flip_entry_idx": i + 1,
                }
    # time exit: close of the last execution bar starting before out_ts
    if idxs:
        last = bars.iloc[idxs[-1]]
        return {
            "exit_price": float(last["close"]),
            "exit_ts": st["out_ts"],
            "exit_reason": "time",
            "flipped": False,
        }
    return {"exit_price": entry, "exit_ts": st["out_ts"], "exit_reason": "time", "flipped": False}


def _resolve_entry(sess: Session, spec: dict, bars: pd.DataFrame):
    """Returns (entry_ts, entry_price, direction, entry_idx, intrabar) or None."""
    kind = spec["entry_kind"]
    if kind == "close":
        ts = pd.Timestamp(spec["entry_ts"])
        pos = int(bars.index.searchsorted(ts))
        if pos >= len(bars) or bars.index[pos] != ts:
            return None
        return ts, float(spec["entry_price"]), int(spec["direction"]), pos, False
    if kind == "limit":
        px, d = float(spec["entry_price"]), int(spec["direction"])
        for i in range(len(bars)):
            if bars.index[i] < spec["entry_from"] or bars.index[i] >= spec["latest_ts"]:
                continue
            bar = bars.iloc[i]
            touched = float(bar["low"]) <= px if d > 0 else float(bar["high"]) >= px
            if touched:
                return bars.index[i], px, d, i, True
        return None
    if kind == "oco":
        buy, sell = float(spec["buy_price"]), float(spec["sell_price"])
        for i in range(len(bars)):
            if bars.index[i] < spec["entry_from"] or bars.index[i] >= spec["latest_ts"]:
                continue
            bar = bars.iloc[i]
            hit_buy = float(bar["high"]) >= buy
            hit_sell = float(bar["low"]) <= sell
            if hit_buy and hit_sell:
                prev = float(bars.iloc[i - 1]["close"]) if i > 0 else buy
                if abs(buy - prev) <= abs(sell - prev):
                    return bars.index[i], buy, 1, i, True
                return bars.index[i], sell, -1, i, True
            if hit_buy:
                return bars.index[i], buy, 1, i, True
            if hit_sell:
                return bars.index[i], sell, -1, i, True
        return None
    raise ValueError(f"Unknown entry_kind: {kind}")


def _stop_price(spec: dict, direction: int, entry: float, sess: Session) -> float:
    if spec.get("stop_price") is not None:
        return float(spec["stop_price"])
    if spec.get("stop_mode") == "opposite_edge":
        return sess.range_low if direction > 0 else sess.range_high
    return entry - direction * float(spec["stop_pts"])


def _simulate_spec(
    sess: Session, spec: dict, params: EngineParams, bars: pd.DataFrame | None = None
) -> list[dict]:
    bars = sess.exec_bars if bars is None else bars
    resolved = _resolve_entry(sess, spec, bars)
    if resolved is None:
        return []
    entry_ts, entry_px, d, entry_idx, intrabar = resolved
    target = spec.get("target_price")
    st = {
        "direction": d,
        "entry_price": entry_px,
        "start_idx": entry_idx,
        "entry_intrabar": intrabar,
        "stop_price": _stop_price(spec, d, entry_px, sess),
        "target_price": float(target) if target is not None else None,
        "be_at_pts": spec.get("be_at_pts"),
        "lock_at_pts": spec.get("lock_at_pts"),
        "lock_to_pts": spec.get("lock_to_pts"),
        "out_ts": spec["out_ts"],
        "flip": bool(spec.get("flip")),
        "flip_check_ts": spec.get("flip_check_ts"),
        "break_direction": spec.get("break_direction", d),
    }
    legs = []
    cur_spec, cur_st, cur_entry_ts = spec, st, entry_ts
    while True:
        res = _scan_exit(sess, cur_st, bars)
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
        }
        cur_spec = dict(cur_spec)
        cur_spec["leg"] = "follow"
        cur_st = follow_st
        cur_entry_ts = res["exit_ts"]
    return legs


def _trade_record(
    sess: Session, spec: dict, entry_ts, st: dict, res: dict, params: EngineParams
) -> dict:
    d = int(st["direction"])
    entry_scaled = float(st["entry_price"])
    exit_scaled = float(res["exit_price"])
    gross_usd = d * (exit_scaled - entry_scaled) * params.contract_multiplier / sess.k
    costs = params.costs_usd(sess.open_actual)
    net = gross_usd - costs
    return {
        "session_date": sess.date,
        "assigned_regime": spec.get("assigned_regime", spec["regime"]),
        "rule_regime": spec["regime"],
        "leg": spec["leg"],
        "direction": "long" if d > 0 else "short",
        "entry_ts": entry_ts,
        "entry_price": entry_scaled / sess.k,
        "exit_ts": res["exit_ts"],
        "exit_price": exit_scaled / sess.k,
        "exit_reason": res["exit_reason"],
        "gross_usd": gross_usd,
        "costs_usd": costs,
        "net_usd": net,
        "net_pct": 100.0 * net / params.capital_per_contract,
    }


def run_backtest(
    sessions: list[Session],
    mapping: dict[str, str] | None = None,
    plain_breakout: bool = False,
    params: EngineParams | None = None,
) -> BacktestResult:
    params = params or EngineParams.from_config()
    records: list[dict] = []
    daily: dict = {}
    for sess in sessions:
        assigned = assign_regime(sess.width)
        if plain_breakout:
            specs = plain_breakout_spec(sess)
        else:
            eff = mapping.get(assigned, assigned) if mapping else assigned
            specs = session_specs(sess, assigned, eff) if eff is not None else []
        busy_until = None
        day_net = 0.0
        for spec in specs:
            legs = _simulate_spec(sess, spec, params, sess.exec_bars)
            for leg_spec, entry_ts, st, res in legs:
                if busy_until is not None and pd.Timestamp(entry_ts) < busy_until:
                    continue
                rec = _trade_record(sess, leg_spec, entry_ts, st, res, params)
                records.append(rec)
                day_net += rec["net_usd"]
                busy_until = pd.Timestamp(res["exit_ts"])
        daily[sess.date] = day_net
    trades = pd.DataFrame(records, columns=TRADE_COLUMNS)
    daily_pnl = pd.Series(daily, dtype=float).sort_index()
    daily_pnl.index = pd.DatetimeIndex(daily_pnl.index)
    return BacktestResult(trades, daily_pnl)
