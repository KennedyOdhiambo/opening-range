"""One-off TradingView history pull. Standalone: NOT imported by the package.

Usage (token from the browser chart WS "Sent" frames, set_auth_token):

    .venv/bin/python scripts/pull_tv.py --symbol CME_MINI:NQ1! --out data/cache/NQ_M5.parquet \
        --token '<auth token>'

or with your logged-in cookie (DevTools -> chart WS -> Copy as cURL, or the
sessionid/sessionid_sign cookie values):

    .venv/bin/python scripts/pull_tv.py --symbol CME_MINI:NQ1! \
        --out data/cache/NQ_M5.parquet --sessionid '...' --sessionid-sign '...'

Existing bars in --out are kept and merged by timestamp.
"""

from __future__ import annotations

import argparse
import json
import random
import string
import time
from pathlib import Path

import pandas as pd
from websocket import create_connection

WS_URL = "wss://data.tradingview.com/socket.io/websocket?from=chart%2F&type=chart"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
CHUNK = 5000


def _session(prefix: str) -> str:
    return prefix + "".join(random.choice(string.ascii_lowercase) for _ in range(12))


def _frame(func: str, params: list) -> str:
    body = json.dumps({"m": func, "p": params}, separators=(",", ":"))
    return f"~m~{len(body)}~m~{body}"


def _split_frames(raw: str) -> list[dict]:
    out = []
    for part in raw.split("~m~"):
        part = part.strip()
        if not part or part[0].isdigit():
            continue
        try:
            out.append(json.loads(part))
        except json.JSONDecodeError:
            continue
    return out


def _series_bars(msg: dict) -> list[list]:
    try:
        series = msg["p"][1]
        block = series.get("s1", series.get("sds_1", {}))
        return [e["v"] for e in block["s"]]
    except (KeyError, IndexError, TypeError, AttributeError):
        return []


def pull(
    symbol: str,
    interval: str,
    token: str | None,
    sessionid: str | None,
    sessionid_sign: str | None,
    max_chunks: int,
    delay: float,
) -> pd.DataFrame:
    headers = ["Origin: https://www.tradingview.com", f"User-Agent: {UA}"]
    if sessionid:
        cookie = f"sessionid={sessionid}"
        if sessionid_sign:
            cookie += f"; sessionid_sign={sessionid_sign}"
        headers.append(f"Cookie: {cookie}")
    ws = create_connection(WS_URL, header=headers, timeout=15)
    cs = _session("cs_")
    try:
        ws.send(_frame("set_auth_token", [token or "unauthorized_user_token"]))
        ws.send(_frame("chart_create_session", [cs, ""]))
        ws.send(
            _frame(
                "resolve_symbol",
                [cs, "symbol_1", f'={{"adjustment":"splits","symbol":"{symbol}"}}'],
            )
        )
        ws.send(_frame("create_series", [cs, "s1", "s1", "symbol_1", interval, CHUNK]))
        ws.send(_frame("switch_timezone", [cs, "exchange"]))

        seen: dict[int, list] = {}
        for _ in range(max_chunks):
            bars: list[list] = []
            while True:
                raw = ws.recv()
                done = False
                for msg in _split_frames(raw):
                    if msg.get("m") == "series_error":
                        raise RuntimeError(f"TV series_error: {msg.get('p')}")
                    bars.extend(_series_bars(msg))
                    if msg.get("m") == "series_completed":
                        done = True
                if done:
                    break
            new = sum(1 for b in bars if int(b[0]) not in seen)
            for b in bars:
                seen.setdefault(int(b[0]), b)
            if new == 0:
                break
            if delay > 0:
                time.sleep(delay)
            ws.send(_frame("request_more_data", [cs, "s1", CHUNK]))
    finally:
        ws.close()

    rows = [seen[ts] for ts in sorted(seen)]
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return df.set_index("ts").sort_index()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="CME_MINI:NQ1!")
    ap.add_argument("--interval", default="5")
    ap.add_argument("--out", type=Path, default=Path("data/cache/NQ_M5.parquet"))
    ap.add_argument("--token", default=None)
    ap.add_argument("--sessionid", default=None)
    ap.add_argument("--sessionid-sign", default=None)
    ap.add_argument("--max-chunks", type=int, default=80)
    ap.add_argument("--delay", type=float, default=1.0)
    a = ap.parse_args()

    df = pull(a.symbol, a.interval, a.token, a.sessionid, a.sessionid_sign, a.max_chunks, a.delay)
    if a.out.exists():
        old = pd.read_parquet(a.out)
        df = pd.concat([old, df])
        df = df[~df.index.duplicated(keep="last")].sort_index()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(a.out)
    print(f"{a.symbol} {a.interval}m: {len(df)} bars {df.index.min()} -> {df.index.max()} -> {a.out}")


if __name__ == "__main__":
    main()
