#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.engine import BacktestEngine
from backtest.metrics import calculate_pnl
from data.loader import load_csv
from execution.simulator import Simulator
from strategy.moving_average import MovingAverageStrategy


@dataclass
class Params:
    short: int
    long: int
    sl: float
    tp: float
    qty: int


def run_once(candles, p: Params) -> dict:
    strat = MovingAverageStrategy(short_window=p.short, long_window=p.long)
    sim = Simulator(
        taker_fee_rate=0.0005,
        spread_bps=4.0,
        slippage_bps=2.0,
        gst_on_trading_fees_rate=0.0,
    )
    eng = BacktestEngine(
        strat,
        sim,
        order_contracts=p.qty,
        stop_loss_pct=p.sl,
        take_profit_pct=p.tp,
    )
    res = eng.run(candles)
    equity = float(calculate_pnl(res, candles[-1].close))
    return {
        "equity": equity,
        "realized": float(getattr(res, "realized_pnl", 0.0)),
        "trades": len(getattr(res, "executions", [])),
        "fees": float(getattr(res, "cumulative_trading_fees", 0.0)),
    }


def parse_int_list(s: str) -> list[int]:
    return [int(x.strip()) for x in s.split(",") if x.strip()]


def parse_float_list(s: str) -> list[float]:
    return [float(x.strip()) for x in s.split(",") if x.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description="Walk-forward MA parameter tuning and OOS evaluation.")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--train-bars", type=int, default=24 * 14, help="In-sample bars per window")
    ap.add_argument("--test-bars", type=int, default=24 * 7, help="Out-of-sample bars per window")
    ap.add_argument("--step-bars", type=int, default=24 * 7, help="Window step")
    ap.add_argument("--short-list", default="5,8,10,12")
    ap.add_argument("--long-list", default="20,30,40,50")
    ap.add_argument("--sl-list", default="0.01,0.02,0.03")
    ap.add_argument("--tp-list", default="0.02,0.03,0.05")
    ap.add_argument("--qty-list", default="1,2,5")
    args = ap.parse_args()

    candles = load_csv(args.csv)
    if len(candles) < args.train_bars + args.test_bars + 5:
        raise RuntimeError("Not enough candles for requested train/test windows.")

    shorts = parse_int_list(args.short_list)
    longs = parse_int_list(args.long_list)
    sls = parse_float_list(args.sl_list)
    tps = parse_float_list(args.tp_list)
    qtys = parse_int_list(args.qty_list)

    grid: list[Params] = []
    for s in shorts:
        for l in longs:
            if s >= l:
                continue
            for sl in sls:
                for tp in tps:
                    for q in qtys:
                        grid.append(Params(s, l, sl, tp, q))
    if not grid:
        raise RuntimeError("Parameter grid is empty.")

    start = 0
    win = 0
    oos_equities: list[float] = []
    print("win,train_start,train_end,test_start,test_end,best_params,train_equity,test_equity,test_trades")
    while start + args.train_bars + args.test_bars <= len(candles):
        train = candles[start : start + args.train_bars]
        test = candles[start + args.train_bars : start + args.train_bars + args.test_bars]

        best_p = None
        best_train_eq = -1e18
        for p in grid:
            m = run_once(train, p)
            if m["equity"] > best_train_eq:
                best_train_eq = m["equity"]
                best_p = p
        assert best_p is not None

        test_m = run_once(test, best_p)
        oos_equities.append(test_m["equity"])

        print(
            f"{win},{train[0].timestamp},{train[-1].timestamp},"
            f"{test[0].timestamp},{test[-1].timestamp},"
            f"short={best_p.short}|long={best_p.long}|sl={best_p.sl}|tp={best_p.tp}|qty={best_p.qty},"
            f"{best_train_eq:.2f},{test_m['equity']:.2f},{test_m['trades']}"
        )

        start += args.step_bars
        win += 1

    if oos_equities:
        avg = sum(oos_equities) / len(oos_equities)
        print("")
        print(f"windows={len(oos_equities)}")
        print(f"oos_equity_avg={avg:.2f}")
        print(f"oos_equity_min={min(oos_equities):.2f}")
        print(f"oos_equity_max={max(oos_equities):.2f}")


if __name__ == "__main__":
    main()
