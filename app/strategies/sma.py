import uuid
from typing import Any, Dict, List, Optional

import pandas as pd

from app.models.domain import Bar, Side, Signal, SignalEvidence
from app.strategies.base import Strategy


class SMAStrategy(Strategy):
    def __init__(self, strategy_id: str, parameters: Optional[Dict[str, Any]] = None):
        super().__init__(strategy_id, parameters)
        self.fast_window = self.parameters.get("fast_window", 10)
        self.slow_window = self.parameters.get("slow_window", 20)

    def generate_signal(self, bars: List[Bar]) -> Signal:
        symbol = bars[-1].symbol if bars else "UNKNOWN"
        timestamp = bars[-1].timestamp if bars else pd.Timestamp.now()

        if len(bars) < self.slow_window + 1:
            return Signal(
                signal_id=str(uuid.uuid4()),
                symbol=symbol,
                side=Side.HOLD,
                direction="neutral",
                timestamp=timestamp,
                strategy_id=self.strategy_id,
            )

        df = pd.DataFrame([b.model_dump() for b in bars])
        df["fast_ma"] = df["close"].rolling(window=self.fast_window).mean()
        df["slow_ma"] = df["close"].rolling(window=self.slow_window).mean()

        last_row = df.iloc[-1]
        prev_row = df.iloc[-2]

        side = Side.HOLD
        direction = "neutral"
        conditions = []

        fast_ma = float(last_row["fast_ma"])
        slow_ma = float(last_row["slow_ma"])
        prev_fast = float(prev_row["fast_ma"])
        prev_slow = float(prev_row["slow_ma"])

        if prev_fast <= prev_slow and fast_ma > slow_ma:
            side = Side.BUY
            direction = "long"
            conditions.append("FAST_MA_CROSS_ABOVE_SLOW_MA")
        elif prev_fast >= prev_slow and fast_ma < slow_ma:
            side = Side.SELL
            direction = "short"
            conditions.append("FAST_MA_CROSS_BELOW_SLOW_MA")

        evidence = SignalEvidence(
            features={"fast_ma": fast_ma, "slow_ma": slow_ma, "close": float(last_row["close"])},
            conditions=conditions,
            reasoning=(
                f"SMA Crossover: Fast({self.fast_window})={fast_ma:.2f}, "
                f"Slow({self.slow_window})={slow_ma:.2f}"
            ),
        )

        return Signal(
            signal_id=str(uuid.uuid4()),
            symbol=symbol,
            side=side,
            direction=direction,
            timestamp=last_row["timestamp"],
            strategy_id=self.strategy_id,
            evidence=evidence,
        )
