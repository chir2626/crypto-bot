#!/usr/bin/env python3
"""
Poll Delta for candles, run the configured strategy, optionally place orders on testnet/live.

Set ARM_LIVE=0 to log signals only (no orders). ARM_LIVE=1 sends real API orders — use testnet first.

Requires: DELTA_BASE_URL, DELTA_API_KEY, DELTA_API_SECRET in `.env`.
"""
from __future__ import annotations

import argparse
import logging
import os
from pprint import pformat
import sys
import time

import requests
from dotenv import load_dotenv

from brokers.delta_exchange import DeltaExecutionClient, resolve_perpetual_for_asset
from config.settings import apply_env_defaults, load_strategy_config
from data.models import Candle
from delta_rest_client import DeltaRestClient
from risk.risk_manager import RiskManager
from strategy.factory import build_strategy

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


def fetch_recent_candles(
    client: DeltaRestClient,
    symbol: str,
    resolution: str,
    lookback_bars: int,
) -> list[Candle]:
    """Fetch historical candles and return candles oldest -> newest."""
    end = int(time.time())
    span = lookback_bars + 5
    start = end - span * _resolution_seconds(resolution)
    raw = client.get_candles(symbol, resolution, start, end)
    if not raw:
        raise RuntimeError("No candles returned; check symbol and resolution.")
    bars = sorted(raw, key=lambda x: int(x["time"]))
    candles = [
        Candle(
            timestamp=int(b["time"]),
            open=float(b["open"]),
            high=float(b["high"]),
            low=float(b["low"]),
            close=float(b["close"]),
            volume=float(b["volume"]),
        )
        for b in bars
    ]
    return candles[-lookback_bars:] if len(candles) >= lookback_bars else candles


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


def _find_balance(wallets_payload: object, symbols: tuple[str, ...]) -> float:
    if not isinstance(wallets_payload, list):
        return 0.0
    want = set(symbols)
    for row in wallets_payload:
        if not isinstance(row, dict):
            continue
        asset = row.get("asset")
        sym = asset.get("symbol") if isinstance(asset, dict) else None
        if sym in want:
            raw = row.get("available_balance")
            if raw is None:
                raw = row.get("balance")
            try:
                return float(raw)
            except (TypeError, ValueError):
                return 0.0
    return 0.0


def run_loop(
    *,
    arm_live: bool,
    asset: str,
    poll_interval_sec: float,
    resolution: str,
    lookback_bars: int,
    strategy_name: str,
    strategy_params: dict,
    order_contracts: int,
    stop_loss_pct: float,
    take_profit_pct: float,
    risk_per_trade_pct: float,
) -> None:
    base_url = os.environ["DELTA_BASE_URL"].rstrip("/")
    api_key = os.environ["DELTA_API_KEY"].strip()
    api_secret = os.environ["DELTA_API_SECRET"].strip()

    public = DeltaRestClient(base_url)
    product_id, symbol = resolve_perpetual_for_asset(public, asset)

    auth = DeltaRestClient(base_url, api_key, api_secret)
    execution = DeltaExecutionClient(base_url, api_key, api_secret)
    product = public.get_product(product_id)
    contract_value = float(product.get("contract_value") or 1.0)

    strategy = build_strategy(strategy_name, strategy_params)
    risk = RiskManager(max_position_size=max(0.0, risk_per_trade_pct))

    prev_signal: str | None = None
    LOG.info(
        "Starting loop asset=%s symbol=%s product_id=%s arm_live=%s poll=%ss res=%s strategy=%s",
        asset,
        symbol,
        product_id,
        arm_live,
        poll_interval_sec,
        resolution,
        strategy_name,
    )

    while True:
        try:
            candles = fetch_recent_candles(auth, symbol, resolution, lookback_bars)
            if len(candles) < 5:
                LOG.warning("Not enough bars (%s); waiting.", len(candles))
                time.sleep(poll_interval_sec)
                continue

            idx = len(candles) - 1
            signal = strategy.generate_signal(idx, candles)
            mark = candles[idx].close

            LOG.info("signal=%s mark=%.4f bars=%d", signal, mark, len(candles))

            if signal != prev_signal and signal in ("BUY", "SELL") and arm_live:
                if stop_loss_pct <= 0:
                    LOG.error("STOP_LOSS_PCT must be > 0 for live entry orders; skipping signal trade")
                    prev_signal = signal
                    time.sleep(poll_interval_sec)
                    continue
                if take_profit_pct <= 0:
                    LOG.error("TAKE_PROFIT_PCT must be > 0 for live entry orders; skipping signal trade")
                    prev_signal = signal
                    time.sleep(poll_interval_sec)
                    continue

                pos = auth.get_position(product_id)
                held = net_position_contracts(pos, product_id)

                if signal == "BUY":
                    if held < 0:
                        close_size = abs(held)
                        out = execution.place_market_order(
                            product_id,
                            "buy",
                            close_size,
                            reduce_only=True,
                        )
                        LOG.info("BUY signal: closed short size=%s response=%s", close_size, out)
                    elif held > 0:
                        stop_price = mark * (1.0 - stop_loss_pct)
                        tp_price = mark * (1.0 + take_profit_pct)
                        br = execution.upsert_position_stop_loss(
                            product_id, stop_loss_price=stop_price, take_profit_price=tp_price
                        )
                        LOG.info(
                            "BUY signal: already long (held=%s), updated bracket SL=%.4f TP=%.4f response=%s",
                            held,
                            stop_price,
                            tp_price,
                            br,
                        )
                        prev_signal = signal
                        time.sleep(poll_interval_sec)
                        continue

                    stop_price = mark * (1.0 - stop_loss_pct)
                    tp_price = mark * (1.0 + take_profit_pct)
                    wallets = auth.get_all_wallet_balances()
                    balance = _find_balance(wallets, ("USDT", "USD", "INR"))
                    adaptive = risk.get_contract_size_by_risk(
                        balance=balance,
                        entry_price=mark,
                        stop_price=stop_price,
                        contract_value=contract_value,
                    )
                    size = max(1, min(order_contracts, int(adaptive)))
                    out = execution.place_market_order(
                        product_id,
                        "buy",
                        size,
                        reduce_only=False,
                        bracket_stop_loss_price=stop_price,
                        bracket_take_profit_price=tp_price,
                    )
                    LOG.info(
                        "BUY entry size=%s response=%s (attached SL=%.4f TP=%.4f)",
                        size,
                        out,
                        stop_price,
                        tp_price,
                    )
                else:  # SELL
                    if held > 0:
                        close_size = held
                        out = execution.place_market_order(
                            product_id,
                            "sell",
                            close_size,
                            reduce_only=True,
                        )
                        LOG.info("SELL signal: closed long size=%s response=%s", close_size, out)
                    elif held < 0:
                        stop_price = mark * (1.0 + stop_loss_pct)
                        tp_price = mark * (1.0 - take_profit_pct)
                        br = execution.upsert_position_stop_loss(
                            product_id, stop_loss_price=stop_price, take_profit_price=tp_price
                        )
                        LOG.info(
                            "SELL signal: already short (held=%s), updated bracket SL=%.4f TP=%.4f response=%s",
                            held,
                            stop_price,
                            tp_price,
                            br,
                        )
                        prev_signal = signal
                        time.sleep(poll_interval_sec)
                        continue

                    stop_price = mark * (1.0 + stop_loss_pct)
                    tp_price = mark * (1.0 - take_profit_pct)
                    wallets = auth.get_all_wallet_balances()
                    balance = _find_balance(wallets, ("USDT", "USD", "INR"))
                    adaptive = risk.get_contract_size_by_risk(
                        balance=balance,
                        entry_price=mark,
                        stop_price=stop_price,
                        contract_value=contract_value,
                    )
                    size = max(1, min(order_contracts, int(adaptive)))
                    out = execution.place_market_order(
                        product_id,
                        "sell",
                        size,
                        reduce_only=False,
                        bracket_stop_loss_price=stop_price,
                        bracket_take_profit_price=tp_price,
                    )
                    LOG.info(
                        "SELL entry size=%s response=%s (attached SL=%.4f TP=%.4f)",
                        size,
                        out,
                        stop_price,
                        tp_price,
                    )

            prev_signal = signal

        except requests.HTTPError as e:
            body = e.response.text if e.response is not None else ""
            LOG.error("HTTP error: %s %s", e, body[:500])
        except Exception:
            LOG.exception("Loop error")

        time.sleep(poll_interval_sec)


def main() -> None:
    load_dotenv()
    apply_env_defaults()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    parser = argparse.ArgumentParser(description="Delta strategy live loop (REST polling).")
    parser.add_argument("--strategy", default=os.environ["STRATEGY_NAME"], help="ma or rsi")
    parser.add_argument("--asset", default=os.environ["ASSET"], choices=("btc", "eth"))
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=float(os.environ["POLL_INTERVAL_SEC"]),
    )
    parser.add_argument("--resolution", default=os.environ["CANDLE_RESOLUTION"])
    parser.add_argument("--lookback", type=int, default=int(os.environ["LOOKBACK_BARS"]))
    parser.add_argument("--risk-per-trade-pct", type=float, default=float(os.environ["RISK_PER_TRADE_PCT"]))
    parser.add_argument("--show-config", action="store_true")
    args = parser.parse_args()

    arm = os.environ["ARM_LIVE"].strip().lower() in ("1", "true", "yes")
    strat_cfg = load_strategy_config(args.strategy)
    strat_params = strat_cfg["params"]

    order_contracts = int(strat_params.get("order_size_contracts", 1))
    stop_loss_pct = float(strat_params.get("stop_loss_pct", 0.02))
    take_profit_pct = float(strat_params.get("take_profit_pct", 0.03))

    effective_config = {
        "strategy_name": args.strategy,
        "strategy_params": strat_params,
        "asset": args.asset,
        "poll_interval_sec": args.poll_interval,
        "resolution": args.resolution,
        "lookback_bars": args.lookback,
        "order_contracts": order_contracts,
        "risk_per_trade_pct": args.risk_per_trade_pct,
        "stop_loss_pct": stop_loss_pct,
        "take_profit_pct": take_profit_pct,
        "arm_live": arm,
        "delta_base_url": os.environ["DELTA_BASE_URL"],
    }
    if args.show_config:
        print("Effective Config (live_runner.py)")
        print(pformat(effective_config, sort_dicts=True))

    if not os.environ.get("DELTA_API_KEY") or not os.environ.get("DELTA_API_SECRET"):
        print("Set DELTA_API_KEY and DELTA_API_SECRET in .env", file=sys.stderr)
        sys.exit(1)

    if arm and (stop_loss_pct <= 0 or take_profit_pct <= 0):
        print(
            "When ARM_LIVE=1, both --stop-loss-pct and --take-profit-pct must be > 0.",
            file=sys.stderr,
        )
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
        strategy_name=args.strategy,
        strategy_params=strat_params,
        order_contracts=order_contracts,
        stop_loss_pct=max(0.0, stop_loss_pct),
        take_profit_pct=max(0.0, take_profit_pct),
        risk_per_trade_pct=max(0.0, args.risk_per_trade_pct),
    )


if __name__ == "__main__":
    main()
