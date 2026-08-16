from typing import Any, Dict, List, Optional

import pandas as pd

from app.models.domain import Bar, Side, Signal
from app.strategies.base import Strategy


class SMAStrategy(Strategy):
    def __init__(self, strategy_id: str, parameters: Optional[Dict[str, Any]] = None):
        super().__init__(strategy_id, parameters)
        self.fast_window = self.parameters.get("fast_window", 10)
        self.slow_window = self.parameters.get("slow_window", 20)

    def generate_signal(self, bars: List[Bar]) -> Signal:
        if len(bars) < self.slow_window + 1:
            return Signal(
                symbol=bars[-1].symbol if bars else "UNKNOWN",
                side=Side.HOLD,
                timestamp=bars[-1].timestamp if bars else pd.Timestamp.now(),
            )

        df = pd.DataFrame([b.model_dump() for b in bars])
        df["fast_ma"] = df["close"].rolling(window=self.fast_window).mean()
        df["slow_ma"] = df["close"].rolling(window=self.slow_window).mean()

        last_row = df.iloc[-1]
        prev_row = df.iloc[-2]

        side = Side.HOLD
        if prev_row["fast_ma"] <= prev_row["slow_ma"] and last_row["fast_ma"] > last_row["slow_ma"]:
            side = Side.BUY
        elif (
            prev_row["fast_ma"] >= prev_row["slow_ma"] and last_row["fast_ma"] < last_row["slow_ma"]
        ):
            side = Side.SELL

        return Signal(
            symbol=last_row["symbol"],
            side=side,
            price=last_row["close"],
            timestamp=last_row["timestamp"],
        )
