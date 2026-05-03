from risk.risk_manager import RiskManager


def test_contract_size_by_risk_basic() -> None:
    rm = RiskManager(max_position_size=0.01)  # 1% risk
    # balance=10,000 => risk=100
    # stop distance=1000, contract_value=0.001 => loss/contract=1
    # contracts=100
    qty = rm.get_contract_size_by_risk(
        balance=10_000,
        entry_price=100_000,
        stop_price=99_000,
        contract_value=0.001,
    )
    assert abs(qty - 100.0) < 1e-9


def test_contract_size_by_risk_zero_distance() -> None:
    rm = RiskManager(max_position_size=0.01)
    qty = rm.get_contract_size_by_risk(
        balance=10_000,
        entry_price=100_000,
        stop_price=100_000,
        contract_value=0.001,
    )
    assert qty == 0.0
