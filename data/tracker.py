class Trade:
    __slots__ = ("side", "entry", "exit", "size", "pnl", "reason")

    def __init__(self, side: str, entry: float, exit: float, size: float, pnl: float, reason: str = ""):
        self.side = side
        self.entry = entry
        self.exit = exit
        self.size = size
        self.pnl = pnl
        self.reason = reason


class TradeTracker:
    """Collects closed trades and produces summary stats."""

    def __init__(self):
        self.trades: list[Trade] = []

    def log_trade(self, trade: Trade) -> None:
        self.trades.append(trade)

    @classmethod
    def from_executions(cls, executions: list[dict], contract_value: float = 1.0) -> "TradeTracker":
        """Build a TradeTracker from the Simulator's execution log."""
        tracker = cls()
        open_entry: dict | None = None

        for ex in executions:
            reason = str(ex.get("reason", ""))
            if reason.startswith("SIGNAL_OPEN"):
                open_entry = ex
            elif open_entry and (
                reason.startswith("STOP_LOSS")
                or reason.startswith("TAKE_PROFIT")
                or reason.startswith("SIGNAL_CLOSE")
            ):
                entry_fill = open_entry.get("fill", 0)
                exit_fill = ex.get("fill", 0)
                size = open_entry.get("qty", 0)
                entry_side = open_entry.get("side", "")

                if entry_side == "BUY":
                    pnl = (exit_fill - entry_fill) * size * contract_value
                else:
                    pnl = (entry_fill - exit_fill) * size * contract_value

                close_reason = ex.get("close_reason", "")
                tracker.log_trade(Trade(
                    side="LONG" if entry_side == "BUY" else "SHORT",
                    entry=entry_fill,
                    exit=exit_fill,
                    size=size,
                    pnl=pnl,
                    reason=close_reason,
                ))
                open_entry = None

        return tracker

    def summary(self) -> dict:
        total = len(self.trades)
        if total == 0:
            return {"total_trades": 0, "wins": 0, "losses": 0,
                    "win_rate": 0.0, "total_pnl": 0.0, "avg_pnl": 0.0}

        wins = sum(1 for t in self.trades if t.pnl > 0)
        total_pnl = sum(t.pnl for t in self.trades)

        return {
            "total_trades": total,
            "wins": wins,
            "losses": total - wins,
            "win_rate": (wins / total * 100),
            "total_pnl": total_pnl,
            "avg_pnl": total_pnl / total,
        }
