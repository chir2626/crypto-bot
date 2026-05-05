"""
Improved Simulator with:
- Spread
- Slippage
- Fees
- PnL application
"""

class Simulator:

    def __init__(
        self,
        initial_balance: float = 100000,
        *,
        taker_fee_rate: float = 0.0005,
        spread_bps: float = 4.0,
        slippage_bps: float = 2.0,
        contract_value: float = 1.0
    ):
        self.balance = float(initial_balance)
        self.taker_fee_rate = float(taker_fee_rate)
        self.spread_bps = float(spread_bps)
        self.slippage_bps = float(slippage_bps)
        self.contract_value = float(contract_value)

    # -----------------------------
    # Apply execution costs
    # -----------------------------
    def apply_costs(self, price: float, side: str) -> float:
        spread = price * (self.spread_bps / 10000)
        slippage = price * (self.slippage_bps / 10000)

        if side == "BUY":
            return price + (spread / 2) + slippage
        elif side == "SELL":
            return price - (spread / 2) - slippage
        else:
            raise ValueError(f"Invalid side: {side}")

    # -----------------------------
    # Execute trade
    # -----------------------------
    def execute(self, side: str, price: float, size: float) -> float:
        fill_price = self.apply_costs(price, side)

        notional = fill_price * size * self.contract_value
        fee = notional * self.taker_fee_rate

        # Deduct fee
        self.balance -= fee

        return fill_price

    # -----------------------------
    # APPLY PnL (THIS WAS MISSING)
    # -----------------------------
    def apply_pnl(self, pnl: float):
        """
        Called by engine when a position is closed.
        """
        self.balance += pnl

    # -----------------------------
    # Debug
    # -----------------------------
    def __repr__(self):
        return f"Simulator(balance={self.balance:.2f})"