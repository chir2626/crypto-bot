"""
Paper execution with configurable costs for more realistic PnL vs live trading.

Delta Exchange charges maker/taker fees as a fraction of *notional*; exact rates
vary by product, tier, and region — check https://www.delta.exchange/fees/ and
product `product_specs` from the API. Typical **taker** reference for perpetuals
is often **~0.03%–0.05%** (verify on your account).

**Spread & slippage** are *models*: the backtest only has a mid price (e.g. close).
We apply half the quoted spread plus slippage (in basis points) so buys fill worse
and sells fill worse than mid.

**India TDS (Section 194S)** on virtual digital assets is often **1%** of
consideration in scope; real treatment depends on counterparty, thresholds, and
whether the exchange deducts per trade — this code applies a simple configurable
deduction for scenario planning, not tax advice.

**GST on trading fees** (India): optional extra on the *exchange fee* amount only
(`gst_on_trading_fees_rate`), not on full notional.
"""


class Simulator:

    def __init__(
        self,
        initial_balance: float = 100_000,
        *,
        taker_fee_rate: float = 0.0005,
        spread_bps: float = 4.0,
        slippage_bps: float = 2.0,
        tds_rate: float = 0.0,
        tds_apply: str = "each_leg",
        gst_on_trading_fees_rate: float = 0.0,
        allow_short: bool = True,
        contract_value: float = 1.0,
    ):
        """
        Args:
            taker_fee_rate: Exchange taker fee as decimal (e.g. 0.0005 = 5 bps = 0.05%).
            spread_bps: Full bid–ask width in basis points; half applied against you per side.
            slippage_bps: Extra adverse movement (bps) added on top of half-spread.
            tds_rate: India VDA TDS rate (e.g. 0.01 for 1%); use 0 to disable.
            tds_apply: ``each_leg`` | ``sell_only`` — where to apply TDS notional drag.
            gst_on_trading_fees_rate: e.g. 0.18 for 18% GST on the trading fee line item.
            contract_value: Value of 1 contract in base asset units (e.g. 0.001 BTC per contract).
        """
        self.balance = float(initial_balance)
        self.initial_balance = float(initial_balance)
        self.contract_value = max(1e-12, float(contract_value))
        self.position = 0.0
        self.trades: list = []
        self.executions: list[dict] = []

        self.taker_fee_rate = float(taker_fee_rate)
        self.spread_bps = float(spread_bps)
        self.slippage_bps = float(slippage_bps)
        self.tds_rate = float(tds_rate)
        self.tds_apply = tds_apply if tds_apply in ("each_leg", "sell_only") else "each_leg"
        self.gst_on_trading_fees_rate = float(gst_on_trading_fees_rate)
        self.allow_short = bool(allow_short)

        self.cumulative_trading_fees = 0.0
        self.cumulative_gst_on_fees = 0.0
        self.cumulative_tds = 0.0
        self.realized_pnl = 0.0
        self.avg_entry_price = 0.0

    def _bps(self, x: float) -> float:
        return x / 10_000.0

    def _effective_fill_price(self, mid: float, side: str) -> float:
        half_spread = self.spread_bps / 2.0
        adverse_bps = half_spread + self.slippage_bps
        frac = self._bps(adverse_bps)
        if side == "BUY":
            return mid * (1.0 + frac)
        return mid * (1.0 - frac)

    def _should_apply_tds(self, side: str) -> bool:
        if self.tds_rate <= 0:
            return False
        if self.tds_apply == "each_leg":
            return True
        return side == "SELL"

    def execute(self, order):
        mid = float(order.price)
        qty = float(order.quantity)
        side = order.side
        reason = getattr(order, "reason", None)
        ts = getattr(order, "timestamp", None)
        trade_id = getattr(order, "trade_id", None)
        stop_price = getattr(order, "stop_price", None)
        take_profit_price = getattr(order, "take_profit_price", None)
        close_reason = getattr(order, "close_reason", None)
        pos_before = self.position
        bal_before = self.balance
        realized_delta = 0.0

        if side == "BUY":
            fill = self._effective_fill_price(mid, "BUY")
            notional = fill * qty * self.contract_value
            trading_fee = notional * self.taker_fee_rate
            gst_on_fee = trading_fee * self.gst_on_trading_fees_rate
            tds = notional * self.tds_rate if self._should_apply_tds("BUY") else 0.0
            total = notional + trading_fee + gst_on_fee + tds

            if self.balance >= total:
                if self.position < 0:
                    close_qty = min(qty, abs(self.position))
                    realized_delta += (self.avg_entry_price - fill) * close_qty * self.contract_value

                self.balance -= total
                self.position += qty
                self.trades.append(order)
                self.cumulative_trading_fees += trading_fee
                self.cumulative_gst_on_fees += gst_on_fee
                self.cumulative_tds += tds
                self.realized_pnl += realized_delta

                # Update average entry price for remaining/open position.
                self._update_avg_entry_after_fill("BUY", fill, qty, pos_before)

                self.executions.append(
                    {
                        "timestamp": ts,
                        "reason": reason or "UNSPECIFIED",
                        "trade_id": trade_id,
                        "stop_price": stop_price,
                        "take_profit_price": take_profit_price,
                        "close_reason": close_reason,
                        "side": side,
                        "qty": qty,
                        "mid": mid,
                        "fill": fill,
                        "cash_delta": self.balance - bal_before,
                        "position_after": self.position,
                        "equity_after": self.balance + (self.position * mid * self.contract_value),
                        "notional_exposure_after": abs(self.position * mid * self.contract_value),
                        "realized_pnl_delta": realized_delta,
                    }
                )

        elif side == "SELL":
            if not self.allow_short and self.position + 1e-12 < qty:
                return
            fill = self._effective_fill_price(mid, "SELL")
            notional = fill * qty * self.contract_value
            trading_fee = notional * self.taker_fee_rate
            gst_on_fee = trading_fee * self.gst_on_trading_fees_rate
            tds = notional * self.tds_rate if self._should_apply_tds("SELL") else 0.0
            proceeds = notional - trading_fee - gst_on_fee - tds

            if self.position > 0:
                close_qty = min(qty, self.position)
                realized_delta += (fill - self.avg_entry_price) * close_qty * self.contract_value

            self.balance += proceeds
            self.position -= qty
            self.trades.append(order)
            self.cumulative_trading_fees += trading_fee
            self.cumulative_gst_on_fees += gst_on_fee
            self.cumulative_tds += tds
            self.realized_pnl += realized_delta

            self._update_avg_entry_after_fill("SELL", fill, qty, pos_before)

            self.executions.append(
                {
                    "timestamp": ts,
                    "reason": reason or "UNSPECIFIED",
                    "trade_id": trade_id,
                    "stop_price": stop_price,
                    "take_profit_price": take_profit_price,
                    "close_reason": close_reason,
                    "side": side,
                    "qty": qty,
                    "mid": mid,
                    "fill": fill,
                    "cash_delta": self.balance - bal_before,
                    "position_after": self.position,
                    "equity_after": self.balance + (self.position * mid * self.contract_value),
                    "notional_exposure_after": abs(self.position * mid * self.contract_value),
                    "realized_pnl_delta": realized_delta,
                }
            )

    def _update_avg_entry_after_fill(self, side: str, fill: float, qty: float, pos_before: float) -> None:
        pos_after = self.position
        if abs(pos_after) < 1e-12:
            self.avg_entry_price = 0.0
            return

        if side == "BUY":
            if pos_before >= 0:
                # Add/increase long.
                if pos_before + qty > 0:
                    self.avg_entry_price = (
                        (self.avg_entry_price * pos_before) + (fill * qty)
                    ) / (pos_before + qty)
            else:
                # Covered short; if flipped to long, new basis is current fill.
                if pos_after > 0:
                    self.avg_entry_price = fill
                # if still short, keep existing short basis
        else:  # SELL
            if pos_before <= 0:
                # Add/increase short.
                short_before = abs(pos_before)
                if short_before + qty > 0:
                    self.avg_entry_price = (
                        (self.avg_entry_price * short_before) + (fill * qty)
                    ) / (short_before + qty)
            else:
                # Reduced long; if flipped to short, new short basis is fill.
                if pos_after < 0:
                    self.avg_entry_price = fill
                # if still long, keep existing long basis
