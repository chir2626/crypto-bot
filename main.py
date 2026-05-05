import os
import argparse
from dotenv import load_dotenv

from config.settings import apply_env_defaults, load_strategy_config
from data.loader import load_csv

from execution.simulator import Simulator
from backtest.engine import BacktestEngine
from strategy.factory import build_strategy


def main():
    # -----------------------------
    # Setup
    # -----------------------------
    load_dotenv()
    apply_env_defaults()

    parser = argparse.ArgumentParser(description="Run backtest")
    parser.add_argument(
        "--csv",
        default=os.environ.get("BACKTEST_CSV"),
        help="Path to CSV (timestamp, open, high, low, close, volume)",
    )
    parser.add_argument(
        "--strategy",
        default=os.environ.get("STRATEGY_NAME", "rsi"),
        help="Strategy name",
    )

    args = parser.parse_args()

    # -----------------------------
    # Load data
    # -----------------------------
    candles = load_csv(args.csv)

    # -----------------------------
    # Load strategy config
    # -----------------------------
    strat_cfg = load_strategy_config(args.strategy)
    strat_params = strat_cfg["params"]

    strategy = build_strategy(args.strategy, strat_params)

    # -----------------------------
    # Simulator setup
    # -----------------------------
    simulator = Simulator(
        initial_balance=float(os.environ.get("INITIAL_BALANCE", 100000)),
        taker_fee_rate=float(os.environ.get("TAKER_FEE", 0.0005)),
        spread_bps=float(os.environ.get("SPREAD_BPS", 4)),
        slippage_bps=float(os.environ.get("SLIPPAGE_BPS", 2)),
    )

    # -----------------------------
    # Engine setup
    # -----------------------------
    engine = BacktestEngine(
        strategy=strategy,
        simulator=simulator,
        stop_loss_pct=float(strat_params.get("stop_loss_pct", 0.01)),
        take_profit_pct=float(strat_params.get("take_profit_pct", 0.02)),
        risk_per_trade_pct=float(os.environ.get("RISK_PER_TRADE", 0.01)),
    )

    # -----------------------------
    # Run backtest
    # -----------------------------
    print("\nRunning backtest...\n")
    engine.run(candles)

    # -----------------------------
    # Results
    # -----------------------------
    tracker = engine.run(candles)

    final_balance = simulator.balance
    initial_balance = float(os.environ.get("INITIAL_BALANCE", 100000))

    pnl = final_balance - initial_balance
    pnl_pct = (pnl / initial_balance) * 100

    summary = tracker.summary()

    print("========== RESULTS ==========")
    print(f"Initial Balance : {initial_balance:.2f}")
    print(f"Final Balance   : {final_balance:.2f}")
    print(f"PnL             : {pnl:.2f}")
    print(f"PnL %           : {pnl_pct:.2f}%")

    print("\n--- Trade Stats ---")
    print(f"Total Trades : {summary['total_trades']}")
    print(f"Wins         : {summary['wins']}")
    print(f"Losses       : {summary['losses']}")
    print(f"Win Rate     : {summary['win_rate']:.2f}%")
    print(f"Avg PnL      : {summary['avg_pnl']:.2f}")

    print("=============================\n")


if __name__ == "__main__":
    main()