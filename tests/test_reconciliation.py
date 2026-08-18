from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import DBFill, DBOrder
from app.db.session import Base
from app.models.domain import Fill, Order, OrderStatus, PortfolioSnapshot, Position, Side
from app.services.reconciliation import ReconciliationService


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
def mock_broker():
    broker = AsyncMock()
    broker.get_open_orders.return_value = []
    broker.get_fills.return_value = []
    broker.get_positions.return_value = []
    broker.get_account_snapshot.return_value = PortfolioSnapshot(
        timestamp=datetime.now(timezone.utc),
        total_equity=Decimal("100000"),
        cash=Decimal("100000"),
        positions_value=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
        gross_exposure=Decimal("0"),
        net_exposure=Decimal("0"),
    )
    return broker


@pytest.fixture
def portfolio_service():
    service = MagicMock()
    service.cash = Decimal("100000")
    service.positions = {}
    return service


@pytest.mark.asyncio
async def test_reconciliation_recovery_from_submitting(mock_broker, db_session, portfolio_service):
    # 1. DB has order in SUBMITTING
    db_order = DBOrder(
        id="ord_1",
        client_order_id="coid_intent_1",
        intent_id="intent_1",
        symbol="AAPL",
        side=Side.BUY,
        order_type="MARKET",
        quantity=10.0,
        status=OrderStatus.SUBMITTING,
        strategy_id="test",
    )
    db_session.add(db_order)
    db_session.commit()

    # 2. Broker has it as ACCEPTED
    mock_broker.get_order_by_client_id.return_value = Order(
        id="broker_ord_1",
        client_order_id="coid_intent_1",
        intent_id="intent_1",
        symbol="AAPL",
        side=Side.BUY,
        order_type="MARKET",
        quantity=Decimal("10"),
        status=OrderStatus.ACCEPTED,
        strategy_id="test",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    recon = ReconciliationService(mock_broker, db_session, portfolio_service)
    await recon.reconcile()

    # result.ok is False because it found a mismatch, but it should have fixed it
    assert db_order.status == OrderStatus.ACCEPTED
    assert db_order.broker_order_id == "broker_ord_1"


@pytest.mark.asyncio
async def test_fill_idempotency_and_portfolio_update(mock_broker, db_session, portfolio_service):
    # 1. Broker returns a fill
    fill = Fill(
        id="fill_1",
        order_id="broker_ord_1",
        symbol="AAPL",
        side=Side.BUY,
        quantity=Decimal("10"),
        price=Decimal("150.0"),
        commission=Decimal("0"),
        slippage=Decimal("0"),
        timestamp=datetime.now(timezone.utc),
    )
    mock_broker.get_fills.return_value = [fill]

    recon = ReconciliationService(mock_broker, db_session, portfolio_service)

    # 2. First reconcile
    await recon.reconcile()
    assert db_session.query(DBFill).count() == 1
    assert portfolio_service.update_with_fill.called

    # 3. Second reconcile with same fill
    portfolio_service.update_with_fill.reset_mock()
    await recon.reconcile()
    assert db_session.query(DBFill).count() == 1
    # Should NOT call portfolio update again
    assert not portfolio_service.update_with_fill.called


@pytest.mark.asyncio
async def test_partial_fill_handling(mock_broker, db_session, portfolio_service):
    # 1. DB has order PARTIALLY_FILLED
    db_order = DBOrder(
        id="ord_partial",
        client_order_id="coid_intent_partial",
        intent_id="intent_partial",
        symbol="AAPL",
        side=Side.BUY,
        order_type="MARKET",
        quantity=10.0,
        status=OrderStatus.PARTIALLY_FILLED,
        strategy_id="test",
    )
    db_session.add(db_order)
    db_session.commit()

    # 2. Broker says it's now FILLED
    mock_broker.get_order_by_client_id.return_value = Order(
        id="broker_ord_partial",
        client_order_id="coid_intent_partial",
        intent_id="intent_partial",
        symbol="AAPL",
        side=Side.BUY,
        order_type="MARKET",
        quantity=Decimal("10"),
        status=OrderStatus.FILLED,
        strategy_id="test",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    recon = ReconciliationService(mock_broker, db_session, portfolio_service)
    await recon.reconcile()

    assert db_order.status == OrderStatus.FILLED


@pytest.mark.asyncio
async def test_position_mismatch_detection(mock_broker, db_session, portfolio_service):
    # 1. Local has 10 AAPL, Broker has 20 AAPL
    portfolio_service.positions = {
        "AAPL": Position(
            symbol="AAPL",
            quantity=Decimal("10"),
            average_price=Decimal("150.0"),
            current_price=Decimal("150.0"),
            market_value=Decimal("1500.0"),
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            gross_exposure=Decimal("1500.0"),
            net_exposure=Decimal("1500.0"),
            last_updated=datetime.now(timezone.utc),
        )
    }

    mock_broker.get_positions.return_value = [
        Position(
            symbol="AAPL",
            quantity=Decimal("20"),
            average_price=Decimal("150.0"),
            current_price=Decimal("150.0"),
            market_value=Decimal("3000.0"),
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            gross_exposure=Decimal("3000.0"),
            net_exposure=Decimal("3000.0"),
            last_updated=datetime.now(timezone.utc),
        )
    ]

    recon = ReconciliationService(mock_broker, db_session, portfolio_service)
    result = await recon.reconcile()

    assert not result.ok
    assert len(result.position_mismatches) == 1
    assert result.position_mismatches[0]["symbol"] == "AAPL"
    assert result.position_mismatches[0]["local_qty"] == 10.0
    assert result.position_mismatches[0]["broker_qty"] == 20.0
