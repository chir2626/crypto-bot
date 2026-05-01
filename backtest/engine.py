from execution.order import Order

class BacktestEngine:

    def __init__(self, strategy, simulator, risk_manager):
        self.strategy = strategy
        self.simulator = simulator
        self.risk_manager = risk_manager

    def run(self, candles):
        prices = [c.close for c in candles]

        for i in range(len(prices)):
            signal = self.strategy.generate_signal(i, prices)

            if signal == "BUY":
                qty = self.risk_manager.get_position_size(
                    self.simulator.balance,
                    prices[i]
                )
                order = Order("BUY", prices[i], qty)
                self.simulator.execute(order)

            elif signal == "SELL":
                qty = self.simulator.position
                order = Order("SELL", prices[i], qty)
                self.simulator.execute(order)

        return self.simulator
