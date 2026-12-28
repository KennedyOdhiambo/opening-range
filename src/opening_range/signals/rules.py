"""R1-R9 trade rules: session + regime -> order spec(s) for the engine.

A spec is a plain dict. ``entry_kind`` is one of:
  close  - concrete entry_ts/entry_price/direction (filled at that close)
  limit  - resting limit at entry_price from entry_from until latest_ts
  oco    - buy/sell stops at buy_price/sell_price from entry_from until latest_ts
Engine resolves fills, stops, targets, management, and time-outs.
All prices are in the session's working scale (percent-scaled or points).
"""

from __future__ import annotations

import pandas as pd

from opening_range.config import get_config
from opening_range.data.sessions import Session, fifteen_min_closes, hourly_bar, hourly_closes


def _cfg(regime: str) -> dict:
    return get_config().section("regimes").get(regime, {})


def _first_break(sess: Session, latest: str) -> tuple[pd.Timestamp, float, int] | None:
    """First 15-min close outside the range at or before ``latest`` (ET hh:mm).

    Returns (close_time, close_price, break_direction) or None.
    """
    latest_ts = sess.at(latest)
    closes = fifteen_min_closes(sess.bars)
    for ts, px in closes.items():
        if ts <= sess.at("10:00") or ts > latest_ts:
            continue
        if px > sess.range_high:
            return ts, float(px), 1
        if px < sess.range_low:
            return ts, float(px), -1
    return None


def _next_hour_close(closes: pd.Series, after: pd.Timestamp, latest: str, sess: Session):
    for ts, px in closes.items():
        if after < ts <= sess.at(latest):
            return ts, float(px)
    return None


def _spec(sess, regime, leg, **kw) -> dict:
    base = {
        "session_date": sess.date,
        "regime": regime,
        "leg": leg,
        "entry_kind": None,
        "entry_ts": None,
        "entry_from": None,
        "latest_ts": None,
        "entry_price": None,
        "buy_price": None,
        "sell_price": None,
        "direction": None,
        "stop_price": None,
        "stop_pts": None,
        "target_price": None,
        "be_at_pts": None,
        "lock_at_pts": None,
        "lock_to_pts": None,
        "out_ts": None,
        "flip": False,
        "flip_check_ts": None,
        "follow_stop_pts": None,
        "follow_target_pts": None,
        "flip_lock_at_pts": None,
        "flip_lock_to_pts": None,
        "flip_out_ts": None,
    }
    base.update(kw)
    return base


def _far_side_stop(sess: Session, direction: int) -> float:
    return sess.range_low if direction > 0 else sess.range_high


def _r1(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R1")
    closes = fifteen_min_closes(sess.bars)
    for ts, px in closes.items():
        if ts < sess.at("10:15") or ts > sess.at("14:00"):
            continue
        if px > sess.range_high or px < sess.range_low:
            d = 1 if px > sess.range_high else -1
            return [
                _spec(
                    sess,
                    regime,
                    "main",
                    entry_kind="close",
                    entry_ts=ts,
                    entry_price=float(px),
                    direction=d,
                    stop_price=_far_side_stop(sess, d),
                    target_price=float(px) + d * float(cfg.get("target_pts", 250)),
                    be_at_pts=float(cfg.get("be_at_pts", 50)),
                    out_ts=sess.at(str(cfg.get("out", "17:00"))),
                )
            ]
    return []


def _r2(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R2")
    brk = _first_break(sess, "10:45")
    if brk is None:
        return []
    closes = fifteen_min_closes(sess.bars)
    px1100 = closes.get(sess.at("11:00"))
    if px1100 is None or not (sess.range_low <= float(px1100) <= sess.range_high):
        return []
    d = -brk[2]  # fade the break direction
    return [
        _spec(
            sess,
            regime,
            "main",
            entry_kind="close",
            entry_ts=sess.at("11:00"),
            entry_price=float(px1100),
            direction=d,
            stop_price=float(px1100) - d * float(cfg.get("stop_pts", 50)),
            lock_at_pts=float(cfg.get("lock_at_pts", 150)),
            lock_to_pts=float(cfg.get("lock_to_pts", 50)),
            out_ts=sess.at(str(cfg.get("out", "16:00"))),
        )
    ]


def _r3(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R3")
    brk = _first_break(sess, "10:45")
    if brk is None:
        return []
    ts, _px, d = brk
    edge = sess.range_high if d > 0 else sess.range_low
    return [
        _spec(
            sess,
            regime,
            "main",
            entry_kind="limit",
            entry_from=ts,
            latest_ts=sess.at("11:00"),
            entry_price=float(edge),
            direction=d,
            stop_price=_far_side_stop(sess, d),
            target_price=float(edge) + d * float(cfg.get("target_pts", 350)),
            be_at_pts=float(cfg.get("be_at_pts", 50)),
            out_ts=sess.at(str(cfg.get("out", "17:00"))),
        )
    ]


def _r4(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R4")
    return [
        _spec(
            sess,
            regime,
            "main",
            entry_kind="oco",
            entry_from=sess.at("10:00"),
            latest_ts=sess.at("11:00"),
            buy_price=float(sess.range_high),
            sell_price=float(sess.range_low),
            stop_pts=float(cfg.get("stop_pts", 200)),
            be_at_pts=float(cfg.get("be_at_pts", 50)),
            out_ts=sess.at(str(cfg.get("out", "17:00"))),
        )
    ]


def _r5(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R5")
    brk = _first_break(sess, "10:45")
    if brk is None:
        return []
    closes = fifteen_min_closes(sess.bars)
    px1100 = closes.get(sess.at("11:00"))
    if px1100 is None:
        return []
    px1100 = float(px1100)
    d = brk[2]
    outside = px1100 > sess.range_high if d > 0 else px1100 < sess.range_low
    if not outside:
        return []
    return [
        _spec(
            sess,
            regime,
            "main",
            entry_kind="close",
            entry_ts=sess.at("11:00"),
            entry_price=px1100,
            direction=d,
            stop_price=px1100 - d * float(cfg.get("stop_pts", 250)),
            target_price=px1100 + d * float(cfg.get("target_pts", 300)),
            lock_at_pts=float(cfg.get("lock_at_pts", 150)),
            lock_to_pts=float(cfg.get("lock_to_pts", 50)),
            out_ts=sess.at(str(cfg.get("out", "16:00"))),
        )
    ]


def _r7(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R7")
    brk = _first_break(sess, "14:00")
    if brk is None:
        return []
    ts, _px, d = brk
    hours = hourly_closes(sess.bars)
    chk = _next_hour_close(hours, ts, "14:00", sess)
    if chk is None:
        return []
    cts, px = chk
    if px > sess.range_high:
        if d < 0:
            return []  # beyond the other side relative to break: no trade
        direction = 1
    elif px < sess.range_low:
        if d > 0:
            return []
        direction = -1
    else:
        direction = -d  # back inside -> fade
    bar = hourly_bar(sess.bars, cts)
    if bar.empty:
        return []
    min_stop = float(cfg.get("min_stop_pts", 10))
    if direction > 0:
        stop = min(float(bar["low"].min()), px - min_stop)
    else:
        stop = max(float(bar["high"].max()), px + min_stop)
    return [
        _spec(
            sess,
            regime,
            "main",
            entry_kind="close",
            entry_ts=cts,
            entry_price=float(px),
            direction=direction,
            stop_price=float(stop),
            target_price=float(px) + direction * float(cfg.get("target_pts", 350)),
            be_at_pts=float(cfg.get("be_at_pts", 100)),
            out_ts=sess.at(str(cfg.get("out", "16:00"))),
        )
    ]


def _r8(sess: Session, regime: str) -> list[dict]:
    cfg = _cfg("R8")
    brk = _first_break(sess, "13:00")
    hours = hourly_closes(sess.bars)
    if brk is not None:
        ts, px, d = brk
        fade_dir = -d
        chk = _next_hour_close(hours, ts, "16:00", sess)
        spec = _spec(
            sess,
            regime,
            "fade",
            entry_kind="close",
            entry_ts=ts,
            entry_price=float(px),
            direction=fade_dir,
            stop_price=float(px) - fade_dir * float(cfg.get("fade_stop_pts", 350)),
            target_price=float(px) + fade_dir * float(cfg.get("target_pts", 450)),
            be_at_pts=float(cfg.get("be_at_pts", 200)),
            out_ts=sess.at(str(cfg.get("out_fade", "16:00"))),
            flip=(chk is not None),
            flip_check_ts=(chk[0] if chk else None),
            follow_stop_pts=float(cfg.get("follow_stop_pts", 150)),
            follow_target_pts=float(cfg.get("target_pts", 450)),
            flip_lock_at_pts=float(cfg.get("flip_lock_at_pts", 200)),
            flip_lock_to_pts=float(cfg.get("flip_lock_to_pts", 100)),
            flip_out_ts=sess.at(str(cfg.get("out_follow", "17:00"))),
            break_direction=d,
        )
        return [spec]
    # no 15-min break by 13:00: follow first hourly close outside (by 15:00)
    for ts, px in hours.items():
        if ts <= sess.at("13:00") or ts > sess.at("15:00"):
            continue
        if px > sess.range_high or px < sess.range_low:
            d = 1 if px > sess.range_high else -1
            return [
                _spec(
                    sess,
                    regime,
                    "follow",
                    entry_kind="close",
                    entry_ts=ts,
                    entry_price=float(px),
                    direction=d,
                    stop_price=float(px) - d * float(cfg.get("follow_stop_pts", 150)),
                    target_price=float(px) + d * float(cfg.get("target_pts", 450)),
                    lock_at_pts=float(cfg.get("flip_lock_at_pts", 200)),
                    lock_to_pts=float(cfg.get("flip_lock_to_pts", 100)),
                    out_ts=sess.at(str(cfg.get("out_follow", "17:00"))),
                )
            ]
    return []


def plain_breakout_spec(sess: Session) -> list[dict]:
    """Control rival (paper Appendix B): OCO stops at both edges until 11:30,
    stop at opposite edge, flat 15:55."""
    return [
        _spec(
            sess,
            "PLAIN",
            "main",
            entry_kind="oco",
            entry_from=sess.at("10:00"),
            latest_ts=sess.at("11:30"),
            buy_price=float(sess.range_high),
            sell_price=float(sess.range_low),
            stop_mode="opposite_edge",
            out_ts=sess.at("15:55"),
        )
    ]


_RULES = {"R1": _r1, "R2": _r2, "R3": _r3, "R4": _r4, "R5": _r5, "R7": _r7, "R8": _r8}


def trade_specs(sess: Session, regime: str) -> list[dict]:
    """Order specs for a session already assigned ``regime`` (effective rule regime)."""
    fn = _RULES.get(regime)
    if fn is None:
        return []
    specs = fn(sess, regime)
    for s in specs:
        s["assigned_regime"] = regime
    return specs


def session_specs(sess: Session, assigned: str, effective: str | None = None) -> list[dict]:
    specs = trade_specs(sess, effective or assigned)
    for s in specs:
        s["assigned_regime"] = assigned
    return specs
