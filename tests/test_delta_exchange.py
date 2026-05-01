from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from brokers.delta_exchange import (
    DeltaExecutionClient,
    find_perpetual_product_id,
    list_perpetual_products,
    resolve_perpetual_for_asset,
)
from delta_rest_client import OrderType


def _underlying(sym: str) -> dict:
    return {"symbol": sym}


def test_find_perpetual_product_id_exact_match() -> None:
    client = MagicMock()
    client.get_products.return_value = [
        {
            "id": 84,
            "symbol": "BTCUSDT",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("BTC"),
        },
        {
            "id": 99,
            "symbol": "OTHER",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("XRP"),
        },
    ]
    assert find_perpetual_product_id(client, "btcusdt") == 84


def test_find_perpetual_product_id_missing_raises() -> None:
    client = MagicMock()
    client.get_products.return_value = []
    with pytest.raises(ValueError, match="BTCUSDT"):
        find_perpetual_product_id(client, "BTCUSDT")


def test_resolve_perpetual_global_usdt() -> None:
    client = MagicMock()
    client.get_products.return_value = [
        {
            "id": 84,
            "symbol": "BTCUSDT",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("BTC"),
        },
    ]
    pid, sym = resolve_perpetual_for_asset(client, "btc")
    assert pid == 84
    assert sym == "BTCUSDT"


def test_resolve_perpetual_india_usd() -> None:
    client = MagicMock()
    client.get_products.return_value = [
        {
            "id": 84,
            "symbol": "BTCUSD",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("BTC"),
        },
    ]
    pid, sym = resolve_perpetual_for_asset(client, "btc")
    assert pid == 84
    assert sym == "BTCUSD"


def test_resolve_prefers_usdt_when_both_listed() -> None:
    client = MagicMock()
    client.get_products.return_value = [
        {
            "id": 1,
            "symbol": "BTCUSD",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("BTC"),
        },
        {
            "id": 2,
            "symbol": "BTCUSDT",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("BTC"),
        },
    ]
    pid, sym = resolve_perpetual_for_asset(client, "btc")
    assert pid == 2
    assert sym == "BTCUSDT"


def test_resolve_perpetual_invalid_asset_raises() -> None:
    client = MagicMock()
    with pytest.raises(ValueError, match="Unsupported"):
        resolve_perpetual_for_asset(client, "sol")


def test_resolve_perpetual_no_matches_raises() -> None:
    client = MagicMock()
    client.get_products.return_value = []
    with pytest.raises(ValueError, match="No perpetual"):
        resolve_perpetual_for_asset(client, "btc")


def test_list_perpetual_products_sorted() -> None:
    client = MagicMock()
    client.get_products.return_value = [
        {
            "id": 1699,
            "symbol": "ETHUSDT",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("ETH"),
        },
        {
            "id": 84,
            "symbol": "BTCUSDT",
            "contract_type": "perpetual_futures",
            "underlying_asset": _underlying("BTC"),
        },
        {
            "id": 1,
            "symbol": "IGNORE",
            "contract_type": "spot",
            "underlying_asset": _underlying("BTC"),
        },
    ]
    rows = list_perpetual_products(client)
    assert rows == [
        (84, "BTCUSDT", "BTC"),
        (1699, "ETHUSDT", "ETH"),
    ]


@patch("brokers.delta_exchange.DeltaRestClient")
def test_delta_execution_client_place_market_order_delegates(mock_rest_cls: MagicMock) -> None:
    mock_rest = MagicMock()
    mock_rest.place_order.return_value = {"id": "order-1", "state": "pending"}
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.place_market_order(84, "buy", 2, reduce_only=False)

    mock_rest_cls.assert_called_once_with("https://test.example", "key", "secret")
    mock_rest.place_order.assert_called_once_with(
        84,
        2,
        "buy",
        order_type=OrderType.MARKET,
        reduce_only="false",
    )
    assert out == {"id": "order-1", "state": "pending"}
