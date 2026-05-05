from core.position import Position
from execution.order import Order
from risk.risk_manager import RiskManager


class BacktestEngine:
    """
    Walk-forward backtest aligned with ``live_runner`` trade logic:

    - Act only when the strategy signal **changes** to ``BUY`` or ``SELL`` (edge-triggered).
    - **BUY edge**: close full short (if any), then open long.
    - **SELL edge**: close full long (if any), then open short.
    - **Stop-loss / Take-profit**: checked against candle high/low (not just close)
      via ``Position.check_exit()`` for more realistic intra-bar stop triggers.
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
        extra_candles: dict | None = None,
    ):
        self.strategy = strategy
        self.simulator = simulator
        self.order_contracts = max(1, int(order_contracts))
        self.stop_loss_pct = max(0.0, float(stop_loss_pct))
        self.take_profit_pct = max(0.0, float(take_profit_pct))
        self.contract_value = max(1e-12, float(contract_value))
        self.risk_mgr = RiskManager(max_position_size=max(0.0, float(risk_per_trade_pct)))
        self.extra_candles = extra_candles or {}

    def _calc_qty(self, mark: float, stop_for_sizing: float) -> float:
        balance = float(getattr(self.simulator, "balance", 0.0))
        adaptive = self.risk_mgr.get_contract_size_by_risk(
            balance=balance,
            entry_price=mark,
            stop_price=stop_for_sizing,
            contract_value=self.contract_value,
        )
        cost_per_contract = mark * self.contract_value * (1.0 + getattr(self.simulator, "taker_fee_rate", 0.0))
        affordable = int(balance // max(cost_per_contract, 1e-12))
        return float(max(0, min(self.order_contracts, int(adaptive), affordable)))

    def run(self, candles):
        prev_signal = None
        pos: Position | None = None
        current_trade_id: int | None = None
        next_trade_id = 1

        for i in range(len(candles)):
            mark = float(candles[i].close)
            ts = getattr(candles[i], "timestamp", i)

            # --- SL/TP exit via Position (uses candle high/low) ---
            if pos is not None:
                exit_side, exit_price, exit_reason = pos.check_exit(candles[i])
                if exit_side is not None:
                    held = abs(float(self.simulator.position))
                    risk_amt = abs(pos.entry_price - exit_price) * held * self.contract_value
                    label = f"STOP_LOSS_{pos.side}" if exit_reason == "stop_loss" else f"TAKE_PROFIT_{pos.side}"
                    self.simulator.execute(
                        Order(
                            exit_side,
                            exit_price,
                            held,
                            timestamp=ts,
                            reason=f"{label}:risk={risk_amt:.6f}",
                            trade_id=current_trade_id,
                            stop_price=pos.sl,
                            take_profit_price=pos.tp,
                            close_reason=exit_reason,
                        )
                    )
                    prev_signal = "BUY" if pos.side == "LONG" else "SELL"
                    pos = None
                    current_trade_id = None
                    continue

            # --- Strategy signal ---
            if self.extra_candles:
                signal = self.strategy.generate_signal(i, candles, **self.extra_candles)
            else:
                signal = self.strategy.generate_signal(i, candles)

            if signal != prev_signal and signal == "BUY":
                held = float(self.simulator.position)
                if held < 0:
                    self.simulator.execute(
                        Order(
                            "BUY", mark, abs(held), timestamp=ts,
                            reason="SIGNAL_CLOSE_SHORT", trade_id=current_trade_id,
                            stop_price=pos.sl if pos else None,
                            take_profit_price=pos.tp if pos else None,
                            close_reason="signal_flip",
                        )
                    )
                    pos = None
                if float(self.simulator.position) > 0:
                    prev_signal = signal
                    continue
                cur_stop = mark * (1.0 - self.stop_loss_pct) if self.stop_loss_pct > 0 else None
                cur_tp = mark * (1.0 + self.take_profit_pct) if self.take_profit_pct > 0 else None
                stop_for_sizing = cur_stop if cur_stop is not None else mark * 0.99
                qty = self._calc_qty(mark, stop_for_sizing)
                if qty <= 0:
                    prev_signal = signal
                    continue
                risk_amt = abs(mark - stop_for_sizing) * qty * self.contract_value
                current_trade_id = next_trade_id
                next_trade_id += 1
                self.simulator.execute(
                    Order(
                        "BUY", mark, qty, timestamp=ts,
                        reason=f"SIGNAL_OPEN_LONG:risk={risk_amt:.6f}",
                        trade_id=current_trade_id,
                        stop_price=cur_stop, take_profit_price=cur_tp,
                    )
                )
                if float(self.simulator.position) > 0:
                    pos = Position("LONG", mark, qty, cur_stop, cur_tp)

            elif signal != prev_signal and signal == "SELL":
                held = float(self.simulator.position)
                if held > 0:
                    self.simulator.execute(
                        Order(
                            "SELL", mark, held, timestamp=ts,
                            reason="SIGNAL_CLOSE_LONG", trade_id=current_trade_id,
                            stop_price=pos.sl if pos else None,
                            take_profit_price=pos.tp if pos else None,
                            close_reason="signal_flip",
                        )
                    )
                    pos = None
                if float(self.simulator.position) < 0:
                    prev_signal = signal
                    continue
                cur_stop = mark * (1.0 + self.stop_loss_pct) if self.stop_loss_pct > 0 else None
                cur_tp = mark * (1.0 - self.take_profit_pct) if self.take_profit_pct > 0 else None
                stop_for_sizing = cur_stop if cur_stop is not None else mark * 1.01
                qty = self._calc_qty(mark, stop_for_sizing)
                if qty <= 0:
                    prev_signal = signal
                    continue
                risk_amt = abs(mark - stop_for_sizing) * qty * self.contract_value
                current_trade_id = next_trade_id
                next_trade_id += 1
                self.simulator.execute(
                    Order(
                        "SELL", mark, qty, timestamp=ts,
                        reason=f"SIGNAL_OPEN_SHORT:risk={risk_amt:.6f}",
                        trade_id=current_trade_id,
                        stop_price=cur_stop, take_profit_price=cur_tp,
                    )
                )
                if float(self.simulator.position) < 0:
                    pos = Position("SHORT", mark, qty, cur_stop, cur_tp)

            prev_signal = signal

        return self.simulator
