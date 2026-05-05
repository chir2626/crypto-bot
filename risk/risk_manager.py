class RiskManager:

    def __init__(self, max_position_size=0.1):
        self.max_position_size = max_position_size

    def get_position_size(self, balance, price):
        return (balance * self.max_position_size) / price

    def get_contract_size_by_risk(
        self,
        *,
        balance: float,
        entry_price: float,
        stop_price: float,
        contract_value: float,
    ) -> float:
        """
        Risk-based contract sizing.

        risk_amount = balance * max_position_size
        loss_per_contract ≈ abs(entry - stop) * contract_value
        contracts = risk_amount / loss_per_contract
        """
        balance = float(balance)
        entry_price = float(entry_price)
        stop_price = float(stop_price)
        contract_value = max(float(contract_value), 1e-12)
        stop_distance = abs(entry_price - stop_price)
        if balance <= 0 or stop_distance <= 0:
            return 0.0
        risk_amount = balance * float(self.max_position_size)
        loss_per_contract = stop_distance * contract_value
        if loss_per_contract <= 0:
            return 0.0
        return risk_amount / loss_per_contract

    def evaluate_trade(
        self,
        *,
        signal: str,
        has_position: bool,
        balance: float,
        price: float,
        stop_loss_pct: float,
        take_profit_pct: float,
        contract_value: float = 1.0,
        max_contracts: int = 1,
    ) -> dict:
        """
        All-in-one trade decision: checks signal, position guard, sizing, SL/TP.

        Returns dict with 'approved' bool and, if approved: side, size, sl, tp.
        """
        if signal == "HOLD" or has_position:
            return {"approved": False}

        if stop_loss_pct <= 0:
            return {"approved": False}

        stop_distance = price * stop_loss_pct
        if signal == "BUY":
            sl = price - stop_distance
            tp = price + price * take_profit_pct if take_profit_pct > 0 else None
            side = "LONG"
        else:
            sl = price + stop_distance
            tp = price - price * take_profit_pct if take_profit_pct > 0 else None
            side = "SHORT"

        qty = self.get_contract_size_by_risk(
            balance=balance,
            entry_price=price,
            stop_price=sl,
            contract_value=contract_value,
        )
        qty = min(int(qty), max_contracts)
        if qty <= 0:
            return {"approved": False}

        return {
            "approved": True,
            "side": side,
            "size": float(qty),
            "sl": sl,
            "tp": tp,
        }
