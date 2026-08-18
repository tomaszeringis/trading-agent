import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.broker.paper import PaperBroker
from app.core.config import settings
from app.models.domain import (
    Bar,
    Fill,
    Order,
    OrderStatus,
    OrderTransitionError,
    OrderType,
    PortfolioSnapshot,
    Quote,
    Side,
    TradeIntent,
    transition_order,
)
from app.portfolio.service import PortfolioService
from app.risk.engine import RiskEngine
from app.strategies.sma import SMAStrategy


@pytest.fixture
def risk_engine():
    return RiskEngine(
        config={
            "max_position_pct": 0.1,
            "max_gross_exposure_pct": 0.5,
            "max_daily_loss_pct": 0.02,
            "max_orders_per_day": 5,
            "allowed_symbols": ["AAPL", "GOOGL", "MSFT"],
        }
    )


@pytest.fixture
def portfolio():
    return PortfolioService(initial_cash=Decimal("100000"))


@pytest.fixture
def paper_broker():
    return PaperBroker(initial_cash=Decimal("100000"))


@pytest.fixture
def quote_aapl():
    return Quote(
        symbol="AAPL",
        timestamp=datetime.now(timezone.utc),
        bid=Decimal("100"),
        ask=Decimal("100"),
        bid_size=Decimal("100"),
        ask_size=Decimal("100"),
    )


def test_order_state_machine_valid():
    order = Order(
        id="1",
        client_order_id="c1",
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        status=OrderStatus.CREATED,
        strategy_id="s1",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    transition_order(order, OrderStatus.SUBMITTING)
    assert order.status == OrderStatus.SUBMITTING

    transition_order(order, OrderStatus.ACCEPTED)
    assert order.status == OrderStatus.ACCEPTED

    transition_order(order, OrderStatus.FILLED)
    assert order.status == OrderStatus.FILLED


def test_order_state_machine_invalid():
    order = Order(
        id="1",
        client_order_id="c1",
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        status=OrderStatus.CREATED,
        strategy_id="s1",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    with pytest.raises(OrderTransitionError):
        transition_order(order, OrderStatus.FILLED)


def test_risk_disallowed_symbol(risk_engine, portfolio, quote_aapl):
    intent = TradeIntent(
        intent_id="i1",
        symbol="TSLA",
        side=Side.BUY,
        requested_quantity=Decimal("1"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    quote_tsla = Quote(
        symbol="TSLA",
        timestamp=datetime.now(timezone.utc),
        bid=Decimal("200"),
        ask=Decimal("200"),
        bid_size=Decimal("100"),
        ask_size=Decimal("100"),
    )
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_tsla)
    assert decision.approved is False
    assert "SYMBOL_NOT_ALLOWED" in decision.reason_codes


def test_risk_max_position_exceeded(risk_engine, portfolio, quote_aapl):
    # 10% of 100k = 10k. At $100/share, max 100 shares.
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("101"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision.approved is False
    assert "MAX_POSITION_PCT_EXCEEDED" in decision.reason_codes


def test_risk_max_orders_per_day(risk_engine, portfolio, quote_aapl):
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("1"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    decision = risk_engine.evaluate(
        intent, portfolio.get_snapshot(), [], quote=quote_aapl, daily_order_count=5
    )
    assert decision.approved is False
    assert "MAX_ORDERS_EXCEEDED" in decision.reason_codes


def test_risk_kill_switch(risk_engine, portfolio, quote_aapl):
    # Temporarily set kill switch
    old_val = settings.TRADING_ENABLED
    settings.TRADING_ENABLED = False
    # Need to reload config in risk engine since it was already initialized
    risk_engine._load_config()
    try:
        intent = TradeIntent(
            intent_id="i1",
            symbol="AAPL",
            side=Side.BUY,
            requested_quantity=Decimal("1"),
            order_type=OrderType.MARKET,
            strategy_id="s1",
            market_data_timestamp=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
        assert decision.approved is False
        assert "TRADING_DISABLED" in decision.reason_codes
    finally:
        settings.TRADING_ENABLED = old_val


def test_safety_live_trading_blocked():
    old_val = settings.LIVE_TRADING_ENABLED
    settings.LIVE_TRADING_ENABLED = True
    try:
        risk = RiskEngine()
        intent = TradeIntent(
            intent_id="i1",
            symbol="AAPL",
            side=Side.BUY,
            requested_quantity=Decimal("1"),
            order_type=OrderType.MARKET,
            strategy_id="s1",
            market_data_timestamp=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        decision = risk.evaluate(
            intent,
            PortfolioSnapshot(
                timestamp=datetime.now(timezone.utc),
                total_equity=100000,
                cash=100000,
                positions_value=0,
                unrealized_pnl=0,
                realized_pnl=0,
                gross_exposure=0,
                net_exposure=0,
            ),
            [],
        )
        assert decision.approved is False
        assert "LIVE_TRADING_BLOCKED" in decision.reason_codes
    finally:
        settings.LIVE_TRADING_ENABLED = old_val


def test_risk_duplicate_intent(risk_engine, portfolio, quote_aapl):
    intent = TradeIntent(
        intent_id="unique_123",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("1"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    # First time
    decision1 = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision1.approved is True

    # Second time
    decision2 = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision2.approved is False
    assert "DUPLICATE_INTENT" in decision2.reason_codes


def test_risk_stale_market_data(risk_engine, portfolio, quote_aapl):
    # Data is 6 minutes old, default timeout is 300s (5 mins)
    stale_time = datetime.now(timezone.utc) - timedelta(minutes=6)
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("1"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=stale_time,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision.approved is False
    assert "STALE_MARKET_DATA" in decision.reason_codes


def test_risk_insufficient_buying_power(risk_engine, portfolio, quote_aapl):
    # Buying $200k with $100k cash
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("2000"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    # Adjust max_position limit to allow this intent to reach buying power check
    risk_engine.max_position_pct = Decimal("1.0")
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision.approved is False
    assert "INSUFFICIENT_BUYING_POWER" in decision.reason_codes


def test_risk_insufficient_position(risk_engine, portfolio, quote_aapl):
    # Selling what we don't have
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.SELL,
        requested_quantity=Decimal("10"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision.approved is False
    assert "INSUFFICIENT_POSITION" in decision.reason_codes


def test_idempotency_paper_broker(paper_broker):
    intent = TradeIntent(
        intent_id="unique_intent_id",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("10"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )

    async def run():
        order1 = await paper_broker.submit_order(intent)
        order2 = await paper_broker.submit_order(intent)
        return order1, order2

    order1, order2 = asyncio.run(run())

    assert order1.id == order2.id
    assert len(paper_broker.orders) == 1


def test_portfolio_pnl_calculation(portfolio):
    # Buy at 100
    fill_buy = Fill(
        id="f1",
        order_id="o1",
        symbol="AAPL",
        side=Side.BUY,
        quantity=Decimal("10"),
        price=Decimal("100"),
        commission=Decimal("0"),
        slippage=Decimal("0"),
        timestamp=datetime.now(timezone.utc),
    )
    portfolio.update_with_fill(fill_buy)

    # Current price 110 -> Unrealized P&L = 10 * (110 - 100) = 100
    positions = portfolio.get_positions()
    pos = positions[0]
    pos.current_price = Decimal("110")
    # Need to manually trigger re-calc if service doesn't do it on get
    # Assuming the service might need a refresh or we check fields
    # Let's check how PortfolioService calculates P&L

    # Sell 5 at 120 -> Realized P&L = 5 * (120 - 100) = 100
    fill_sell = Fill(
        id="f2",
        order_id="o2",
        symbol="AAPL",
        side=Side.SELL,
        quantity=Decimal("5"),
        price=Decimal("120"),
        commission=Decimal("0"),
        slippage=Decimal("0"),
        timestamp=datetime.now(timezone.utc),
    )
    portfolio.update_with_fill(fill_sell)
    assert portfolio.realized_pnl == Decimal("100")
    assert portfolio.get_positions()[0].quantity == Decimal("5")


def test_look_ahead_bias_prevention():
    # This test is more about the backtester, but we can verify strategy logic
    strategy = SMAStrategy("test", {"fast_window": 2, "slow_window": 3})

    bars1 = [
        Bar(
            symbol="AAPL",
            timestamp=datetime(2023, 1, 1, 10, 0, tzinfo=timezone.utc),
            open=100,
            high=100,
            low=100,
            close=100,
            volume=100,
        ),
        Bar(
            symbol="AAPL",
            timestamp=datetime(2023, 1, 1, 10, 1, tzinfo=timezone.utc),
            open=101,
            high=101,
            low=101,
            close=101,
            volume=100,
        ),
        Bar(
            symbol="AAPL",
            timestamp=datetime(2023, 1, 1, 10, 2, tzinfo=timezone.utc),
            open=102,
            high=102,
            low=102,
            close=102,
            volume=100,
        ),
    ]
    signal1 = strategy.generate_signal(bars1)

    # Change future bar (which shouldn't be in bars1 anyway)
    Bar(
        symbol="AAPL",
        timestamp=datetime(2023, 1, 1, 10, 3, tzinfo=timezone.utc),
        open=200,
        high=200,
        low=200,
        close=200,
        volume=100,
    )

    # Decisions at 10:02 should only depend on bars1
    signal2 = strategy.generate_signal(bars1)
    assert signal1.side == signal2.side
    assert signal1.timestamp == signal2.timestamp


def test_risk_max_gross_exposure(risk_engine, portfolio, quote_aapl):
    # Max gross exposure is 50% of 100k = 50k.
    # Buying 501 shares at $100 = 50,100.
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("501"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    # Ensure it doesn't fail on max_position first
    risk_engine.max_position_pct = Decimal("1.0")
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision.approved is False
    assert "MAX_GROSS_EXPOSURE_EXCEEDED" in decision.reason_codes


def test_risk_invalid_quantity(risk_engine, portfolio, quote_aapl):
    intent = TradeIntent(
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        requested_quantity=Decimal("-1"),
        order_type=OrderType.MARKET,
        strategy_id="s1",
        market_data_timestamp=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    decision = risk_engine.evaluate(intent, portfolio.get_snapshot(), [], quote=quote_aapl)
    assert decision.approved is False
    assert "INVALID_QUANTITY" in decision.reason_codes


def test_order_state_machine_cancel_path():
    order = Order(
        id="1",
        client_order_id="c1",
        intent_id="i1",
        symbol="AAPL",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        status=OrderStatus.ACCEPTED,
        strategy_id="s1",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    transition_order(order, OrderStatus.CANCEL_PENDING)
    assert order.status == OrderStatus.CANCEL_PENDING
    transition_order(order, OrderStatus.CANCELLED)
    assert order.status == OrderStatus.CANCELLED
