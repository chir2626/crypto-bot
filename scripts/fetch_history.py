#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

# Allow running as "python scripts/fetch_history.py" from repo root
# by adding project root to sys.path.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from brokers.delta_exchange import resolve_perpetual_for_asset
from delta_rest_client import DeltaRestClient


def _resolution_seconds(resolution: str) -> int:
    r = resolution.strip().lower()
    if r.endswith("m"):
        return int(r[:-1]) * 60
    if r.endswith("h"):
        return int(r[:-1]) * 3600
    if r.endswith("d"):
        return int(r[:-1]) * 86400
    raise ValueError(f"Unsupported resolution {resolution!r}")


def _parse_utc_date(s: str) -> int:
    d = dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp())


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Fetch Delta candles and save CSV for backtesting.")
    parser.add_argument("--asset", choices=("btc", "eth"), default="btc")
    parser.add_argument("--resolution", default="1h", help="e.g. 15m, 1h, 1d")
    parser.add_argument("--start", required=True, help="UTC date YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="UTC date YYYY-MM-DD (exclusive)")
    parser.add_argument("--symbol", default=None, help="Exact symbol override, e.g. BTCUSD")
    parser.add_argument(
        "--out",
        default=None,
        help="Output CSV path (default data/history/<symbol>_<resolution>_<start>_<end>.csv)",
    )
    args = parser.parse_args()

    base_url = os.environ.get("DELTA_BASE_URL", "https://testnet-api.delta.exchange").rstrip("/")
    c = DeltaRestClient(base_url)

    if args.symbol:
        symbol = args.symbol.strip().upper()
    else:
        _, symbol = resolve_perpetual_for_asset(c, args.asset)

    start_ts = _parse_utc_date(args.start)
    end_ts = _parse_utc_date(args.end)
    if end_ts <= start_ts:
        raise ValueError("--end must be after --start")

    res_sec = _resolution_seconds(args.resolution)
    max_bars_per_call = 1400
    chunk_span = max_bars_per_call * res_sec

    rows_by_ts: dict[int, dict] = {}
    cursor = start_ts
    while cursor < end_ts:
        chunk_end = min(end_ts, cursor + chunk_span)
        batch = c.get_candles(symbol, args.resolution, cursor, chunk_end)
        if isinstance(batch, list):
            for b in batch:
                try:
                    ts = int(b["time"])
                    rows_by_ts[ts] = {
                        "timestamp": ts,
                        "open": float(b["open"]),
                        "high": float(b["high"]),
                        "low": float(b["low"]),
                        "close": float(b["close"]),
                        "volume": float(b["volume"]),
                    }
                except (KeyError, ValueError, TypeError):
                    continue
        cursor = chunk_end
        time.sleep(0.05)

    rows = [rows_by_ts[k] for k in sorted(rows_by_ts.keys()) if start_ts <= k < end_ts]
    if not rows:
        raise RuntimeError(
            "No candles fetched.\n"
            f"  base_url={base_url}\n"
            f"  symbol={symbol}\n"
            f"  resolution={args.resolution}\n"
            f"  start={args.start} ({start_ts})\n"
            f"  end={args.end} ({end_ts})\n"
            "Hints:\n"
            "  - On testnet, old history may be unavailable. Try a recent range (last 7-30 days).\n"
            "  - Ensure symbol matches venue (e.g. BTCUSD on India testnet vs BTCUSDT on global testnet).\n"
            "  - Try a coarser resolution like 1h if very fine resolution returns sparse data.\n"
        )

    out = args.out
    if not out:
        out = f"data/history/{symbol}_{args.resolution}_{args.start}_{args.end}.csv"
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp", "open", "high", "low", "close", "volume"])
        w.writeheader()
        w.writerows(rows)

    print(f"Fetched {len(rows)} candles for {symbol} at {args.resolution}")
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
