from execution.simulator import Simulator
from backtest.engine import BacktestEngine


class _SigStrategy:
    """ deterministic signals for edge-trigger testing """

    def __init__(self, signals: list[str]) -> None:
        self._signals = signals

    def generate_signal(self, index, data):
        return self._signals[index]


def test_backtest_only_trades_on_edges_not_every_buy_bar() -> None:
    # HOLD, then BUY for two bars, then SELL
    sigs = ["HOLD", "BUY", "BUY", "SELL", "HOLD"]
    prices = [100.0, 100.0, 101.0, 102.0, 103.0]
    strat = _SigStrategy(sigs)

    class _FakeCandle:
        def __init__(self, c: float):
            self.close = c

    candles = [_FakeCandle(p) for p in prices]
    sim = Simulator(tds_rate=0.0, spread_bps=0.0, slippage_bps=0.0, taker_fee_rate=0.0)
    engine = BacktestEngine(strat, sim, order_contracts=1)
    engine.run(candles)

    # BUY entry, then SELL edge closes long and opens short
    assert len(sim.trades) == 3
    assert sim.trades[0].side == "BUY"
    assert sim.trades[1].side == "SELL"
    assert sim.trades[2].side == "SELL"
    assert sim.position < 0


def test_buy_signal_closes_short_then_opens_long() -> None:
    sigs = ["SELL", "HOLD", "BUY"]
    prices = [100.0, 100.0, 100.0]
    strat = _SigStrategy(sigs)

    class _FakeCandle:
        def __init__(self, c: float):
            self.close = c

    candles = [_FakeCandle(p) for p in prices]
    sim = Simulator(tds_rate=0.0, spread_bps=0.0, slippage_bps=0.0, taker_fee_rate=0.0)
    engine = BacktestEngine(strat, sim, order_contracts=1)
    engine.run(candles)

    # SELL entry -> BUY to close short -> BUY to open long
    assert [t.side for t in sim.trades] == ["SELL", "BUY", "BUY"]
    assert sim.position == 1.0


def test_order_contracts_applies_to_entry_size() -> None:
    sigs = ["BUY", "HOLD", "SELL"]
    prices = [100.0, 100.0, 100.0]
    strat = _SigStrategy(sigs)

    class _FakeCandle:
        def __init__(self, c: float):
            self.close = c

    candles = [_FakeCandle(p) for p in prices]
    sim = Simulator(tds_rate=0.0, spread_bps=0.0, slippage_bps=0.0, taker_fee_rate=0.0)
    engine = BacktestEngine(strat, sim, order_contracts=2)
    engine.run(candles)
    # BUY 2, SELL 2 to close, SELL 2 to open short
    assert sim.trades[0].quantity == 2.0
    assert sim.trades[-1].quantity == 2.0
    assert sim.position == -2.0


def test_stop_loss_closes_long_position() -> None:
    # Enter long, then hold signal while price drops beyond stop.
    sigs = ["BUY", "BUY", "BUY", "BUY"]
    prices = [100.0, 99.0, 98.0, 97.0]
    strat = _SigStrategy(sigs)

    class _FakeCandle:
        def __init__(self, c: float):
            self.close = c

    candles = [_FakeCandle(p) for p in prices]
    sim = Simulator(tds_rate=0.0, spread_bps=0.0, slippage_bps=0.0, taker_fee_rate=0.0)
    engine = BacktestEngine(strat, sim, order_contracts=1, stop_loss_pct=0.01)
    engine.run(candles)

    # Buy then stop-loss sell
    assert len(sim.trades) == 2
    assert sim.trades[0].side == "BUY"
    assert sim.trades[1].side == "SELL"
    assert sim.position == 0.0


def test_stop_loss_closes_short_position() -> None:
    sigs = ["SELL", "SELL", "SELL"]
    prices = [100.0, 101.0, 102.0]
    strat = _SigStrategy(sigs)

    class _FakeCandle:
        def __init__(self, c: float):
            self.close = c

    candles = [_FakeCandle(p) for p in prices]
    sim = Simulator(tds_rate=0.0, spread_bps=0.0, slippage_bps=0.0, taker_fee_rate=0.0)
    engine = BacktestEngine(strat, sim, order_contracts=1, stop_loss_pct=0.01)
    engine.run(candles)

    assert len(sim.trades) == 2
    assert sim.trades[0].side == "SELL"
    assert sim.trades[1].side == "BUY"
    assert sim.position == 0.0


def test_take_profit_closes_long_position() -> None:
    sigs = ["BUY", "BUY", "BUY"]
    prices = [100.0, 101.0, 102.0]
    strat = _SigStrategy(sigs)

    class _FakeCandle:
        def __init__(self, c: float):
            self.close = c

    candles = [_FakeCandle(p) for p in prices]
    sim = Simulator(tds_rate=0.0, spread_bps=0.0, slippage_bps=0.0, taker_fee_rate=0.0)
    engine = BacktestEngine(strat, sim, order_contracts=1, take_profit_pct=0.01)
    engine.run(candles)

    assert len(sim.trades) == 2
    assert sim.trades[0].side == "BUY"
    assert sim.trades[1].side == "SELL"
    assert sim.position == 0.0
