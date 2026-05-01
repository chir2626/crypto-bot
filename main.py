from data.loader import load_csv
from strategy.moving_average import MovingAverageStrategy
from execution.simulator import Simulator
from risk.risk_manager import RiskManager
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_pnl

def main():
    candles = load_csv("data/sample.csv")

    strategy = MovingAverageStrategy()
    simulator = Simulator()
    risk_manager = RiskManager()

    engine = BacktestEngine(strategy, simulator, risk_manager)
    result = engine.run(candles)

    final_price = candles[-1].close
    pnl = calculate_pnl(result, final_price)

    print("Final Balance:", result.balance)
    print("Final Position:", result.position)
    print("PnL:", pnl)

if __name__ == "__main__":
    main()
