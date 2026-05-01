from __future__ import annotations

from typing import Any, Mapping

from delta_rest_client import DeltaRestClient, OrderType


class DeltaExecutionClient:
    """Delta Exchange REST execution (global or India URLs — configure via base_url)."""

    def __init__(self, base_url: str, api_key: str, api_secret: str):
        self._client = DeltaRestClient(base_url, api_key, api_secret)

    def place_market_order(
        self,
        product_id: int,
        side: str,
        size: int,
        *,
        reduce_only: bool = False,
    ) -> Mapping[str, Any]:
        return self._client.place_order(
            product_id,
            size,
            side,
            order_type=OrderType.MARKET,
            reduce_only="true" if reduce_only else "false",
        )

    def cancel_order(self, product_id: int, order_id: str) -> Mapping[str, Any]:
        return self._client.cancel_order(product_id, order_id)

    def raw(self) -> DeltaRestClient:
        return self._client


def find_perpetual_product_id(
    client: DeltaRestClient,
    symbol: str,
) -> int:
    """Resolve exact `symbol` (e.g. BTCUSDT, BTCUSD) to product id."""
    symbol = symbol.upper().strip()
    products = client.get_products()
    for p in products:
        if p.get("symbol") != symbol:
            continue
        if p.get("contract_type") != "perpetual_futures":
            continue
        return int(p["id"])
    raise ValueError(f"No perpetual futures product matching symbol {symbol!r}")


def resolve_perpetual_for_asset(
    client: DeltaRestClient,
    asset: str,
) -> tuple[int, str]:
    """
    Resolve btc/eth to the venue's perpetual (Global often uses *USDT, India often *USD).

    Returns (product_id, symbol) from the API for the active DELTA_BASE_URL.
    """
    key = asset.strip().lower()
    if key not in ("btc", "eth"):
        raise ValueError(f"Unsupported asset {asset!r}; use btc or eth")

    want = "BTC" if key == "btc" else "ETH"
    products = client.get_products()
    matches: list[dict[str, Any]] = []
    for p in products:
        if p.get("contract_type") != "perpetual_futures":
            continue
        ua = p.get("underlying_asset")
        if not isinstance(ua, dict) or ua.get("symbol") != want:
            continue
        matches.append(p)

    if not matches:
        raise ValueError(
            f"No perpetual futures found for underlying {want}. "
            "Check DELTA_BASE_URL or run paper_trade.py --list-products."
        )

    def quote_rank(sym: str) -> int:
        if sym.endswith("USDT"):
            return 0
        if sym.endswith("USD"):
            return 1
        return 2

    matches.sort(key=lambda p: quote_rank((p.get("symbol") or "").upper()))
    chosen = matches[0]
    return int(chosen["id"]), str(chosen["symbol"])


def list_perpetual_products(client: DeltaRestClient) -> list[tuple[int, str, str]]:
    """Return (product_id, symbol, underlying_symbol) for each perpetual futures product."""
    rows: list[tuple[int, str, str]] = []
    for p in client.get_products():
        if p.get("contract_type") != "perpetual_futures":
            continue
        ua = p.get("underlying_asset")
        und = ua.get("symbol", "") if isinstance(ua, dict) else ""
        rows.append((int(p["id"]), str(p.get("symbol", "")), und))
    rows.sort(key=lambda r: (r[2], r[1]))
    return rows
