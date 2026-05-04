from execution.order import Order


class BacktestEngine:
    """
    Walk-forward backtest aligned with ``live_runner`` trade logic:

    - Act only when the strategy signal **changes** to ``BUY`` or ``SELL`` (edge-triggered).
    - **BUY edge**: close full short (if any), then open long with ``order_contracts``.
    - **SELL edge**: close full long (if any), then open short with ``order_contracts``.
    - **Stop-loss**: close full long/short based on entry and ``stop_loss_pct``.

    This keeps backtest PnL comparable to paper/live runs using the same strategy and size.
    """

    def __init__(
        self,
        strategy,
        simulator,
        *,
        order_contracts: int = 1,
        stop_loss_pct: float = 0.0,
        take_profit_pct: float = 0.0,
    ):
        self.strategy = strategy
        self.simulator = simulator
        self.order_contracts = max(1, int(order_contracts))
        self.stop_loss_pct = max(0.0, float(stop_loss_pct))
        self.take_profit_pct = max(0.0, float(take_profit_pct))

    def run(self, candles):
        prev_signal = None
        entry_price: float | None = None
        stop_price: float | None = None
        take_profit_price: float | None = None
        current_trade_id: int | None = None
        next_trade_id = 1

        for i in range(len(candles)):
            mark = float(candles[i].close)
            ts = getattr(candles[i], "timestamp", i)

            # Stop-loss is evaluated first, consistent with live loop risk gating.
            held_now = float(self.simulator.position)
            if self.stop_loss_pct > 0 and entry_price is not None:
                if held_now > 0 and mark <= entry_price * (1.0 - self.stop_loss_pct):
                    risk_amt = abs(entry_price - mark) * held_now
                    self.simulator.execute(
                        Order(
                            "SELL",
                            mark,
                            held_now,
                            timestamp=ts,
                            reason=f"STOP_LOSS_LONG:risk={risk_amt:.6f}",
                            trade_id=current_trade_id,
                            stop_price=stop_price,
                            take_profit_price=take_profit_price,
                            close_reason="stop_loss",
                        )
                    )
                    prev_signal = "BUY"
                    entry_price = None
                    stop_price = None
                    take_profit_price = None
                    current_trade_id = None
                    continue
                if held_now < 0 and mark >= entry_price * (1.0 + self.stop_loss_pct):
                    risk_amt = abs(entry_price - mark) * abs(held_now)
                    self.simulator.execute(
                        Order(
                            "BUY",
                            mark,
                            abs(held_now),
                            timestamp=ts,
                            reason=f"STOP_LOSS_SHORT:risk={risk_amt:.6f}",
                            trade_id=current_trade_id,
                            stop_price=stop_price,
                            take_profit_price=take_profit_price,
                            close_reason="stop_loss",
                        )
                    )
                    prev_signal = "SELL"
                    entry_price = None
                    stop_price = None
                    take_profit_price = None
                    current_trade_id = None
                    continue
            if self.take_profit_pct > 0 and entry_price is not None:
                if held_now > 0 and mark >= entry_price * (1.0 + self.take_profit_pct):
                    risk_amt = abs(entry_price - mark) * held_now
                    self.simulator.execute(
                        Order(
                            "SELL",
                            mark,
                            held_now,
                            timestamp=ts,
                            reason=f"TAKE_PROFIT_LONG:risk={risk_amt:.6f}",
                            trade_id=current_trade_id,
                            stop_price=stop_price,
                            take_profit_price=take_profit_price,
                            close_reason="take_profit",
                        )
                    )
                    prev_signal = "BUY"
                    entry_price = None
                    stop_price = None
                    take_profit_price = None
                    current_trade_id = None
                    continue
                if held_now < 0 and mark <= entry_price * (1.0 - self.take_profit_pct):
                    risk_amt = abs(entry_price - mark) * abs(held_now)
                    self.simulator.execute(
                        Order(
                            "BUY",
                            mark,
                            abs(held_now),
                            timestamp=ts,
                            reason=f"TAKE_PROFIT_SHORT:risk={risk_amt:.6f}",
                            trade_id=current_trade_id,
                            stop_price=stop_price,
                            take_profit_price=take_profit_price,
                            close_reason="take_profit",
                        )
                    )
                    prev_signal = "SELL"
                    entry_price = None
                    stop_price = None
                    take_profit_price = None
                    current_trade_id = None
                    continue

            signal = self.strategy.generate_signal(i, candles)

            if signal != prev_signal and signal == "BUY":
                held = float(self.simulator.position)
                if held < 0:
                    self.simulator.execute(
                        Order(
                            "BUY",
                            mark,
                            abs(held),
                            timestamp=ts,
                            reason="SIGNAL_CLOSE_SHORT",
                            trade_id=current_trade_id,
                            stop_price=stop_price,
                            take_profit_price=take_profit_price,
                            close_reason="signal_flip",
                        )
                    )
                # Cap long entry size by available cash to avoid silent no-fills when
                # ORDER_SIZE_CONTRACTS is larger than what backtest balance can afford.
                est_unit_cost = mark * (1.0 + getattr(self.simulator, "taker_fee_rate", 0.0))
                affordable = int(float(getattr(self.simulator, "balance", 0.0)) // max(est_unit_cost, 1e-12))
                qty = float(max(0, min(int(max(1, self.order_contracts)), affordable)))
                if qty <= 0:
                    prev_signal = signal
                    continue
                if self.stop_loss_pct > 0:
                    risk_amt = abs(mark - (mark * (1.0 - self.stop_loss_pct))) * qty
                else:
                    risk_amt = 0.0
                cur_stop = mark * (1.0 - self.stop_loss_pct) if self.stop_loss_pct > 0 else None
                cur_tp = mark * (1.0 + self.take_profit_pct) if self.take_profit_pct > 0 else None
                current_trade_id = next_trade_id
                next_trade_id += 1
                self.simulator.execute(
                    Order(
                        "BUY",
                        mark,
                        qty,
                        timestamp=ts,
                        reason=f"SIGNAL_OPEN_LONG:risk={risk_amt:.6f}",
                        trade_id=current_trade_id,
                        stop_price=cur_stop,
                        take_profit_price=cur_tp,
                    )
                )
                if float(self.simulator.position) > 0:
                    entry_price = mark
                    stop_price = cur_stop
                    take_profit_price = cur_tp

            elif signal != prev_signal and signal == "SELL":
                held = float(self.simulator.position)
                if held > 0:
                    self.simulator.execute(
                        Order(
                            "SELL",
                            mark,
                            held,
                            timestamp=ts,
                            reason="SIGNAL_CLOSE_LONG",
                            trade_id=current_trade_id,
                            stop_price=stop_price,
                            take_profit_price=take_profit_price,
                            close_reason="signal_flip",
                        )
                    )
                # Keep short entry size aligned with long affordability cap for parity.
                est_unit_cost = mark * (1.0 + getattr(self.simulator, "taker_fee_rate", 0.0))
                affordable = int(float(getattr(self.simulator, "balance", 0.0)) // max(est_unit_cost, 1e-12))
                qty = float(max(0, min(int(max(1, self.order_contracts)), affordable)))
                if qty <= 0:
                    prev_signal = signal
                    continue
                if self.stop_loss_pct > 0:
                    risk_amt = abs((mark * (1.0 + self.stop_loss_pct)) - mark) * qty
                else:
                    risk_amt = 0.0
                cur_stop = mark * (1.0 + self.stop_loss_pct) if self.stop_loss_pct > 0 else None
                cur_tp = mark * (1.0 - self.take_profit_pct) if self.take_profit_pct > 0 else None
                current_trade_id = next_trade_id
                next_trade_id += 1
                self.simulator.execute(
                    Order(
                        "SELL",
                        mark,
                        qty,
                        timestamp=ts,
                        reason=f"SIGNAL_OPEN_SHORT:risk={risk_amt:.6f}",
                        trade_id=current_trade_id,
                        stop_price=cur_stop,
                        take_profit_price=cur_tp,
                    )
                )
                if float(self.simulator.position) < 0:
                    entry_price = mark
                    stop_price = cur_stop
                    take_profit_price = cur_tp

            prev_signal = signal

        return self.simulator
