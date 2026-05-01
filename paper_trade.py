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
from delta_rest_client import DeltaRestClient

DEFAULT_TESTNET_GLOBAL_URL = "https://testnet-api.delta.exchange"
DEFAULT_TESTNET_INDIA_URL = "https://cdn-ind.testnet.deltaex.org"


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

    parser = argparse.ArgumentParser(description="Paper trade on Delta Testnet (market order).")
    parser.add_argument(
        "asset",
        nargs="?",
        choices=("btc", "eth"),
        default="btc",
        help="Underlying perpetual to trade (default: btc)",
    )
    parser.add_argument(
        "--side",
        choices=("buy", "sell"),
        default="buy",
        help="Order side (default: buy)",
    )
    parser.add_argument(
        "--size",
        type=int,
        default=1,
        help="Order size in contracts (integer; smallest unit depends on contract_value)",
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

    base_url = os.environ.get("DELTA_BASE_URL", DEFAULT_TESTNET_GLOBAL_URL).rstrip("/")
    api_key = os.environ.get("DELTA_API_KEY", "").strip()
    api_secret = os.environ.get("DELTA_API_SECRET", "").strip()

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
        print(f"  would place MARKET {args.side} size={args.size}")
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
        result = execution.place_market_order(
            product_id,
            args.side,
            args.size,
            reduce_only=False,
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
    print(f"  response={result}")


if __name__ == "__main__":
    main()
