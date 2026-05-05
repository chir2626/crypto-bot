from core.position import Position
from risk.risk_manager import RiskManager
from data.tracker import TradeTracker, Trade


class BacktestEngine:

    def __init__(
        self,
        strategy,
        simulator,
        *,
        stop_loss_pct=0.01,
        take_profit_pct=0.02,
        risk_per_trade_pct=0.01,
    ):
        self.strategy = strategy
        self.simulator = simulator
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct

        self.risk_mgr = RiskManager(max_position_size=risk_per_trade_pct)
        self.position = None

        # NEW
        self.tracker = TradeTracker()

    def run(self, candles):
        for i in range(len(candles)):
            price = candles[i].close

            # -----------------
            # EXIT
            # -----------------
            if self.position:
                exit_signal = self.position.check_exit(price)

                if exit_signal:
                    exit_price = self.simulator.execute(
                        exit_signal,
                        price,
                        self.position.size
                    )

                    entry_price = self.position.entry_price
                    size = self.position.size

                    pnl = (exit_price - entry_price) * size

                    if self.position.side == "SHORT":
                        pnl = -pnl

                    # Apply to balance
                    self.simulator.apply_pnl(pnl)

                    # Log trade
                    self.tracker.log_trade(
                        Trade(
                            side=self.position.side,
                            entry=entry_price,
                            exit=exit_price,
                            size=size,
                            pnl=pnl
                        )
                    )

                    self.position = None

            # -----------------
            # ENTRY
            # -----------------
            signal = self.strategy.generate_signal(i, candles)

            decision = self.risk_mgr.evaluate_trade(
                signal=signal,
                current_position=self.position,
                balance=self.simulator.balance,
                price=price,
                stop_loss_pct=self.stop_loss_pct,
                rr=2.0,
            )

            if decision.get("approved"):
                entry_price = self.simulator.execute(
                    signal,
                    price,
                    decision["size"]
                )

                self.position = Position(
                    decision["side"],
                    entry_price,
                    decision["size"],
                    decision["sl"],
                    decision["tp"],
                )

        return self.tracker