from execution.order import Order
from execution.simulator import Simulator


def test_buy_applies_fees_spread_tds() -> None:
    sim = Simulator(
        initial_balance=100_000,
        taker_fee_rate=0.001,
        spread_bps=0,
        slippage_bps=0,
        tds_rate=0.01,
        tds_apply="each_leg",
    )
    sim.execute(Order("BUY", 100.0, 1.0))
    assert sim.position == 1.0
    # notional 100 + fee 0.1 + tds 1 = 101.1
    assert abs(sim.balance - (100_000 - 101.1)) < 1e-6
    assert abs(sim.cumulative_trading_fees - 0.1) < 1e-9
    assert abs(sim.cumulative_tds - 1.0) < 1e-9


def test_spread_worsens_buy_fill() -> None:
    sim = Simulator(
        initial_balance=100_000,
        taker_fee_rate=0.0,
        spread_bps=100.0,
        slippage_bps=0.0,
        tds_rate=0.0,
    )
    sim.execute(Order("BUY", 100.0, 1.0))
    # half-spread 50 bps -> fill 100 * 1.005 = 100.5
    assert abs(sim.balance - (100_000 - 100.5)) < 1e-6


def test_tds_sell_only() -> None:
    sim = Simulator(
        initial_balance=100_000,
        taker_fee_rate=0.0,
        spread_bps=0,
        slippage_bps=0,
        tds_rate=0.01,
        tds_apply="sell_only",
    )
    sim.execute(Order("BUY", 100.0, 1.0))
    assert sim.cumulative_tds == 0.0
    sim.execute(Order("SELL", 100.0, 1.0))
    assert abs(sim.cumulative_tds - 1.0) < 1e-9
