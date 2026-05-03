from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from brokers.delta_exchange import (
    DeltaExecutionClient,
    find_perpetual_product_id,
    list_perpetual_products,
    resolve_perpetual_for_asset,
)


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
    mock_rest.create_order.return_value = {"id": "order-1", "state": "pending"}
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.place_market_order(84, "buy", 2, reduce_only=False)

    mock_rest_cls.assert_called_once_with("https://test.example", "key", "secret")
    mock_rest.create_order.assert_called_once_with(
        {
            "product_id": 84,
            "size": 2,
            "side": "buy",
            "order_type": "market_order",
            "reduce_only": "false",
            "post_only": "false",
        }
    )
    assert out == {"id": "order-1", "state": "pending"}


@patch("brokers.delta_exchange.DeltaRestClient")
def test_delta_execution_client_attaches_bracket_stop_loss(mock_rest_cls: MagicMock) -> None:
    mock_rest = MagicMock()
    mock_rest.create_order.return_value = {"id": "order-2", "state": "pending"}
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.place_market_order(
        84,
        "buy",
        1,
        reduce_only=False,
        bracket_stop_loss_price=96000.5,
    )

    mock_rest.create_order.assert_called_once_with(
        {
            "product_id": 84,
            "size": 1,
            "side": "buy",
            "order_type": "market_order",
            "reduce_only": "false",
            "post_only": "false",
            "bracket_stop_loss_price": "96000.5",
            "bracket_stop_trigger_method": "last_traded_price",
        }
    )
    assert out == {"id": "order-2", "state": "pending"}


@patch("brokers.delta_exchange.DeltaRestClient")
def test_delta_execution_client_attaches_stop_and_target(mock_rest_cls: MagicMock) -> None:
    mock_rest = MagicMock()
    mock_rest.create_order.return_value = {"id": "order-2b", "state": "pending"}
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.place_market_order(
        84,
        "buy",
        1,
        reduce_only=False,
        bracket_stop_loss_price=96000.5,
        bracket_take_profit_price=101000.0,
    )

    mock_rest.create_order.assert_called_once_with(
        {
            "product_id": 84,
            "size": 1,
            "side": "buy",
            "order_type": "market_order",
            "reduce_only": "false",
            "post_only": "false",
            "bracket_stop_loss_price": "96000.5",
            "bracket_take_profit_price": "101000.0",
            "bracket_stop_trigger_method": "last_traded_price",
        }
    )
    assert out == {"id": "order-2b", "state": "pending"}


@patch("brokers.delta_exchange.DeltaRestClient")
def test_delta_execution_client_fallback_when_bracket_exists(mock_rest_cls: MagicMock) -> None:
    mock_rest = MagicMock()
    # First create_order call (with bracket fields) fails. Second (without bracket) succeeds.
    bracket_exists_error = requests.HTTPError(
        "400 HTTP Error: Bad Request {\"error\":{\"code\":\"bracket_order_position_exists\"},\"success\":false}"
    )
    bracket_exists_error.response = MagicMock()
    bracket_exists_error.response.text = (
        "{\"error\":{\"code\":\"bracket_order_position_exists\"},\"success\":false}"
    )
    mock_rest.create_order.side_effect = [bracket_exists_error, {"id": "order-3"}]
    # place_bracket_order also reports bracket exists -> treated as keep-existing.
    mock_rest.place_bracket_order.side_effect = bracket_exists_error
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.place_market_order(
        84,
        "buy",
        1,
        reduce_only=False,
        bracket_stop_loss_price=95000,
    )

    assert out["id"] == "order-3"
    assert out["_bracket_status"] == "kept_existing"


@patch("brokers.delta_exchange.DeltaRestClient")
def test_delta_execution_client_upsert_position_stop_loss(mock_rest_cls: MagicMock) -> None:
    mock_rest = MagicMock()
    mock_rest.place_bracket_order.return_value = {"success": True}
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.upsert_position_stop_loss(84, 95500.25)

    mock_rest.place_bracket_order.assert_called_once_with(
        {
            "product_id": 84,
            "stop_loss_order": {
                "order_type": "market_order",
                "stop_price": "95500.25",
            },
            "bracket_stop_trigger_method": "last_traded_price",
        }
    )
    assert out == {"success": True}


@patch("brokers.delta_exchange.DeltaRestClient")
def test_delta_execution_client_upsert_position_bracket_stop_and_target(mock_rest_cls: MagicMock) -> None:
    mock_rest = MagicMock()
    mock_rest.place_bracket_order.return_value = {"success": True}
    mock_rest_cls.return_value = mock_rest

    ex = DeltaExecutionClient("https://test.example", "key", "secret")
    out = ex.upsert_position_stop_loss(84, stop_loss_price=95500.25, take_profit_price=101000.0)

    mock_rest.place_bracket_order.assert_called_once_with(
        {
            "product_id": 84,
            "stop_loss_order": {
                "order_type": "market_order",
                "stop_price": "95500.25",
            },
            "take_profit_order": {
                "order_type": "market_order",
                "stop_price": "101000.0",
            },
            "bracket_stop_trigger_method": "last_traded_price",
        }
    )
    assert out == {"success": True}
