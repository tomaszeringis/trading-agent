import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.data.provider import MarketDataProvider
from app.db.models import DBRadarEvent, DBShadowTrade, DBShadowTradeOutcome
from app.models.domain import ShadowTrade, Side


class ShadowService:
    def __init__(self, data_provider: MarketDataProvider):
        self.data_provider = data_provider

    def _ensure_aware(self, dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt

    async def create_shadow_trade(self, event_id: str, db: Session) -> Optional[ShadowTrade]:
        if not settings.SHADOW_TRADING_ENABLED:
            return None

        db_event = db.query(DBRadarEvent).filter(DBRadarEvent.id == event_id).first()
        if not db_event:
            return None

        # Check for existing shadow trade for this event
        existing = db.query(DBShadowTrade).filter(DBShadowTrade.radar_event_id == event_id).first()
        if existing:
            return None

        # Hypothetical Entry
        symbol = db_event.symbol
        now = datetime.now(timezone.utc)
        # Use 5Min bars to be consistent with Radar
        bars = self.data_provider.get_bars(
            symbol, now - timedelta(minutes=30), now, timeframe="5Min"
        )
        if not bars:
            return None

        latest_bar = bars[-1]
        entry_price = latest_bar.close

        # Hypothetical Sizing (Fixed 100 shares for shadow research)
        quantity = Decimal("100")
        notional = quantity * entry_price

        shadow_trade = DBShadowTrade(
            id=str(uuid.uuid4()),
            radar_event_id=event_id,
            symbol=symbol,
            direction=db_event.direction,
            strategy_id=db_event.strategy_id,
            radar_score=db_event.severity,
            signal_time=db_event.event_time,
            entry_time=now,
            entry_price=float(entry_price),
            hypothetical_quantity=float(quantity),
            hypothetical_notional=float(notional),
            risk_approved=1,  # SQLite boolean
            status="active",
        )
        db.add(shadow_trade)
        db.commit()

        return self._map_db_to_domain(shadow_trade)

    async def evaluate_outcomes(self, db: Session):
        """
        Scan active shadow trades and evaluate at horizons.
        """
        active_trades = db.query(DBShadowTrade).filter(DBShadowTrade.status == "active").all()
        now = datetime.now(timezone.utc)

        horizons = settings.SHADOW_HORIZONS

        for trade in active_trades:
            entry_time = trade.entry_time.replace(tzinfo=timezone.utc)
            elapsed_min = (now - entry_time).total_seconds() / 60

            # Find which horizons we hit
            for h in horizons:
                # Check if we already evaluated this horizon
                exists = (
                    db.query(DBShadowTradeOutcome)
                    .filter(
                        DBShadowTradeOutcome.shadow_trade_id == trade.id,
                        DBShadowTradeOutcome.horizon_minutes == h,
                    )
                    .first()
                )

                if not exists and elapsed_min >= h:
                    await self._record_outcome(trade, h, db)

            # If all horizons evaluated, close trade
            max_h = max(horizons)
            if elapsed_min >= max_h:
                trade.status = "closed"
                db.commit()

    async def _record_outcome(self, trade: DBShadowTrade, horizon: int, db: Session):
        symbol = trade.symbol
        entry_time = trade.entry_time.replace(tzinfo=timezone.utc)
        eval_time = entry_time + timedelta(minutes=horizon)

        # Fetch bars from entry to evaluation time + buffer
        bars = self.data_provider.get_bars(
            symbol, entry_time, eval_time + timedelta(minutes=15), timeframe="5Min"
        )
        if not bars:
            return

        # Find the bar closest to or just after eval_time
        target_bar = None
        for b in bars:
            if b.timestamp >= eval_time:
                target_bar = b
                break

        if not target_bar:
            target_bar = bars[-1]

        current_price = target_bar.close
        entry_price = Decimal(str(trade.entry_price))

        return_pct = ((current_price - entry_price) / entry_price) * 100
        if trade.direction == Side.SELL:
            return_pct = -return_pct

        # MFE / MAE since entry
        relevant_bars = [
            b for b in bars if b.timestamp >= entry_time and b.timestamp <= target_bar.timestamp
        ]
        if not relevant_bars:
            relevant_bars = [target_bar]

        highs = [float(b.high) for b in relevant_bars]
        lows = [float(b.low) for b in relevant_bars]

        max_price = Decimal(str(max(highs)))
        min_price = Decimal(str(min(lows)))

        if trade.direction == Side.BUY:
            mfe = ((max_price - entry_price) / entry_price) * 100
            mae = ((min_price - entry_price) / entry_price) * 100
        else:
            # For SELL signal, MFE is price going DOWN, MAE is price going UP
            mfe = ((entry_price - min_price) / entry_price) * 100
            mae = ((entry_price - max_price) / entry_price) * 100

        outcome = DBShadowTradeOutcome(
            id=str(uuid.uuid4()),
            shadow_trade_id=trade.id,
            horizon_minutes=horizon,
            evaluation_time=target_bar.timestamp,
            market_price=float(current_price),
            return_pct=float(return_pct),
            mfe_pct=float(mfe),
            mae_pct=float(mae),
        )
        db.add(outcome)
        db.commit()

    def _map_db_to_domain(self, db_trade: DBShadowTrade) -> ShadowTrade:
        return ShadowTrade(
            id=db_trade.id,
            radar_event_id=db_trade.radar_event_id,
            symbol=db_trade.symbol,
            direction=db_trade.direction,
            strategy_id=db_trade.strategy_id,
            radar_score=db_trade.radar_score,
            signal_time=self._ensure_aware(db_trade.signal_time),
            entry_time=self._ensure_aware(db_trade.entry_time),
            entry_price=Decimal(str(db_trade.entry_price)),
            hypothetical_quantity=Decimal(str(db_trade.hypothetical_quantity)),
            hypothetical_notional=Decimal(str(db_trade.hypothetical_notional)),
            risk_approved=bool(db_trade.risk_approved),
            status=db_trade.status,
            created_at=self._ensure_aware(db_trade.created_at),
        )
