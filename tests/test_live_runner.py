from __future__ import annotations

import pytest

from live_runner import (
    _resolution_seconds,
    fetch_recent_candles,
    net_position_contracts,
)


def test_resolution_seconds() -> None:
    assert _resolution_seconds("5m") == 300
    assert _resolution_seconds("1h") == 3600
    assert _resolution_seconds("1d") == 86400


def test_resolution_seconds_invalid() -> None:
    with pytest.raises(ValueError):
        _resolution_seconds("xs")


def test_fetch_recent_candles_sorts_and_truncates() -> None:
    calls: dict = {}

    class FakeClient:
        def get_candles(self, symbol: str, resolution: str, start: int, end: int):
            calls["symbol"] = symbol
            return [
                {"time": 100, "open": 3.0, "high": 3.1, "low": 2.9, "close": 3.0, "volume": 10},
                {"time": 50, "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 11},
                {"time": 75, "open": 2.0, "high": 2.1, "low": 1.9, "close": 2.0, "volume": 12},
            ]

    fc = FakeClient()
    candles = fetch_recent_candles(fc, "BTCUSDT", "5m", lookback_bars=2)
    assert [c.close for c in candles] == [2.0, 3.0]
    assert calls["symbol"] == "BTCUSDT"


def test_net_position_contracts_dict() -> None:
    payload = {"product_id": 84, "size": 3}
    assert net_position_contracts(payload, 84) == 3


def test_net_position_contracts_list() -> None:
    payload = [{"product_id": 84, "size": -2}, {"product_id": 99, "size": 9}]
    assert net_position_contracts(payload, 84) == -2


def test_net_position_contracts_missing() -> None:
    assert net_position_contracts([], 84) == 0
    assert net_position_contracts(None, 84) == 0
