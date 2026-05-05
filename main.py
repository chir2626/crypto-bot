import os
import argparse
from datetime import datetime, timezone
from pprint import pformat

from dotenv import load_dotenv

from config.settings import apply_env_defaults, load_strategy_config
from data.loader import load_csv
from data.tracker import TradeTracker
from execution.simulator import Simulator
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_pnl
from strategy.factory import build_strategy, MULTI_TIMEFRAME_STRATEGIES


def main():
    load_dotenv()
    apply_env_defaults()
    parser = argparse.ArgumentParser(description="Run CSV backtest.")
    parser.add_argument(
        "--csv",
        default=os.environ["BACKTEST_CSV"],
        help="Path to historical CSV with columns: timestamp,open,high,low,close,volume",
    )
    parser.add_argument("--strategy", default=os.environ["STRATEGY_NAME"], help="ma, rsi, rsi_gpt, rsi_mtf, rsi_mtf_pro")
    parser.add_argument(
        "--csv-15m",
        default=None,
        help="15-minute CSV for multi-timeframe strategies (rsi_mtf, rsi_mtf_pro)",
    )
    parser.add_argument(
        "--show-config",
        action="store_true",
        help="Print effective config (strategies.json + env) before running",
    )
    args = parser.parse_args()

    strat_cfg = load_strategy_config(args.strategy)
    strat_params = strat_cfg["params"]

    effective_config = {
        "csv": args.csv,
        "strategy_name": args.strategy,
        "strategy_params": strat_params,
        "order_contracts": int(strat_params.get("order_size_contracts", 1)),
        "stop_loss_pct": float(strat_params.get("stop_loss_pct", 0.02)),
        "take_profit_pct": float(strat_params.get("take_profit_pct", 0.03)),
        "risk_per_trade_pct": float(os.environ["RISK_PER_TRADE_PCT"]),
        "contract_value": float(os.environ["BACKTEST_CONTRACT_VALUE"]),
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

    strategy = build_strategy(args.strategy, strat_params)
    simulator = Simulator(
        initial_balance=float(os.environ["BACKTEST_INITIAL_BALANCE"]),
        taker_fee_rate=float(os.environ["BACKTEST_TAKER_FEE_RATE"]),
        spread_bps=float(os.environ["BACKTEST_SPREAD_BPS"]),
        slippage_bps=float(os.environ["BACKTEST_SLIPPAGE_BPS"]),
        tds_rate=float(os.environ["BACKTEST_TDS_RATE"]),
        tds_apply=os.environ["BACKTEST_TDS_APPLY"],
        gst_on_trading_fees_rate=float(os.environ["BACKTEST_GST_ON_FEES_RATE"]),
        contract_value=effective_config["contract_value"],
    )
    order_contracts = effective_config["order_contracts"]
    stop_loss_pct = effective_config["stop_loss_pct"]
    take_profit_pct = effective_config["take_profit_pct"]

    extra_candles = {}
    if args.strategy.strip().lower() in MULTI_TIMEFRAME_STRATEGIES:
        if not args.csv_15m:
            raise RuntimeError(f"Strategy '{args.strategy}' requires --csv-15m for the 15-minute candle data.")
        candles_15m = load_csv(args.csv_15m)
        if not candles_15m:
            raise RuntimeError(f"No candles loaded from {args.csv_15m}")
        extra_candles["candles_15m"] = candles_15m

    engine = BacktestEngine(
        strategy,
        simulator,
        order_contracts=order_contracts,
        stop_loss_pct=max(0.0, stop_loss_pct),
        take_profit_pct=max(0.0, take_profit_pct),
        risk_per_trade_pct=effective_config["risk_per_trade_pct"],
        contract_value=effective_config["contract_value"],
        extra_candles=extra_candles,
    )
    result = engine.run(candles)

    def _fmt_ts(ts):
        try:
            return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        except (ValueError, TypeError, OSError):
            return str(ts)

    final_price = candles[-1].close
    pnl = calculate_pnl(result, final_price)
    start_ts = _fmt_ts(candles[0].timestamp)
    end_ts = _fmt_ts(candles[-1].timestamp)

    initial_bal = float(getattr(result, "initial_balance", 0))
    final_bal = float(result.balance)
    position = float(result.position)
    equity = float(pnl)
    realized = float(getattr(result, "realized_pnl", 0))
    fees = float(getattr(result, "cumulative_trading_fees", 0))
    gst = float(getattr(result, "cumulative_gst_on_fees", 0))
    tds = float(getattr(result, "cumulative_tds", 0))
    net_pnl = equity - initial_bal
    net_pct = (net_pnl / initial_bal * 100) if initial_bal else 0

    executions = getattr(result, "executions", [])
    sl_hits = sum(1 for e in executions if str(e.get("reason", "")).startswith("STOP_LOSS"))
    tp_hits = sum(1 for e in executions if str(e.get("reason", "")).startswith("TAKE_PROFIT"))
    signal_trades = sum(1 for e in executions if str(e.get("reason", "")).startswith("SIGNAL"))

    print()
    print("=" * 60)
    print("  BACKTEST RESULTS")
    print("=" * 60)
    print()
    print("── Setup ──")
    print(f"  Data file        : {args.csv}")
    print(f"  Period           : {start_ts}  →  {end_ts}")
    print(f"  Total candles    : {len(candles)}")
    print(f"  Strategy         : {args.strategy}")
    print(f"  Strategy params  : {strat_params}")
    print()
    print("── Capital ──")
    print(f"  Starting capital : ${initial_bal:,.2f}")
    print(f"  Cash remaining   : ${final_bal:,.2f}")
    print(f"  Open position    : {position:+.4f} contracts")
    print(f"  Total equity     : ${equity:,.2f}")
    print(f"  Net P&L          : ${net_pnl:+,.2f}  ({net_pct:+.2f}%)")
    print()
    print("── Profit Breakdown ──")
    print(f"  Realized profit  : ${realized:+,.2f}  (closed trades only)")
    print(f"  Unrealized P&L   : ${(equity - final_bal - realized) if position != 0 else 0:+,.2f}  (open position)")
    print(f"  Trading fees     : -${fees:,.2f}")
    if gst > 0:
        print(f"  GST on fees      : -${gst:,.2f}")
    if tds > 0:
        print(f"  TDS (modeled)    : -${tds:,.2f}")
    print()
    print("── Trade Activity ──")
    print(f"  Total executions : {len(executions)}")
    print(f"  Signal entries   : {signal_trades}")
    print(f"  Stop-loss exits  : {sl_hits}")
    print(f"  Take-profit exits: {tp_hits}")
    if sl_hits + tp_hits > 0:
        win_rate = tp_hits / (sl_hits + tp_hits) * 100
        print(f"  Win rate (SL/TP) : {win_rate:.1f}%  ({tp_hits} wins / {sl_hits + tp_hits} decided)")

    tracker = TradeTracker.from_executions(executions, contract_value=effective_config.get("contract_value", 1.0))
    ts_summary = tracker.summary()
    if ts_summary["total_trades"] > 0:
        print()
        print("── Round Trips ──")
        print(f"  Completed trades : {ts_summary['total_trades']}")
        print(f"  Wins / Losses    : {ts_summary['wins']} / {ts_summary['losses']}")
        print(f"  Win rate         : {ts_summary['win_rate']:.1f}%")
        print(f"  Total P&L        : ${ts_summary['total_pnl']:+,.2f}")
        print(f"  Avg P&L per trade: ${ts_summary['avg_pnl']:+,.2f}")
    print("=" * 60)

    if executions:
        print()
        print("── Trade Log ──")
        print(
            "idx,timestamp,trade_id,reason,event_type,close_reason,risk_at_entry,"
            "stop_price,target_price,side,qty,mid,fill,cash_delta,position_after,"
            "equity_after,notional_exposure_after,realized_pnl_delta"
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
