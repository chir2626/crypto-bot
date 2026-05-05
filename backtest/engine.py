from execution.order import Order
from risk.risk_manager import RiskManager


class BacktestEngine:
    """
    Walk-forward backtest aligned with ``live_runner`` trade logic:

    - Act only when the strategy signal **changes** to ``BUY`` or ``SELL`` (edge-triggered).
    - **BUY edge**: close full short (if any), then open long.
    - **SELL edge**: close full long (if any), then open short.
    - **Stop-loss / Take-profit**: close position based on entry and pct thresholds.
    - **Position sizing**: risk-based via ``RiskManager`` (same as live_runner),
      capped by ``order_contracts`` and available balance.
    """

    def __init__(
        self,
        strategy,
        simulator,
        *,
        order_contracts: int = 1,
        stop_loss_pct: float = 0.0,
        take_profit_pct: float = 0.0,
        risk_per_trade_pct: float = 0.01,
        contract_value: float = 1.0,
    ):
        self.strategy = strategy
        self.simulator = simulator
        self.order_contracts = max(1, int(order_contracts))
        self.stop_loss_pct = max(0.0, float(stop_loss_pct))
        self.take_profit_pct = max(0.0, float(take_profit_pct))
        self.contract_value = max(1e-12, float(contract_value))
        self.risk_mgr = RiskManager(max_position_size=max(0.0, float(risk_per_trade_pct)))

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
                    risk_amt = abs(entry_price - mark) * held_now * self.contract_value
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
                    risk_amt = abs(entry_price - mark) * abs(held_now) * self.contract_value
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
                    risk_amt = abs(entry_price - mark) * held_now * self.contract_value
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
                    risk_amt = abs(entry_price - mark) * abs(held_now) * self.contract_value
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
                if float(self.simulator.position) > 0:
                    prev_signal = signal
                    continue
                cur_stop = mark * (1.0 - self.stop_loss_pct) if self.stop_loss_pct > 0 else None
                cur_tp = mark * (1.0 + self.take_profit_pct) if self.take_profit_pct > 0 else None
                balance = float(getattr(self.simulator, "balance", 0.0))
                stop_for_sizing = cur_stop if cur_stop is not None else mark * 0.99
                adaptive = self.risk_mgr.get_contract_size_by_risk(
                    balance=balance,
                    entry_price=mark,
                    stop_price=stop_for_sizing,
                    contract_value=self.contract_value,
                )
                cost_per_contract = mark * self.contract_value * (1.0 + getattr(self.simulator, "taker_fee_rate", 0.0))
                affordable = int(balance // max(cost_per_contract, 1e-12))
                qty = float(max(0, min(self.order_contracts, int(adaptive), affordable)))
                if qty <= 0:
                    prev_signal = signal
                    continue
                risk_amt = abs(mark - stop_for_sizing) * qty * self.contract_value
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
                if float(self.simulator.position) < 0:
                    prev_signal = signal
                    continue
                cur_stop = mark * (1.0 + self.stop_loss_pct) if self.stop_loss_pct > 0 else None
                cur_tp = mark * (1.0 - self.take_profit_pct) if self.take_profit_pct > 0 else None
                balance = float(getattr(self.simulator, "balance", 0.0))
                stop_for_sizing = cur_stop if cur_stop is not None else mark * 1.01
                adaptive = self.risk_mgr.get_contract_size_by_risk(
                    balance=balance,
                    entry_price=mark,
                    stop_price=stop_for_sizing,
                    contract_value=self.contract_value,
                )
                cost_per_contract = mark * self.contract_value * (1.0 + getattr(self.simulator, "taker_fee_rate", 0.0))
                affordable = int(balance // max(cost_per_contract, 1e-12))
                qty = float(max(0, min(self.order_contracts, int(adaptive), affordable)))
                if qty <= 0:
                    prev_signal = signal
                    continue
                risk_amt = abs(mark - stop_for_sizing) * qty * self.contract_value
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
