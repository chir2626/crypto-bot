import os
import argparse

from dotenv import load_dotenv

from data.loader import load_csv
from execution.simulator import Simulator
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_pnl
from strategy.factory import build_strategy


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run CSV backtest.")
    parser.add_argument(
        "--csv",
        default=os.environ.get("BACKTEST_CSV", "data/sample.csv"),
        help="Path to historical CSV with columns: timestamp,open,high,low,close,volume",
    )
    parser.add_argument("--strategy", default=os.environ.get("STRATEGY_NAME", "ma"), help="ma or rsi")
    parser.add_argument("--ma-short", type=int, default=int(os.environ.get("MA_SHORT", "5")))
    parser.add_argument("--ma-long", type=int, default=int(os.environ.get("MA_LONG", "20")))
    parser.add_argument("--rsi-period", type=int, default=int(os.environ.get("RSI_PERIOD", "14")))
    parser.add_argument("--rsi-oversold", type=float, default=float(os.environ.get("RSI_OVERSOLD", "30")))
    parser.add_argument("--rsi-overbought", type=float, default=float(os.environ.get("RSI_OVERBOUGHT", "70")))
    args = parser.parse_args()

    candles = load_csv(args.csv)
    if not candles:
        raise RuntimeError(f"No candles loaded from {args.csv}")

    strategy = build_strategy(
        args.strategy,
        ma_short=args.ma_short,
        ma_long=args.ma_long,
        rsi_period=args.rsi_period,
        rsi_oversold=args.rsi_oversold,
        rsi_overbought=args.rsi_overbought,
    )
    # Taker fee + spread/slippage model (see execution/simulator.py). TDS excluded by default — pass tds_rate=0.01 if modeling India 194S.
    simulator = Simulator(
        taker_fee_rate=0.0005,
        spread_bps=4.0,
        slippage_bps=2.0,
        gst_on_trading_fees_rate=0.0,
    )
    # Match live_runner: same edge-triggered logic; size matches ORDER_SIZE_CONTRACTS / --order-contracts.
    order_contracts = int(os.environ.get("ORDER_SIZE_CONTRACTS", "1"))
    stop_loss_pct = float(os.environ.get("STOP_LOSS_PCT", "0.02"))
    take_profit_pct = float(os.environ.get("TAKE_PROFIT_PCT", "0.03"))

    engine = BacktestEngine(
        strategy,
        simulator,
        order_contracts=order_contracts,
        stop_loss_pct=max(0.0, stop_loss_pct),
        take_profit_pct=max(0.0, take_profit_pct),
    )
    result = engine.run(candles)

    final_price = candles[-1].close
    pnl = calculate_pnl(result, final_price)
    start_ts = candles[0].timestamp
    end_ts = candles[-1].timestamp

    print("Backtest Summary")
    print("Input CSV:", args.csv)
    print("Strategy:", args.strategy)
    print("Period:", start_ts, "->", end_ts, "| Candles:", len(candles))
    print("Initial Capital:", getattr(result, "initial_balance", "N/A"))
    print("Final Balance:", result.balance)
    print("Final Position:", result.position)
    print("PnL (mark at last close):", pnl)
    print("Realized PnL (trades only):", getattr(result, "realized_pnl", 0))
    print(
        "Cumulative trading fees:",
        getattr(result, "cumulative_trading_fees", 0),
        "| GST on fees:",
        getattr(result, "cumulative_gst_on_fees", 0),
        "| TDS (modeled):",
        getattr(result, "cumulative_tds", 0),
    )
    executions = getattr(result, "executions", [])
    print("Total trades:", len(executions))
    if executions:
        sl_hits = 0
        tp_hits = 0
        for ex in executions:
            reason = str(ex.get("reason") or "")
            if reason.startswith("STOP_LOSS"):
                sl_hits += 1
            if reason.startswith("TAKE_PROFIT"):
                tp_hits += 1
        print("Stop-loss exits:", sl_hits, "| Take-profit exits:", tp_hits)
        print(
            "idx,timestamp,trade_id,reason,event_type,close_reason,risk_at_entry,stop_price,target_price,side,qty,mid,fill,cash_delta,position_after,equity_after,notional_exposure_after,realized_pnl_delta"
        )
        for i, ex in enumerate(executions, 1):
            reason = str(ex.get("reason") or "UNSPECIFIED")
            risk_at_entry = ""
            if ":risk=" in reason:
                reason, risk_at_entry = reason.split(":risk=", 1)
            if reason.startswith("STOP_LOSS"):
                event_type = "STOP_LOSS_HIT"
            elif reason.startswith("TAKE_PROFIT"):
                event_type = "TAKE_PROFIT_HIT"
            elif reason.startswith("SIGNAL"):
                event_type = "SIGNAL_EVENT"
            else:
                event_type = "OTHER"
            print(
                f"{i},{ex.get('timestamp')},{ex.get('trade_id')},{reason},{event_type},{ex.get('close_reason') or ''},"
                f"{risk_at_entry},{ex.get('stop_price') or ''},{ex.get('take_profit_price') or ''},{ex.get('side')},"
                f"{ex.get('qty'):.6f},{ex.get('mid'):.6f},{ex.get('fill'):.6f},"
                f"{ex.get('cash_delta'):.6f},{ex.get('position_after'):.6f},"
                f"{ex.get('equity_after'):.6f},{ex.get('notional_exposure_after'):.6f},"
                f"{ex.get('realized_pnl_delta'):.6f}"
            )


if __name__ == "__main__":
    main()
