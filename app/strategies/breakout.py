import uuid
from typing import Any, Dict, List, Optional

import pandas as pd

from app.models.domain import Bar, Side, Signal, SignalEvidence
from app.strategies.base import Strategy
from app.strategies.indicators import calculate_atr, calculate_volume_zscore


class BreakoutStrategy(Strategy):
    def __init__(self, strategy_id: str, parameters: Optional[Dict[str, Any]] = None):
        super().__init__(strategy_id, parameters)
        self.lookback = self.parameters.get("lookback", 20)
        self.volume_threshold = self.parameters.get("volume_threshold", 2.0)
        self.atr_multiplier = self.parameters.get("atr_multiplier", 1.5)

    def generate_signal(self, bars: List[Bar]) -> Signal:
        symbol = bars[-1].symbol if bars else "UNKNOWN"
        timestamp = bars[-1].timestamp if bars else pd.Timestamp.now()

        if len(bars) < self.lookback + 1:
            return Signal(
                signal_id=str(uuid.uuid4()),
                symbol=symbol,
                side=Side.HOLD,
                direction="neutral",
                timestamp=timestamp,
                strategy_id=self.strategy_id,
            )

        df = pd.DataFrame([b.model_dump() for b in bars])

        # Calculate features
        df["high_max"] = df["high"].shift(1).rolling(window=self.lookback).max()
        df["low_min"] = df["low"].shift(1).rolling(window=self.lookback).min()
        df["vol_zscore"] = calculate_volume_zscore(df, self.lookback)
        df["atr"] = calculate_atr(df, 14)

        last_row = df.iloc[-1]

        side = Side.HOLD
        direction = "neutral"
        conditions = []

        close = float(last_row["close"])
        high_max = float(last_row["high_max"])
        low_min = float(last_row["low_min"])
        vol_z = float(last_row["vol_zscore"])
        atr = float(last_row["atr"])

        if close > high_max and vol_z > self.volume_threshold:
            side = Side.BUY
            direction = "long"
            conditions.append("PRICE_BREAKOUT_HIGH")
            conditions.append("VOLUME_CONFIRMATION")
        elif close < low_min and vol_z > self.volume_threshold:
            side = Side.SELL
            direction = "short"
            conditions.append("PRICE_BREAKOUT_LOW")
            conditions.append("VOLUME_CONFIRMATION")

        evidence = SignalEvidence(
            features={
                "close": close,
                "high_max": high_max,
                "low_min": low_min,
                "vol_zscore": vol_z,
                "atr": atr,
            },
            conditions=conditions,
            reasoning=(
                f"Breakout Strategy: Price={close:.2f}, HighMax={high_max:.2f}, VolZ={vol_z:.2f}"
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
