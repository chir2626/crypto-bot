import os
import argparse
from pprint import pformat

from dotenv import load_dotenv

from config.settings import apply_env_defaults
from data.loader import load_csv
from execution.simulator import Simulator
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_pnl
from strategy.factory import build_strategy


def main():
    load_dotenv()
    apply_env_defaults()
    parser = argparse.ArgumentParser(description="Run CSV backtest.")
    parser.add_argument(
        "--csv",
        default=os.environ["BACKTEST_CSV"],
        help="Path to historical CSV with columns: timestamp,open,high,low,close,volume",
    )
    parser.add_argument("--strategy", default=os.environ["STRATEGY_NAME"], help="ma or rsi")
    parser.add_argument("--ma-short", type=int, default=int(os.environ["MA_SHORT"]))
    parser.add_argument("--ma-long", type=int, default=int(os.environ["MA_LONG"]))
    parser.add_argument("--rsi-period", type=int, default=int(os.environ["RSI_PERIOD"]))
    parser.add_argument("--rsi-ema-period", type=int, default=int(os.environ["RSI_EMA_PERIOD"]))
    parser.add_argument(
        "--rsi-buy-threshold",
        type=float,
        default=float(os.environ["RSI_BUY_THRESHOLD"]),
    )
    parser.add_argument(
        "--rsi-sell-threshold",
        type=float,
        default=float(os.environ["RSI_SELL_THRESHOLD"]),
    )
    parser.add_argument("--rsi-cooldown", type=int, default=int(os.environ["RSI_COOLDOWN"]))
    parser.add_argument(
        "--show-config",
        action="store_true",
        help="Print effective config (env defaults + CLI overrides) before running",
    )
    args = parser.parse_args()

    effective_config = {
        "csv": args.csv,
        "strategy_name": args.strategy,
        "ma_short": args.ma_short,
        "ma_long": args.ma_long,
        "rsi_period": args.rsi_period,
        "rsi_ema_period": args.rsi_ema_period,
        "rsi_buy_threshold": args.rsi_buy_threshold,
        "rsi_sell_threshold": args.rsi_sell_threshold,
        "rsi_cooldown": args.rsi_cooldown,
        "order_contracts": int(os.environ["ORDER_SIZE_CONTRACTS"]),
        "stop_loss_pct": float(os.environ["STOP_LOSS_PCT"]),
        "take_profit_pct": float(os.environ["TAKE_PROFIT_PCT"]),
        "backtest_initial_balance": float(os.environ["BACKTEST_INITIAL_BALANCE"]),
        "backtest_taker_fee_rate": float(os.environ["BACKTEST_TAKER_FEE_RATE"]),
        "backtest_spread_bps": float(os.environ["BACKTEST_SPREAD_BPS"]),
        "backtest_slippage_bps": float(os.environ["BACKTEST_SLIPPAGE_BPS"]),
        "backtest_gst_on_fees_rate": float(os.environ["BACKTEST_GST_ON_FEES_RATE"]),
        "backtest_tds_rate": float(os.environ["BACKTEST_TDS_RATE"]),
        "backtest_tds_apply": os.environ["BACKTEST_TDS_APPLY"],
    }
    if args.show_config:
        print("Effective Config (main.py)")
        print(pformat(effective_config, sort_dicts=True))

    candles = load_csv(args.csv)
    if not candles:
        raise RuntimeError(f"No candles loaded from {args.csv}")

    strategy = build_strategy(
        args.strategy,
        ma_short=args.ma_short,
        ma_long=args.ma_long,
        rsi_period=args.rsi_period,
        rsi_ema_period=args.rsi_ema_period,
        rsi_buy_threshold=args.rsi_buy_threshold,
        rsi_sell_threshold=args.rsi_sell_threshold,
        rsi_cooldown=args.rsi_cooldown,
    )
    # Taker fee + spread/slippage model (see execution/simulator.py). TDS excluded by default — pass tds_rate=0.01 if modeling India 194S.
    simulator = Simulator(
        initial_balance=float(os.environ["BACKTEST_INITIAL_BALANCE"]),
        taker_fee_rate=float(os.environ["BACKTEST_TAKER_FEE_RATE"]),
        spread_bps=float(os.environ["BACKTEST_SPREAD_BPS"]),
        slippage_bps=float(os.environ["BACKTEST_SLIPPAGE_BPS"]),
        tds_rate=float(os.environ["BACKTEST_TDS_RATE"]),
        tds_apply=os.environ["BACKTEST_TDS_APPLY"],
        gst_on_trading_fees_rate=float(os.environ["BACKTEST_GST_ON_FEES_RATE"]),
    )
    # Match live_runner: same edge-triggered logic; size matches ORDER_SIZE_CONTRACTS / --order-contracts.
    order_contracts = effective_config["order_contracts"]
    stop_loss_pct = effective_config["stop_loss_pct"]
    take_profit_pct = effective_config["take_profit_pct"]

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
