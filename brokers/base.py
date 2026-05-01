from typing import Any, Mapping, Protocol, runtime_checkable


@runtime_checkable
class ExecutionClient(Protocol):
    """Broker-neutral execution surface. Implement per venue (Delta now, equities later)."""

    def place_market_order(
        self,
        product_id: int,
        side: str,
        size: int,
        *,
        reduce_only: bool = False,
    ) -> Mapping[str, Any]:
        ...

    def cancel_order(self, product_id: int, order_id: str) -> Mapping[str, Any]:
        ...
