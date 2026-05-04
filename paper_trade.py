#!/usr/bin/env python3
"""
Place a single paper trade on Delta Exchange Testnet (fake funds).

Create API keys on the same site you use for paper trading (Global vs India testnet differ).
Set DELTA_BASE_URL, DELTA_API_KEY, DELTA_API_SECRET in `.env` (see `.env.example`).
"""
from __future__ import annotations

import argparse
import os
import sys

import requests
from dotenv import load_dotenv

from brokers.delta_exchange import (
    DeltaExecutionClient,
    find_perpetual_product_id,
    list_perpetual_products,
    resolve_perpetual_for_asset,
)
from config.settings import apply_env_defaults, load_strategy_config
from delta_rest_client import DeltaRestClient
from risk.risk_manager import RiskManager

DEFAULT_TESTNET_GLOBAL_URL = "https://testnet-api.delta.exchange"
DEFAULT_TESTNET_INDIA_URL = "https://cdn-ind.testnet.deltaex.org"


def _net_position_contracts(position_payload: object, product_id: int) -> int:
    if position_payload is None:
        return 0
    if isinstance(position_payload, dict):
        rows = [position_payload]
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


def print_auth_failure_help(base_url: str, response_text: str | None) -> None:
    print("\nAuthentication failed (401). Common fixes:", file=sys.stderr)
    print(
        "  • DELTA_BASE_URL must match where you created the API key "
        "(Global testnet vs India testnet vs production are separate).",
        file=sys.stderr,
    )
    print(f"    Try Global testnet: {DEFAULT_TESTNET_GLOBAL_URL}", file=sys.stderr)
    print(f"    Or India testnet:   {DEFAULT_TESTNET_INDIA_URL}", file=sys.stderr)
    print(
        "  • Keys from production do not work on testnet URLs — create Testnet API keys.",
        file=sys.stderr,
    )
    print(
        "  • Strip accidental spaces/quotes in `.env`; no quotes needed around values.",
        file=sys.stderr,
    )
    print(
        "  • System clock skew can break signatures — sync time (NTP).",
        file=sys.stderr,
    )
    print(f"  • Current DELTA_BASE_URL: {base_url}", file=sys.stderr)
    if response_text:
        print(f"  • Server response: {response_text[:500]}", file=sys.stderr)


def main() -> None:
    load_dotenv()
    apply_env_defaults()

    parser = argparse.ArgumentParser(description="Paper trade on Delta Testnet (market order).")
    parser.add_argument(
        "asset",
        nargs="?",
        choices=("btc", "eth"),
        default=os.environ["PAPER_ASSET"],
        help="Underlying perpetual to trade (default: btc)",
    )
    parser.add_argument(
        "--side",
        choices=("buy", "sell"),
        default=os.environ["PAPER_SIDE"],
        help="Order side (default: buy)",
    )
    parser.add_argument(
        "--size",
        type=int,
        default=int(os.environ["PAPER_ORDER_SIZE"]),
        help="Manual size in contracts. 0 means auto risk-based sizing (default).",
    )
    parser.add_argument(
        "--risk-per-trade-pct",
        type=float,
        default=float(os.environ["RISK_PER_TRADE_PCT"]),
        help="Risk fraction of available balance per trade (used when --size=0).",
    )
    _shared = load_strategy_config(os.environ["STRATEGY_NAME"])["params"]
    parser.add_argument(
        "--stop-loss-pct",
        type=float,
        default=float(_shared.get("stop_loss_pct", 0.02)),
        help="Attached stop-loss percentage (e.g. 0.02 = 2%%)",
    )
    parser.add_argument(
        "--take-profit-pct",
        type=float,
        default=float(_shared.get("take_profit_pct", 0.03)),
        help="Attached target percentage (e.g. 0.03 = 3%%)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve symbol and print params only; no order",
    )
    parser.add_argument(
        "--check-auth",
        action="store_true",
        help="Call an authenticated endpoint only (balances); no order",
    )
    parser.add_argument(
        "--list-products",
        action="store_true",
        help="Print perpetual futures on this DELTA_BASE_URL and exit",
    )
    parser.add_argument(
        "--symbol",
        metavar="SYM",
        default=None,
        help="Exact Delta symbol (e.g. BTCUSD). Overrides asset-based resolution.",
    )
    args = parser.parse_args()

    base_url = os.environ["DELTA_BASE_URL"].rstrip("/")
    api_key = os.environ["DELTA_API_KEY"].strip()
    api_secret = os.environ["DELTA_API_SECRET"].strip()

    public = DeltaRestClient(base_url)

    if args.list_products:
        rows = list_perpetual_products(public)
        print(f"Perpetual futures at {base_url}:")
        for pid, sym, und in rows:
            print(f"  id={pid}\tsymbol={sym}\tunderlying={und}")
        return

    if args.symbol:
        product_id = find_perpetual_product_id(public, args.symbol.strip())
        symbol = args.symbol.strip().upper()
    else:
        product_id, symbol = resolve_perpetual_for_asset(public, args.asset)

    if args.dry_run:
        print("Dry run — no order sent.")
        print(f"  base_url={base_url}")
        print(f"  symbol={symbol} product_id={product_id}")
        size_msg = str(args.size) if args.size > 0 else f"auto(risk={args.risk_per_trade_pct:.2%})"
        print(
            f"  would place MARKET {args.side} size={size_msg} "
            f"with attached stop {args.stop_loss_pct:.2%} and target {args.take_profit_pct:.2%}"
        )
        return

    if not api_key or not api_secret:
        print(
            "Missing DELTA_API_KEY or DELTA_API_SECRET. Copy `.env.example` to `.env` "
            "and add Testnet credentials.",
            file=sys.stderr,
        )
        sys.exit(1)

    if "testnet" not in base_url.lower() and not base_url.endswith("deltaex.org"):
        print(
            "Warning: DELTA_BASE_URL may not be Testnet. Paper trading often uses "
            f"{DEFAULT_TESTNET_GLOBAL_URL} or {DEFAULT_TESTNET_INDIA_URL}.",
            file=sys.stderr,
        )

    auth_client = DeltaRestClient(base_url, api_key, api_secret)

    if args.check_auth:
        try:
            balances = auth_client.get_all_wallet_balances()
        except requests.HTTPError as e:
            body = e.response.text if e.response is not None else None
            print_auth_failure_help(base_url, body)
            sys.exit(1)
        print("Auth OK — wallet balances retrieved.")
        print(f"  markets returned: {len(balances) if isinstance(balances, list) else balances}")
        return

    execution = DeltaExecutionClient(base_url, api_key, api_secret)
    try:
        if args.stop_loss_pct <= 0:
            print("--stop-loss-pct must be > 0.", file=sys.stderr)
            sys.exit(1)
        if args.take_profit_pct <= 0:
            print("--take-profit-pct must be > 0.", file=sys.stderr)
            sys.exit(1)
        pos = auth_client.get_position(product_id)
        held = _net_position_contracts(pos, product_id)
        ticker = public.get_ticker(symbol)
        mark = float(ticker.get("mark_price") or ticker.get("close") or ticker.get("spot_price"))
        stop_price = mark * (1.0 - args.stop_loss_pct) if args.side == "buy" else mark * (1.0 + args.stop_loss_pct)
        take_profit_price = mark * (1.0 + args.take_profit_pct) if args.side == "buy" else mark * (1.0 - args.take_profit_pct)
        product = public.get_product(product_id)
        contract_value = float(product.get("contract_value") or 1.0)

        if args.size > 0:
            entry_size = int(args.size)
        else:
            wallets = auth_client.get_all_wallet_balances()
            balance = _find_balance(wallets, ("USDT", "USD", "INR"))
            risk = RiskManager(max_position_size=max(0.0, args.risk_per_trade_pct))
            adaptive = risk.get_contract_size_by_risk(
                balance=balance,
                entry_price=mark,
                stop_price=stop_price,
                contract_value=contract_value,
            )
            entry_size = max(1, int(adaptive))

        if args.side == "buy" and held > 0:
            br = execution.upsert_position_stop_loss(
                product_id, stop_loss_price=stop_price, take_profit_price=take_profit_price
            )
            print(
                f"Already long (held={held}). Updated bracket SL={stop_price} TP={take_profit_price} response={br}"
            )
            return
        if args.side == "sell" and held < 0:
            br = execution.upsert_position_stop_loss(
                product_id, stop_loss_price=stop_price, take_profit_price=take_profit_price
            )
            print(
                f"Already short (held={held}). Updated bracket SL={stop_price} TP={take_profit_price} response={br}"
            )
            return

        if args.side == "buy" and held < 0:
            close_size = abs(held)
            close_resp = execution.place_market_order(
                product_id, "buy", close_size, reduce_only=True
            )
            print(f"Closed short before new buy entry: size={close_size} response={close_resp}")
        elif args.side == "sell" and held > 0:
            close_size = held
            close_resp = execution.place_market_order(
                product_id, "sell", close_size, reduce_only=True
            )
            print(f"Closed long before new sell entry: size={close_size} response={close_resp}")

        result = execution.place_market_order(
            product_id,
            args.side,
            entry_size,
            reduce_only=False,
            bracket_stop_loss_price=stop_price,
            bracket_take_profit_price=take_profit_price,
        )
    except requests.HTTPError as e:
        body = e.response.text if e.response is not None else None
        if e.response is not None and e.response.status_code == 401:
            print_auth_failure_help(base_url, body)
        else:
            print(f"Order failed: {e}", file=sys.stderr)
            if body:
                print(body, file=sys.stderr)
        sys.exit(1)

    print("Order submitted.")
    print(f"  symbol={symbol} product_id={product_id}")
    print(f"  size={entry_size} contracts")
    if stop_price is not None:
        print(f"  attached_stop_loss_price={stop_price}")
        print(f"  attached_take_profit_price={take_profit_price}")
    print(f"  response={result}")


if __name__ == "__main__":
    main()
