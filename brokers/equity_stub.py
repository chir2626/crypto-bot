from typing import Any, Mapping


class EquityExecutionStub:
    """Placeholder for a future Indian equity broker adapter (e.g. Kite Connect)."""

    def place_market_order(
        self,
        product_id: int,
        side: str,
        size: int,
        *,
        reduce_only: bool = False,
    ) -> Mapping[str, Any]:
        raise NotImplementedError(
            "Equity execution is not wired yet; use DeltaExecutionClient for crypto."
        )

    def cancel_order(self, product_id: int, order_id: str) -> Mapping[str, Any]:
        raise NotImplementedError(
            "Equity execution is not wired yet; use DeltaExecutionClient for crypto."
        )
