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
import sys
import time

import requests
from dotenv import load_dotenv

from brokers.delta_exchange import DeltaExecutionClient, resolve_perpetual_for_asset
from data.models import Candle
from delta_rest_client import DeltaRestClient
from risk.risk_manager import RiskManager
from strategy.factory import build_strategy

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
    short_window: int,
    long_window: int,
    strategy_name: str,
    rsi_period: int,
    rsi_oversold: float,
    rsi_overbought: float,
    order_contracts: int,
    stop_loss_pct: float,
    take_profit_pct: float,
    risk_per_trade_pct: float,
) -> None:
    base_url = os.environ.get("DELTA_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    api_key = os.environ["DELTA_API_KEY"].strip()
    api_secret = os.environ["DELTA_API_SECRET"].strip()

    public = DeltaRestClient(base_url)
    product_id, symbol = resolve_perpetual_for_asset(public, asset)

    auth = DeltaRestClient(base_url, api_key, api_secret)
    execution = DeltaExecutionClient(base_url, api_key, api_secret)
    product = public.get_product(product_id)
    contract_value = float(product.get("contract_value") or 1.0)

    strategy = build_strategy(
        strategy_name,
        ma_short=short_window,
        ma_long=long_window,
        rsi_period=rsi_period,
        rsi_oversold=rsi_oversold,
        rsi_overbought=rsi_overbought,
    )
    risk = RiskManager(max_position_size=max(0.0, risk_per_trade_pct))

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
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    parser = argparse.ArgumentParser(description="Delta strategy live loop (REST polling).")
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
    parser.add_argument("--strategy", default=os.environ.get("STRATEGY_NAME", "ma"), help="ma or rsi")
    parser.add_argument("--rsi-period", type=int, default=int(os.environ.get("RSI_PERIOD", "14")))
    parser.add_argument(
        "--rsi-oversold",
        type=float,
        default=float(os.environ.get("RSI_OVERSOLD", "30")),
    )
    parser.add_argument(
        "--rsi-overbought",
        type=float,
        default=float(os.environ.get("RSI_OVERBOUGHT", "70")),
    )
    parser.add_argument(
        "--order-contracts",
        type=int,
        default=int(os.environ.get("ORDER_SIZE_CONTRACTS", "1")),
        help="Max contracts cap per entry; actual size is risk-based",
    )
    parser.add_argument(
        "--risk-per-trade-pct",
        type=float,
        default=float(os.environ.get("RISK_PER_TRADE_PCT", "0.01")),
        help="Risk fraction of available balance per trade (e.g. 0.01 = 1%%)",
    )
    parser.add_argument(
        "--stop-loss-pct",
        type=float,
        default=float(os.environ.get("STOP_LOSS_PCT", "0.02")),
        help="Fractional stop loss from entry (e.g. 0.02 = 2%%); set 0 to disable",
    )
    parser.add_argument(
        "--take-profit-pct",
        type=float,
        default=float(os.environ.get("TAKE_PROFIT_PCT", "0.03")),
        help="Fractional take profit from entry (e.g. 0.03 = 3%%); set 0 to disable",
    )
    args = parser.parse_args()

    arm = os.environ.get("ARM_LIVE", "0").strip().lower() in ("1", "true", "yes")

    if not os.environ.get("DELTA_API_KEY") or not os.environ.get("DELTA_API_SECRET"):
        print("Set DELTA_API_KEY and DELTA_API_SECRET in .env", file=sys.stderr)
        sys.exit(1)

    if arm and (args.stop_loss_pct <= 0 or args.take_profit_pct <= 0):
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
        short_window=args.short,
        long_window=args.long,
        strategy_name=args.strategy,
        rsi_period=args.rsi_period,
        rsi_oversold=args.rsi_oversold,
        rsi_overbought=args.rsi_overbought,
        order_contracts=args.order_contracts,
        stop_loss_pct=max(0.0, args.stop_loss_pct),
        take_profit_pct=max(0.0, args.take_profit_pct),
        risk_per_trade_pct=max(0.0, args.risk_per_trade_pct),
    )


if __name__ == "__main__":
    main()
