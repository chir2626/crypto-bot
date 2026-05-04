#!/usr/bin/env python3
"""
Walk-forward parameter tuning.

Strategy params and grid ranges are loaded from config/strategies.json.
Only --strategy and --csv are required.
"""
from __future__ import annotations

import argparse
import itertools
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

from backtest.engine import BacktestEngine
from backtest.metrics import calculate_pnl
from config.settings import apply_env_defaults, load_strategy_config
from data.loader import load_csv
from execution.simulator import Simulator
from strategy.factory import build_strategy


def run_once(candles, strategy_name: str, params: dict) -> dict:
    strat = build_strategy(strategy_name, params)
    sim = Simulator(
        initial_balance=float(os.environ["BACKTEST_INITIAL_BALANCE"]),
        taker_fee_rate=float(os.environ["BACKTEST_TAKER_FEE_RATE"]),
        spread_bps=float(os.environ["BACKTEST_SPREAD_BPS"]),
        slippage_bps=float(os.environ["BACKTEST_SLIPPAGE_BPS"]),
        gst_on_trading_fees_rate=float(os.environ["BACKTEST_GST_ON_FEES_RATE"]),
        contract_value=float(os.environ.get("BACKTEST_CONTRACT_VALUE", "0.001")),
    )
    eng = BacktestEngine(
        strat,
        sim,
        order_contracts=int(params.get("order_size_contracts", 1)),
        stop_loss_pct=float(params.get("stop_loss_pct", 0.02)),
        take_profit_pct=float(params.get("take_profit_pct", 0.03)),
        risk_per_trade_pct=float(os.environ["RISK_PER_TRADE_PCT"]),
        contract_value=float(os.environ.get("BACKTEST_CONTRACT_VALUE", "0.001")),
    )
    res = eng.run(candles)
    equity = float(calculate_pnl(res, candles[-1].close))
    return {
        "equity": equity,
        "realized": float(getattr(res, "realized_pnl", 0.0)),
        "trades": len(getattr(res, "executions", [])),
        "fees": float(getattr(res, "cumulative_trading_fees", 0.0)),
    }


def build_grid(strategy_name: str, grid_cfg: dict, shared_params: dict) -> list[dict]:
    """Expand grid ranges from strategies.json into a list of param dicts."""
    name = strategy_name.strip().lower()

    sl_list = grid_cfg.get("sl", [shared_params.get("stop_loss_pct", 0.02)])
    tp_list = grid_cfg.get("tp", [shared_params.get("take_profit_pct", 0.03)])
    qty_list = grid_cfg.get("qty", [shared_params.get("order_size_contracts", 1)])

    results = []

    if name == "ma":
        shorts = grid_cfg.get("ma_short", [5])
        longs = grid_cfg.get("ma_long", [20])
        for s, l, sl, tp, q in itertools.product(shorts, longs, sl_list, tp_list, qty_list):
            if s >= l:
                continue
            results.append({
                "ma_short": s, "ma_long": l,
                "stop_loss_pct": sl, "take_profit_pct": tp, "order_size_contracts": q,
            })
    elif name == "rsi":
        rsi_ps = grid_cfg.get("rsi_period", [14])
        ema_ps = grid_cfg.get("rsi_ema_period", [50])
        buy_ths = grid_cfg.get("rsi_buy_threshold", [45])
        sell_ths = grid_cfg.get("rsi_sell_threshold", [55])
        cooldowns = grid_cfg.get("rsi_cooldown", [1])
        for rp, ep, bt, st, cd, sl, tp, q in itertools.product(
            rsi_ps, ema_ps, buy_ths, sell_ths, cooldowns, sl_list, tp_list, qty_list
        ):
            if bt >= st:
                continue
            results.append({
                "rsi_period": rp, "rsi_ema_period": ep,
                "rsi_buy_threshold": bt, "rsi_sell_threshold": st, "rsi_cooldown": cd,
                "stop_loss_pct": sl, "take_profit_pct": tp, "order_size_contracts": q,
            })
    else:
        raise ValueError(f"Unsupported strategy={name!r}.")

    return results


def label(strategy_name: str, p: dict) -> str:
    name = strategy_name.strip().lower()
    if name == "ma":
        return f"ma_short={p['ma_short']}|ma_long={p['ma_long']}|sl={p['stop_loss_pct']}|tp={p['take_profit_pct']}|qty={p['order_size_contracts']}"
    return (
        f"rsi_p={p['rsi_period']}|ema={p['rsi_ema_period']}|buy={p['rsi_buy_threshold']}"
        f"|sell={p['rsi_sell_threshold']}|cd={p['rsi_cooldown']}"
        f"|sl={p['stop_loss_pct']}|tp={p['take_profit_pct']}|qty={p['order_size_contracts']}"
    )


def main() -> None:
    load_dotenv()
    apply_env_defaults()

    ap = argparse.ArgumentParser(description="Walk-forward parameter tuning (reads config/strategies.json).")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--strategy", default=os.environ["STRATEGY_NAME"], help="ma or rsi")
    ap.add_argument("--train-bars", type=int, default=24 * 14)
    ap.add_argument("--test-bars", type=int, default=24 * 7)
    ap.add_argument("--step-bars", type=int, default=24 * 7)
    args = ap.parse_args()

    candles = load_csv(args.csv)
    if len(candles) < args.train_bars + args.test_bars + 5:
        raise RuntimeError("Not enough candles for requested train/test windows.")

    strat_cfg = load_strategy_config(args.strategy)
    grid = build_grid(args.strategy, strat_cfg["grid"], strat_cfg["params"])

    if not grid:
        raise RuntimeError("Parameter grid is empty.")

    print(f"Strategy: {args.strategy} | Grid size: {len(grid)} combos")
    print("win,train_start,train_end,test_start,test_end,best_params,train_equity,test_equity,test_trades")

    start = 0
    win = 0
    oos_equities: list[float] = []
    while start + args.train_bars + args.test_bars <= len(candles):
        train = candles[start : start + args.train_bars]
        test = candles[start + args.train_bars : start + args.train_bars + args.test_bars]

        best_p = None
        best_train_eq = -1e18
        for p in grid:
            m = run_once(train, args.strategy, p)
            if m["equity"] > best_train_eq:
                best_train_eq = m["equity"]
                best_p = p
        assert best_p is not None

        test_m = run_once(test, args.strategy, best_p)
        oos_equities.append(test_m["equity"])

        print(
            f"{win},{train[0].timestamp},{train[-1].timestamp},"
            f"{test[0].timestamp},{test[-1].timestamp},"
            f"{label(args.strategy, best_p)},"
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
