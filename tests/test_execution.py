from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import (
    DBOrder,
    DBRadarEvent,
    DBShadowTrade,
    DBShadowTradeOutcome,
    DBTradeIntent,
)
from app.db.session import Base
from app.models.domain import (
    Bar,
    Order,
    OrderStatus,
    OrderType,
    PortfolioSnapshot,
    Side,
)
from app.risk.engine import RiskEngine
from app.services.execution import ExecutionService
from app.services.sizing import PositionSizer


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def mock_data_provider():
    provider = MagicMock()
    provider.get_bars.return_value = [
        Bar(
            symbol="AAPL",
            timestamp=datetime.now(timezone.utc) - timedelta(minutes=1),
            open=Decimal("150.0"),
            high=Decimal("155.0"),
            low=Decimal("149.0"),
            close=Decimal("152.0"),
            volume=Decimal("1000000"),
            provider="test",
        )
    ]
    return provider


@pytest.fixture
def mock_broker():
    broker = AsyncMock()
    broker.get_open_orders.return_value = []
    broker.get_order_by_client_id.return_value = None
    broker.submit_order.return_value = Order(
        id="ord_1",
        client_order_id="client_1",
        intent_id="intent_1",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        status="ACCEPTED",
        strategy_id="test",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    return broker


@pytest.fixture
def portfolio_service():
    service = MagicMock()
    service.get_snapshot.return_value = PortfolioSnapshot(
        timestamp=datetime.now(timezone.utc),
        total_equity=Decimal("100000"),
        cash=Decimal("100000"),
        positions_value=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        gross_exposure=Decimal("0"),
        net_exposure=Decimal("0"),
    )
    service.get_positions.return_value = {}
    return service


@pytest.fixture
def execution_service(mock_data_provider, mock_broker, portfolio_service):
    risk_engine = RiskEngine()
    sizer = PositionSizer()
    return ExecutionService(mock_data_provider, mock_broker, portfolio_service, risk_engine, sizer)


@pytest.mark.asyncio
async def test_create_intent_from_radar(execution_service, db_session):
    # 1. Create a Radar Event
    event = DBRadarEvent(
        id="event_1",
        symbol="AAPL",
        signal_type="bullish_breakout",
        direction=Side.BUY,
        severity=85.0,
        event_time=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        features={},
        conditions=[],
        provider="test",
        strategy_id="radar.test",
    )
    db_session.add(event)
    db_session.commit()

    # 2. Convert to Intent
    intent = await execution_service.create_intent_from_radar("event_1", db_session)

    assert intent.symbol == "AAPL"
    assert intent.radar_event_id == "event_1"
    assert intent.radar_score == 85.0
    assert intent.requested_quantity > 0

    # 3. Check DB
    db_intent = (
        db_session.query(DBTradeIntent).filter(DBTradeIntent.radar_event_id == "event_1").first()
    )
    assert db_intent is not None
    assert db_intent.status == "AWAITING_APPROVAL"  # Default for MVP with risk rules


@pytest.mark.asyncio
async def test_approve_intent_safety(execution_service, db_session):
    # 1. Create intent awaiting approval
    db_intent = DBTradeIntent(
        id="intent_1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=10.0,
        order_type=OrderType.MARKET,
        strategy_id="test",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        status="AWAITING_APPROVAL",
    )
    db_session.add(db_intent)
    db_session.commit()

    # 2. Approve
    result = await execution_service.approve_intent("intent_1", db_session)

    assert result["status"] == "SUCCESS"
    assert execution_service.broker.submit_order.called

    # 3. Check transition
    assert db_intent.status == "SUBMITTING"


@pytest.mark.asyncio
async def test_intent_expiry(execution_service, db_session):
    # Create expired intent
    db_intent = DBTradeIntent(
        id="intent_exp",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=10.0,
        order_type=OrderType.MARKET,
        strategy_id="test",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        status="AWAITING_APPROVAL",
    )
    db_session.add(db_intent)
    db_session.commit()

    with pytest.raises(ValueError, match="expired"):
        await execution_service.approve_intent("intent_exp", db_session)

    assert db_intent.status == "EXPIRED"


def test_position_sizing(db_session):
    sizer = PositionSizer()
    portfolio = PortfolioSnapshot(
        timestamp=datetime.now(timezone.utc),
        total_equity=Decimal("10000"),
        cash=Decimal("10000"),
        positions_value=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        gross_exposure=Decimal("0"),
        net_exposure=Decimal("0"),
    )

    # Default 2% of 10000 = 200
    qty = sizer.calculate_quantity("AAPL", Decimal("100"), portfolio)
    assert qty == Decimal("2.0")

    # Clamped to MAX_SINGLE_TRADE_NOTIONAL (1000)
    # 2% of 1,000,000 = 20,000 -> clamped to 1000
    portfolio.total_equity = Decimal("1000000")
    qty = sizer.calculate_quantity("AAPL", Decimal("100"), portfolio)
    assert qty == Decimal("10.0")


@pytest.mark.asyncio
async def test_shadow_trade_tracking(mock_data_provider, db_session):
    from app.services.shadow import ShadowService

    service = ShadowService(mock_data_provider)

    # Create Radar Event
    event = DBRadarEvent(
        id="event_shadow",
        symbol="AAPL",
        signal_type="bullish_breakout",
        direction=Side.BUY,
        severity=85.0,
        event_time=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        features={},
        conditions=[],
        provider="test",
        strategy_id="radar.test",
    )
    db_session.add(event)
    db_session.commit()

    # Create Shadow Trade
    shadow = await service.create_shadow_trade("event_shadow", db_session)
    assert shadow is not None
    assert shadow.status == "active"

    # Evaluate Outcomes
    # Mock data provider to return price at horizon
    now = datetime.now(timezone.utc)
    mock_data_provider.get_bars.return_value = [
        Bar(
            symbol="AAPL",
            timestamp=now + timedelta(minutes=6),
            open=Decimal("152.0"),
            high=Decimal("160.0"),
            low=Decimal("150.0"),
            close=Decimal("158.0"),
            volume=Decimal("1000000"),
            provider="test",
        )
    ]

    # Manually adjust entry time to simulate elapsed time
    db_shadow = db_session.query(DBShadowTrade).filter(DBShadowTrade.id == shadow.id).first()
    db_shadow.entry_time = now - timedelta(minutes=6)
    db_session.commit()

    await service.evaluate_outcomes(db_session)

    # Check outcome
    outcome = (
        db_session.query(DBShadowTradeOutcome)
        .filter(DBShadowTradeOutcome.shadow_trade_id == shadow.id)
        .first()
    )
    assert outcome is not None
    assert outcome.horizon_minutes == 5
    assert outcome.return_pct > 0  # (158 - 152) / 152 * 100 > 0


@pytest.mark.asyncio
async def test_approve_intent_idempotency(execution_service, db_session):
    # 1. Create intent
    db_intent = DBTradeIntent(
        id="intent_idempotent",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=10.0,
        order_type=OrderType.MARKET,
        strategy_id="test",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        status="AWAITING_APPROVAL",
    )
    db_session.add(db_intent)
    db_session.commit()

    # 2. Mock broker to show order already exists
    execution_service.broker.get_order_by_client_id.return_value = Order(
        id="broker_ord_1",
        client_order_id="coid_intent_idempotent",
        intent_id="intent_idempotent",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        status="ACCEPTED",
        strategy_id="test",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    # 3. Approve
    result = await execution_service.approve_intent("intent_idempotent", db_session)

    assert result["status"] == "SUCCESS"
    assert result.get("recovered") is True
    # Should NOT call submit_order
    assert not execution_service.broker.submit_order.called


@pytest.mark.asyncio
async def test_cancel_order_workflow(execution_service, db_session):
    # 1. Create order
    db_order = DBOrder(
        id="ord_to_cancel",
        client_order_id="coid_intent_cancel",
        intent_id="intent_cancel",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=10.0,
        status=OrderStatus.ACCEPTED,
        strategy_id="test",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(db_order)
    db_session.commit()

    # 2. Cancel
    execution_service.broker.cancel_order.return_value = True
    result = await execution_service.cancel_order("ord_to_cancel", db_session)

    assert result["status"] == "CANCEL_REQUESTED"
    assert db_order.status == OrderStatus.CANCEL_PENDING
    assert execution_service.broker.cancel_order.called


@pytest.mark.asyncio
async def test_stale_data_blocking(execution_service, db_session):
    # 1. Mock stale data (STALE_DATA_TIMEOUT_SECONDS = 300)
    stale_time = datetime.now(timezone.utc) - timedelta(seconds=600)
    execution_service.data_provider.get_bars.return_value = [
        Bar(
            symbol="AAPL",
            timestamp=stale_time,
            open=Decimal("150.0"),
            high=Decimal("155.0"),
            low=Decimal("149.0"),
            close=Decimal("152.0"),
            volume=Decimal("1000000"),
            provider="test",
        )
    ]

    db_intent = DBTradeIntent(
        id="intent_stale",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=10.0,
        order_type=OrderType.MARKET,
        strategy_id="test",
        market_data_timestamp=stale_time,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        status="AWAITING_APPROVAL",
    )
    db_session.add(db_intent)
    db_session.commit()

    # 2. Approve should fail due to stale data
    with pytest.raises(ValueError, match="stale"):
        await execution_service.approve_intent("intent_stale", db_session)
