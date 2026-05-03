from __future__ import annotations

from typing import Any, Mapping

import requests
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
        bracket_stop_loss_price: float | None = None,
        bracket_take_profit_price: float | None = None,
        bracket_stop_trigger_method: str = "last_traded_price",
    ) -> Mapping[str, Any]:
        order: dict[str, Any] = {
            "product_id": int(product_id),
            "size": int(size),
            "side": side,
            "order_type": OrderType.MARKET.value,
            "reduce_only": "true" if reduce_only else "false",
            "post_only": "false",
        }
        if bracket_stop_loss_price is not None:
            order["bracket_stop_loss_price"] = str(bracket_stop_loss_price)
            order["bracket_stop_trigger_method"] = bracket_stop_trigger_method
        if bracket_take_profit_price is not None:
            order["bracket_take_profit_price"] = str(bracket_take_profit_price)
            order["bracket_stop_trigger_method"] = bracket_stop_trigger_method
        try:
            return self._client.create_order(order)
        except requests.HTTPError as e:
            if (
                (bracket_stop_loss_price is None and bracket_take_profit_price is None)
                or not _is_error_code(e, "bracket_order_position_exists")
            ):
                raise

            # Existing position already has bracket context. Place entry without bracket
            # and keep/update position-level stop in a best-effort way.
            order.pop("bracket_stop_loss_price", None)
            order.pop("bracket_stop_trigger_method", None)
            result = self._client.create_order(order)

            bracket_status = "kept_existing"
            try:
                self.upsert_position_stop_loss(
                    int(product_id),
                    stop_loss_price=bracket_stop_loss_price,
                    take_profit_price=bracket_take_profit_price,
                    bracket_stop_trigger_method=bracket_stop_trigger_method,
                )
                bracket_status = "created_or_updated"
            except requests.HTTPError as be:
                if not _is_error_code(be, "bracket_order_position_exists"):
                    raise

            if isinstance(result, dict):
                result["_bracket_status"] = bracket_status
            return result

    def cancel_order(self, product_id: int, order_id: str) -> Mapping[str, Any]:
        return self._client.cancel_order(product_id, order_id)

    def upsert_position_stop_loss(
        self,
        product_id: int,
        stop_loss_price: float | None = None,
        take_profit_price: float | None = None,
        *,
        bracket_stop_trigger_method: str = "last_traded_price",
    ) -> Mapping[str, Any]:
        """
        Ensure position-level bracket stop-loss/take-profit exists/updated.
        """
        payload: dict[str, Any] = {
            "product_id": int(product_id),
            "bracket_stop_trigger_method": bracket_stop_trigger_method,
        }
        if stop_loss_price is not None:
            payload["stop_loss_order"] = {
                "order_type": OrderType.MARKET.value,
                "stop_price": str(stop_loss_price),
            }
        if take_profit_price is not None:
            payload["take_profit_order"] = {
                "order_type": OrderType.MARKET.value,
                "stop_price": str(take_profit_price),
            }
        if "stop_loss_order" not in payload and "take_profit_order" not in payload:
            raise ValueError("At least one of stop_loss_price or take_profit_price must be set")
        return self._client.place_bracket_order(payload)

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


def _is_error_code(error: requests.HTTPError, code: str) -> bool:
    if error.response is None:
        return False
    text = error.response.text or ""
    return code in text
