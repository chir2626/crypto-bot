#!/usr/bin/env python3
"""
Poll Delta for candles, run the moving-average strategy, optionally place orders on testnet/live.

Set ARM_LIVE=0 to log signals only (no orders). ARM_LIVE=1 sends real API orders — use testnet first.

Requires: DELTA_BASE_URL, DELTA_API_KEY, DELTA_API_SECRET in `.env`.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time

import requests
from dotenv import load_dotenv

from brokers.delta_exchange import DeltaExecutionClient, resolve_perpetual_for_asset
from delta_rest_client import DeltaRestClient
from strategy.moving_average import MovingAverageStrategy

DEFAULT_BASE_URL = "https://testnet-api.delta.exchange"

LOG = logging.getLogger("live_runner")


def _resolution_seconds(resolution: str) -> int:
    r = resolution.strip().lower()
    if r.endswith("m"):
        return int(r[:-1]) * 60
    if r.endswith("h"):
        return int(r[:-1]) * 3600
    if r.endswith("d"):
        return int(r[:-1]) * 86400
    raise ValueError(f"Unsupported resolution {resolution!r}; use e.g. 5m, 1h")


def fetch_recent_closes(
    client: DeltaRestClient,
    symbol: str,
    resolution: str,
    lookback_bars: int,
) -> list[float]:
    """Fetch historical candles and return close prices oldest → newest."""
    end = int(time.time())
    span = lookback_bars + 5
    start = end - span * _resolution_seconds(resolution)
    raw = client.get_candles(symbol, resolution, start, end)
    if not raw:
        raise RuntimeError("No candles returned; check symbol and resolution.")
    bars = sorted(raw, key=lambda x: int(x["time"]))
    closes = [float(b["close"]) for b in bars]
    return closes[-lookback_bars:] if len(closes) >= lookback_bars else closes


def net_position_contracts(position_payload: object, product_id: int) -> int:
    """Best-effort signed contract size for product_id from /v2/positions response."""
    if position_payload is None:
        return 0
    if isinstance(position_payload, dict):
        rows: list = [position_payload]
    elif isinstance(position_payload, list):
        rows = position_payload
    else:
        return 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        if int(row.get("product_id", -1)) != product_id:
            continue
        size = row.get("size")
        if size is None:
            return 0
        return int(size)
    return 0


def run_loop(
    *,
    arm_live: bool,
    asset: str,
    poll_interval_sec: float,
    resolution: str,
    lookback_bars: int,
    short_window: int,
    long_window: int,
    order_contracts: int,
) -> None:
    base_url = os.environ.get("DELTA_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    api_key = os.environ["DELTA_API_KEY"].strip()
    api_secret = os.environ["DELTA_API_SECRET"].strip()

    public = DeltaRestClient(base_url)
    product_id, symbol = resolve_perpetual_for_asset(public, asset)

    auth = DeltaRestClient(base_url, api_key, api_secret)
    execution = DeltaExecutionClient(base_url, api_key, api_secret)

    strategy = MovingAverageStrategy(short_window=short_window, long_window=long_window)

    prev_signal: str | None = None
    LOG.info(
        "Starting loop asset=%s symbol=%s product_id=%s arm_live=%s poll=%ss res=%s",
        asset,
        symbol,
        product_id,
        arm_live,
        poll_interval_sec,
        resolution,
    )

    while True:
        try:
            closes = fetch_recent_closes(auth, symbol, resolution, lookback_bars)
            if len(closes) < long_window + 1:
                LOG.warning("Not enough bars (%s); waiting.", len(closes))
                time.sleep(poll_interval_sec)
                continue

            idx = len(closes) - 1
            signal = strategy.generate_signal(idx, closes)
            mark = closes[idx]

            LOG.info("signal=%s mark=%.4f bars=%d", signal, mark, len(closes))

            if signal != prev_signal and signal in ("BUY", "SELL") and arm_live:
                if signal == "BUY":
                    size = max(1, order_contracts)
                    out = execution.place_market_order(product_id, "buy", size, reduce_only=False)
                    LOG.info("BUY market size=%s response=%s", size, out)
                else:
                    pos = auth.get_position(product_id)
                    held = net_position_contracts(pos, product_id)
                    if held > 0:
                        sell_size = min(held, order_contracts)
                        out = execution.place_market_order(
                            product_id,
                            "sell",
                            sell_size,
                            reduce_only=True,
                        )
                        LOG.info("SELL reduce_only size=%s response=%s", sell_size, out)
                    elif held < 0:
                        LOG.info("SELL signal but net short — MVP skips (close shorts manually if needed)")
                    else:
                        LOG.info("SELL skipped — flat position")

            prev_signal = signal

        except requests.HTTPError as e:
            body = e.response.text if e.response is not None else ""
            LOG.error("HTTP error: %s %s", e, body[:500])
        except Exception:
            LOG.exception("Loop error")

        time.sleep(poll_interval_sec)


def main() -> None:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    parser = argparse.ArgumentParser(description="Delta MA strategy live loop (REST polling).")
    parser.add_argument("--asset", default=os.environ.get("ASSET", "btc"), choices=("btc", "eth"))
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=float(os.environ.get("POLL_INTERVAL_SEC", "300")),
        help="Seconds between iterations (default 300)",
    )
    parser.add_argument(
        "--resolution",
        default=os.environ.get("CANDLE_RESOLUTION", "5m"),
        help="Delta candle resolution e.g. 1m, 5m, 1h",
    )
    parser.add_argument(
        "--lookback",
        type=int,
        default=int(os.environ.get("LOOKBACK_BARS", "120")),
        help="Number of candles to fetch",
    )
    parser.add_argument("--short", type=int, default=int(os.environ.get("SHORT_MA", "5")))
    parser.add_argument("--long", type=int, default=int(os.environ.get("LONG_MA", "20")))
    parser.add_argument(
        "--order-contracts",
        type=int,
        default=int(os.environ.get("ORDER_SIZE_CONTRACTS", "1")),
        help="Contracts per BUY; SELL size is min(held, this)",
    )
    args = parser.parse_args()

    arm = os.environ.get("ARM_LIVE", "0").strip().lower() in ("1", "true", "yes")

    if not os.environ.get("DELTA_API_KEY") or not os.environ.get("DELTA_API_SECRET"):
        print("Set DELTA_API_KEY and DELTA_API_SECRET in .env", file=sys.stderr)
        sys.exit(1)

    if arm:
        LOG.warning("ARM_LIVE enabled — this process will place real orders on DELTA_BASE_URL.")
    else:
        LOG.info("ARM_LIVE off — logging signals only (no orders).")

    run_loop(
        arm_live=arm,
        asset=args.asset,
        poll_interval_sec=args.poll_interval,
        resolution=args.resolution,
        lookback_bars=args.lookback,
        short_window=args.short,
        long_window=args.long,
        order_contracts=args.order_contracts,
    )


if __name__ == "__main__":
    main()
