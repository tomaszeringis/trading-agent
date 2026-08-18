import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session

from app.agents.model_gateway import AIAnalysisRequest, ModelGateway
from app.core.config import settings
from app.data.provider import MarketDataProvider
from app.db.models import DBRadarEvent, DBRadarScan
from app.models.domain import RadarSnapshot, Side
from app.services.shadow import ShadowService
from app.strategies import indicators

logger = logging.getLogger(__name__)


class RadarService:
    def __init__(self, data_provider: MarketDataProvider):
        self.data_provider = data_provider
        self.model_gateway = ModelGateway()
        self.shadow = ShadowService(data_provider)

    def get_watchlist(self) -> List[str]:
        symbols = settings.RADAR_SYMBOLS
        # Parse and normalize: uppercase, trim, remove duplicates, sorted
        normalized = sorted(list(set([s.strip().upper() for s in symbols if s.strip()])))
        return normalized

    async def scan_watchlist(self, db: Session) -> Dict[str, Any]:
        symbols = self.get_watchlist()
        scan_id = str(uuid.uuid4())

        db_scan = DBRadarScan(
            id=scan_id, started_at=datetime.now(timezone.utc), symbols_scanned=len(symbols)
        )
        db.add(db_scan)
        db.commit()

        results = {}
        events_generated = 0
        errors = {}

        snapshots = []

        for symbol in symbols:
            try:
                snapshot = await self.scan_symbol(symbol, db)
                if snapshot:
                    snapshots.append(snapshot)
                    events_generated += snapshot.signal_count
                    results[symbol] = "SUCCESS"
                else:
                    results[symbol] = "NO_DATA"
            except Exception as e:
                logger.exception(f"Error scanning {symbol}: {e}")
                errors[symbol] = str(e)
                results[symbol] = "ERROR"

        db_scan.finished_at = datetime.now(timezone.utc)
        db_scan.signals_generated = events_generated
        db_scan.errors = errors
        db.commit()

        return {
            "scan_id": scan_id,
            "results": results,
            "snapshots": snapshots,
            "events_generated": events_generated,
            "errors": errors,
        }

    async def scan_symbol(self, symbol: str, db: Session) -> Optional[RadarSnapshot]:
        lookback = settings.RADAR_LOOKBACK_BARS
        timeframe = settings.RADAR_TIMEFRAME

        end = datetime.now(timezone.utc)
        # Fetch enough bars. For 5Min, 200 bars is roughly 17 hours of trading.
        # Fetching 7 days should be plenty even with weekends.
        start = end - timedelta(days=7)

        bars = self.data_provider.get_bars(symbol, start, end, timeframe)
        if not bars:
            return None

        # Limit to lookback bars
        if len(bars) > lookback:
            bars = bars[-lookback:]

        if len(bars) < 20:
            return None

        df = pd.DataFrame([b.model_dump() for b in bars])

        # Calculate features
        df["sma_fast"] = indicators.calculate_sma(df, 20)
        df["sma_slow"] = indicators.calculate_sma(df, 50)
        df["rsi"] = indicators.calculate_rsi(df, 14)
        df["atr"] = indicators.calculate_atr(df, 14)
        bb = indicators.calculate_bollinger_bands(df, 20)
        df["bb_upper"] = bb["upper"]
        df["bb_lower"] = bb["lower"]
        df["bb_middle"] = bb["middle"]
        df["vwap"] = indicators.calculate_vwap(df)
        df["vol_zscore"] = indicators.calculate_volume_zscore(df, 20)
        df["rolling_high"] = indicators.calculate_rolling_high(df, 20)
        df["rolling_low"] = indicators.calculate_rolling_low(df, 20)

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        triggered_signals = self._evaluate_rules(symbol, df)

        # Apply Cooldown and persist
        valid_signals = []
        for sig in triggered_signals:
            if not self._is_in_cooldown(db, symbol, sig["signal_type"]):
                # Optional AI Analysis
                ai_analysis = await self._run_ai_analysis(db, symbol, sig)
                if ai_analysis:
                    sig["ai_analysis"] = ai_analysis

                valid_signals.append(sig)
                self._persist_event(db, sig)
                # Shadow Trading
                if settings.SHADOW_TRADING_ENABLED:
                    await self.shadow.create_shadow_trade(sig["event_id"], db)

        # Create Snapshot
        last_bar = bars[-1]
        snapshot = RadarSnapshot(
            symbol=symbol,
            timestamp=last_bar.timestamp,
            last_price=last_bar.close,
            volume=last_bar.volume,
            change_pct=Decimal(
                str(((float(latest["close"]) - float(prev["close"])) / float(prev["close"])) * 100)
            ),
            sma_fast=Decimal(str(latest["sma_fast"])) if not pd.isna(latest["sma_fast"]) else None,
            sma_slow=Decimal(str(latest["sma_slow"])) if not pd.isna(latest["sma_slow"]) else None,
            rsi=Decimal(str(latest["rsi"])) if not pd.isna(latest["rsi"]) else None,
            atr=Decimal(str(latest["atr"])) if not pd.isna(latest["atr"]) else None,
            vwap=Decimal(str(latest["vwap"])) if not pd.isna(latest["vwap"]) else None,
            bollinger_upper=Decimal(str(latest["bb_upper"]))
            if not pd.isna(latest["bb_upper"])
            else None,
            bollinger_lower=Decimal(str(latest["bb_lower"]))
            if not pd.isna(latest["bb_lower"])
            else None,
            signal_count=len(valid_signals),
            strongest_signal=valid_signals[0]["signal_type"] if valid_signals else None,
            provider=last_bar.provider or "unknown",
            feed=last_bar.feed,
            data_age_seconds=(datetime.now(timezone.utc) - last_bar.timestamp).total_seconds(),
        )

        return snapshot

    def _evaluate_rules(self, symbol: str, df: pd.DataFrame) -> List[Dict[str, Any]]:
        latest = df.iloc[-1]
        prev = df.iloc[-2]

        signals = []

        # Helper to safely compare
        def is_valid(val):
            return not pd.isna(val)

        # 1. Trend
        if is_valid(latest["sma_fast"]) and is_valid(latest["sma_slow"]):
            if latest["sma_fast"] > latest["sma_slow"]:
                if prev["sma_fast"] <= prev["sma_slow"]:
                    signals.append(
                        self._create_signal_dict(
                            symbol,
                            "bullish_ma_cross",
                            Side.BUY,
                            60,
                            latest,
                            ["sma_fast_crossed_above_sma_slow"],
                        )
                    )
                elif latest["close"] > latest["sma_fast"]:
                    signals.append(
                        self._create_signal_dict(
                            symbol,
                            "bullish_ma_alignment",
                            Side.BUY,
                            40,
                            latest,
                            ["price_above_fast_ma", "fast_ma_above_slow_ma"],
                        )
                    )

            elif latest["sma_fast"] < latest["sma_slow"]:
                if prev["sma_fast"] >= prev["sma_slow"]:
                    signals.append(
                        self._create_signal_dict(
                            symbol,
                            "bearish_ma_cross",
                            Side.SELL,
                            60,
                            latest,
                            ["sma_fast_crossed_below_sma_slow"],
                        )
                    )
                elif latest["close"] < latest["sma_fast"]:
                    signals.append(
                        self._create_signal_dict(
                            symbol,
                            "bearish_ma_alignment",
                            Side.SELL,
                            40,
                            latest,
                            ["price_below_fast_ma", "fast_ma_below_slow_ma"],
                        )
                    )

        # 2. Breakout
        if is_valid(prev["rolling_high"]) and latest["close"] > prev["rolling_high"]:
            signals.append(
                self._create_signal_dict(
                    symbol, "bullish_breakout", Side.BUY, 70, latest, ["close_above_20_bar_high"]
                )
            )
        elif is_valid(prev["rolling_low"]) and latest["close"] < prev["rolling_low"]:
            signals.append(
                self._create_signal_dict(
                    symbol, "bearish_breakdown", Side.SELL, 70, latest, ["close_below_20_bar_low"]
                )
            )

        # 3. Momentum
        if is_valid(latest["rsi"]):
            if latest["rsi"] < 30:
                signals.append(
                    self._create_signal_dict(
                        symbol, "rsi_oversold", Side.BUY, 50, latest, ["rsi_below_30"]
                    )
                )
            elif latest["rsi"] > 70:
                signals.append(
                    self._create_signal_dict(
                        symbol, "rsi_overbought", Side.SELL, 50, latest, ["rsi_above_70"]
                    )
                )

        # 4. Mean Reversion
        if is_valid(latest["bb_lower"]) and latest["close"] < latest["bb_lower"]:
            signals.append(
                self._create_signal_dict(
                    symbol, "below_lower_bollinger", Side.BUY, 55, latest, ["price_below_lower_bb"]
                )
            )
        elif is_valid(latest["bb_upper"]) and latest["close"] > latest["bb_upper"]:
            signals.append(
                self._create_signal_dict(
                    symbol, "above_upper_bollinger", Side.SELL, 55, latest, ["price_above_upper_bb"]
                )
            )

        # 5. Volume
        if is_valid(latest["vol_zscore"]) and latest["vol_zscore"] > 2.0:
            signals.append(
                self._create_signal_dict(
                    symbol, "unusual_volume", Side.HOLD, 45, latest, ["volume_zscore_above_2"]
                )
            )

        # 6. VWAP
        if is_valid(latest["vwap"]) and is_valid(prev["vwap"]):
            if latest["close"] > latest["vwap"] and prev["close"] <= prev["vwap"]:
                signals.append(
                    self._create_signal_dict(
                        symbol, "reclaim_vwap", Side.BUY, 65, latest, ["price_crossed_above_vwap"]
                    )
                )
            elif latest["close"] < latest["vwap"] and prev["close"] >= prev["vwap"]:
                signals.append(
                    self._create_signal_dict(
                        symbol, "lose_vwap", Side.SELL, 65, latest, ["price_crossed_below_vwap"]
                    )
                )

        return signals

    def _create_signal_dict(
        self,
        symbol: str,
        signal_type: str,
        direction: Side,
        base_severity: float,
        row: pd.Series,
        conditions: List[str],
    ) -> Dict[str, Any]:
        severity = base_severity
        if row.get("vol_zscore", 0) > 1.5:
            severity += 10

        features = {
            "close": float(row["close"]),
            "sma_fast": float(row["sma_fast"]) if not pd.isna(row["sma_fast"]) else None,
            "sma_slow": float(row["sma_slow"]) if not pd.isna(row["sma_slow"]) else None,
            "rsi": float(row["rsi"]) if not pd.isna(row["rsi"]) else None,
            "vwap": float(row["vwap"]) if not pd.isna(row["vwap"]) else None,
            "vol_zscore": float(row["vol_zscore"]) if not pd.isna(row["vol_zscore"]) else None,
            "bb_upper": float(row["bb_upper"]) if not pd.isna(row["bb_upper"]) else None,
            "bb_lower": float(row["bb_lower"]) if not pd.isna(row["bb_lower"]) else None,
        }

        return {
            "event_id": str(uuid.uuid4()),
            "symbol": symbol,
            "signal_type": signal_type,
            "direction": direction,
            "severity": min(100, severity),
            "event_time": row["timestamp"],
            "expires_at": row["timestamp"]
            + timedelta(seconds=settings.RADAR_SIGNAL_COOLDOWN_SECONDS),
            "features": features,
            "conditions": conditions,
            "provider": row.get("provider") or "unknown",
            "feed": row.get("feed"),
            "strategy_id": f"radar.{signal_type}",
        }

    def _is_in_cooldown(self, db: Session, symbol: str, signal_type: str) -> bool:
        cooldown = settings.RADAR_SIGNAL_COOLDOWN_SECONDS
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=cooldown)

        query = select(DBRadarEvent).where(
            and_(
                DBRadarEvent.symbol == symbol,
                DBRadarEvent.signal_type == signal_type,
                DBRadarEvent.created_at >= cutoff,
            )
        )
        result = db.execute(query).scalars().first()
        return result is not None

    def _persist_event(self, db: Session, sig: Dict[str, Any]):
        db_event = DBRadarEvent(
            id=sig["event_id"],
            symbol=sig["symbol"],
            signal_type=sig["signal_type"],
            direction=sig["direction"],
            severity=float(sig["severity"]),
            event_time=sig["event_time"],
            expires_at=sig["expires_at"],
            features=sig["features"],
            conditions=sig["conditions"],
            provider=sig["provider"],
            feed=sig.get("feed"),
            strategy_id=sig["strategy_id"],
            ai_analysis=sig.get("ai_analysis"),
        )
        db.add(db_event)
        db.commit()

    async def _run_ai_analysis(
        self, db: Session, symbol: str, signal: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        if not settings.RADAR_AI_ENABLED:
            return None

        if signal["severity"] < settings.RADAR_AI_MIN_SCORE:
            return None

        # Check cooldown for AI analysis specifically
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.RADAR_AI_COOLDOWN_SECONDS)
        query = select(DBRadarEvent).where(
            and_(
                DBRadarEvent.symbol == symbol,
                DBRadarEvent.ai_analysis.isnot(None),
                DBRadarEvent.created_at >= cutoff,
            )
        )
        recent_ai = db.execute(query).scalars().first()
        if recent_ai:
            return None

        logger.info(f"Running AI analysis for {symbol} {signal['signal_type']}")

        request = AIAnalysisRequest(
            symbol=symbol,
            signal_type=signal["signal_type"],
            evidence={"features": signal["features"], "conditions": signal["conditions"]},
        )

        response = await self.model_gateway.analyze_signal(request)
        if response:
            return response.model_dump()
        return None

    def get_recent_events(self, db: Session, limit: int = 50) -> List[DBRadarEvent]:
        query = select(DBRadarEvent).order_by(desc(DBRadarEvent.event_time)).limit(limit)
        return list(db.execute(query).scalars().all())

    def get_latest_scans(self, db: Session, limit: int = 10) -> List[DBRadarScan]:
        query = select(DBRadarScan).order_by(desc(DBRadarScan.started_at)).limit(limit)
        return list(db.execute(query).scalars().all())
