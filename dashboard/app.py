from typing import Any, Dict, Optional

import httpx
import pandas as pd
import streamlit as st

# Constants
API_BASE_URL = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="Trading Agent | Radar & Research",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for Paper Mode banner and styling
st.markdown(
    """
    <style>
    .paper-mode-banner {
        background-color: #ff4b4b;
        color: white;
        padding: 5px;
        text-align: center;
        font-weight: bold;
        border-radius: 5px;
        margin-bottom: 20px;
    }
    .stMetric {
        background-color: #f0f2f6;
        padding: 10px;
        border-radius: 10px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Helper for API calls
def to_num(val: Any, default: Any = None) -> Any:
    if val is None or val == "" or val == "N/A":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def fmt_num(val: Any, fmt: str = ",.2f", prefix: str = "", suffix: str = "") -> str:
    num = to_num(val)
    if num is None:
        return "N/A"
    return f"{prefix}{num:{fmt}}{suffix}"


def api_get(path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    try:
        response = httpx.get(f"{API_BASE_URL}{path}", params=params, timeout=10.0)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        st.error(f"API Error ({path}): {e}")
        return None


def api_post(
    path: str, json: Optional[Dict[str, Any]] = None, params: Optional[Dict[str, Any]] = None
) -> Any:
    try:
        response = httpx.post(f"{API_BASE_URL}{path}", json=json, params=params, timeout=10.0)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        st.error(f"API Error ({path}): {e}")
        return None


# Sidebar
st.sidebar.title("Trading Agent")
health_data = api_get("/api/system/health")
broker_info = health_data.get("components", {}).get("broker", {}) if health_data else {}
banner_text = "PAPER MODE"
if isinstance(broker_info, dict) and broker_info.get("provider") == "alpaca":
    banner_text = "ALPACA PAPER MODE"

st.sidebar.markdown(f'<div class="paper-mode-banner">{banner_text}</div>', unsafe_allow_html=True)

page = st.sidebar.selectbox(
    "Navigation",
    [
        "Overview",
        "Radar",
        "Research",
        "Trade Intents",
        "Signal Performance",
        "Trade Journal",
        "Portfolio",
        "Orders",
        "Backtests",
        "Risk",
        "System",
    ],
)

# Global state
if "kill_switch" not in st.session_state:
    st.session_state.kill_switch = False

# Content
if page == "Overview":
    st.header("Account Overview")

    portfolio = api_get("/api/portfolio")
    if portfolio:
        source = portfolio.get("source", "local").upper()
        mode = portfolio.get("mode", "paper").upper()
        st.caption(f"Source: {source} {mode}")

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Equity", fmt_num(portfolio["total_equity"], prefix="$"))
        col2.metric("Cash", fmt_num(portfolio["cash"], prefix="$"))
        col3.metric("Buying Power", fmt_num(portfolio.get("buying_power"), prefix="$"))
        col4.metric("Unrealized P&L", fmt_num(portfolio["unrealized_pnl"], prefix="$"))

        col5, col6, col7, col8 = st.columns(4)
        col5.metric("Long Market Value", fmt_num(portfolio.get("long_market_value"), prefix="$"))
        col6.metric("Short Market Value", fmt_num(portfolio.get("short_market_value"), prefix="$"))
        col7.metric("Daily P&L", fmt_num(portfolio["daily_pnl"], prefix="$"))
        drawdown = to_num(portfolio.get("drawdown"))
        drawdown_pct = drawdown * 100 if drawdown is not None else None
        col8.metric("Drawdown", fmt_num(drawdown_pct, fmt=".2f", suffix="%"))

    st.divider()

    col_left, col_right = st.columns(2)

    with col_left:
        st.subheader("Recent Signals")
        signals = api_get("/api/signals")
        if signals:
            signals_df = pd.DataFrame(signals)
            st.dataframe(
                signals_df[["timestamp", "symbol", "direction", "strength", "strategy_id"]].head(
                    10
                ),
                use_container_width=True,
            )
        else:
            st.info("No recent signals.")

    with col_right:
        st.subheader("Pending Intents")
        intents = api_get("/api/intents")
        if intents:
            intents_df = pd.DataFrame(intents)
            if "requested_quantity" in intents_df.columns:
                intents_df["requested_quantity"] = intents_df["requested_quantity"].apply(to_num)
            st.dataframe(
                intents_df[["symbol", "side", "requested_quantity", "status"]].head(10),
                use_container_width=True,
            )
        else:
            st.info("No pending intents.")

elif page == "Radar":
    st.header("Market Radar")
    st.write("Deterministic research signals and market anomalies.")

    # 1. Scan Controls
    col_ctrl, col_status = st.columns([1, 3])
    with col_ctrl:
        if st.button("Scan Watchlist", type="primary", width="stretch"):
            with st.spinner("Scanning market data..."):
                scan_result = api_post("/api/radar/scan")
                if scan_result:
                    st.success(f"Scan complete: {scan_result['events_generated']} signals.")
                    st.session_state.radar_snapshots = scan_result.get("snapshots", [])
                    st.rerun()

    # 2. Latest Snapshots Table
    st.subheader("Watchlist Snapshots")
    # In a real app, we might fetch these from an API that returns cached latest snapshots
    if "radar_snapshots" not in st.session_state:
        st.session_state.radar_snapshots = []

    if st.session_state.radar_snapshots:
        df = pd.DataFrame(st.session_state.radar_snapshots)
        # Normalize numeric columns for dataframe
        numeric_cols = ["last_price", "change_pct", "rsi", "atr", "vwap"]
        for col in numeric_cols:
            if col in df.columns:
                df[col] = df[col].apply(lambda x: to_num(x))

        # Reorder and format
        cols = [
            "symbol",
            "last_price",
            "change_pct",
            "rsi",
            "atr",
            "vwap",
            "signal_count",
            "strongest_signal",
            "data_age_seconds",
            "feed",
        ]
        df_display = df[cols]

        st.dataframe(
            df_display,
            column_config={
                "symbol": st.column_config.TextColumn("Symbol", pinned=True),
                "last_price": st.column_config.NumberColumn("Price", format="$%.2f"),
                "change_pct": st.column_config.NumberColumn("Change %", format="%.2f%%"),
                "rsi": st.column_config.NumberColumn("RSI", format="%.1f"),
                "atr": st.column_config.NumberColumn("ATR", format="%.2f"),
                "vwap": st.column_config.NumberColumn("VWAP", format="$%.2f"),
                "signal_count": st.column_config.NumberColumn("Signals"),
                "data_age_seconds": st.column_config.NumberColumn("Age (s)", format="%d"),
            },
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row",
            key="radar_selection",
        )

        # 3. Symbol Detail
        selection = st.session_state.get("radar_selection")
        if selection and selection.get("selection", {}).get("rows"):
            row_idx = selection["selection"]["rows"][0]
            symbol = df_display.iloc[row_idx]["symbol"]
            st.divider()
            st.subheader(f"Detail: {symbol}")

            snapshot = next(
                (s for s in st.session_state.radar_snapshots if s["symbol"] == symbol), None
            )
            if snapshot:
                c1, c2, c3, c4 = st.columns(4)
                c1.metric(
                    "Price",
                    fmt_num(snapshot["last_price"]),
                    fmt_num(snapshot["change_pct"], suffix="%"),
                )
                c2.metric("RSI (14)", fmt_num(snapshot["rsi"], fmt=".1f"))
                c3.metric("ATR (14)", fmt_num(snapshot["atr"]))
                c4.metric("Signals", snapshot["signal_count"])

                # Evidence for signals
                st.write("### Triggered Signals")
                # Fetch recent events for this symbol
                events = api_get("/api/radar/events", params={"limit": 20})
                if events:
                    symbol_events = [e for e in events if e["symbol"] == symbol]
                    if symbol_events:
                        for e in symbol_events:
                            with st.container(border=True):
                                col_a, col_b = st.columns([3, 1])
                                col_a.markdown(f"**{e['signal_type'].replace('_', ' ').upper()}**")
                                col_a.write(
                                    f"Severity: {e['severity']} | Direction: {e['direction']}"
                                )
                                col_a.write(f"Conditions: {', '.join(e['conditions'])}")
                                if col_b.button("Create Intent", key=f"intent_{e['id']}"):
                                    with st.spinner("Creating trade intent..."):
                                        res = api_post(
                                            f"/api/trading/events/{e['id']}/trade-intent"
                                        )
                                        if res:
                                            intent_id = res.get("intent_id") or res.get("id")
                                            st.success(f"Intent created! ID: {intent_id}")
                                            st.rerun()
                    else:
                        st.info("No recent events for this symbol in database.")

                # Chart (Lightweight)
                st.write("### Quick Chart")
                st.line_chart(df[df["symbol"] == symbol][["last_price"]].reset_index(drop=True))
    else:
        st.info("No scan data. Click 'Scan Watchlist' to evaluate symbols.")

elif page == "Research":
    st.header("Radar Event Research")
    st.write("Detailed evidence for generated signals.")

    events = api_get("/api/radar/events")
    if events:
        event_df = pd.DataFrame(events)
        st.dataframe(event_df, hide_index=True)

        selected_event_id = st.selectbox(
            "Select Event to Inspect",
            [e["id"] for e in events],
            format_func=lambda x: next(
                (f"{e['symbol']} - {e['signal_type']}" for e in events if e["id"] == x), x
            ),
        )

        event = next((e for e in events if e["id"] == selected_event_id), None)
        if event:
            col1, col2 = st.columns(2)
            with col1:
                st.subheader("Event Info")
                st.json(event)
            with col2:
                st.subheader("Features & Conditions")
                st.write("**Conditions Triggered:**")
                for c in event["conditions"]:
                    st.write(f"- {c}")
                st.write("**Features:**")
                st.write(event["features"])

                if event.get("ai_analysis"):
                    st.subheader("AI Analysis")
                    st.write(event["ai_analysis"])
    else:
        st.info("No radar events found.")

elif page == "Trade Intents":
    st.header("Trade Intents")
    st.write("Pending decisions and risk outcomes.")

    intents = api_get("/api/trading/intents")
    if intents:
        for intent in intents:
            status = intent["status"]
            with st.expander(
                f"{intent['symbol']} {intent['side']} - {status}",
                expanded=(status == "AWAITING_APPROVAL"),
            ):
                col1, col2 = st.columns(2)
                col1.write(f"**Intent ID:** {intent['id']}")
                col1.write(f"**Strategy:** {intent['strategy_id']}")
                col1.write(f"**Quantity:** {fmt_num(intent['requested_quantity'])}")
                col1.write(f"**Expires:** {intent['expires_at']}")

                col2.write("**Risk Decision:**")
                col2.json(intent.get("risk_decision"))

                if status == "AWAITING_APPROVAL":
                    st.divider()
                    st.warning("⚠️ This submits an Alpaca PAPER order.")
                    confirm = st.checkbox(
                        "I understand this is a PAPER order", key=f"conf_{intent['id']}"
                    )

                    c1, c2 = st.columns(2)
                    if c1.button(
                        "Approve & Submit",
                        key=f"app_{intent['id']}",
                        disabled=not confirm,
                        type="primary",
                    ):
                        res = api_post(f"/api/trading/intents/{intent['id']}/approve")
                        if res and res.get("status") == "SUCCESS":
                            st.success(f"Submitted! Order ID: {res.get('order_id')}")
                            st.rerun()
                    if c2.button("Reject", key=f"rej_{intent['id']}"):
                        # Assuming we add a reject endpoint or just transition it
                        # For now we'll just show it's possible
                        st.info("Rejection logic would go here.")

elif page == "Signal Performance":
    st.header("Signal Performance (Shadow Trading)")
    st.write("Historical outcomes for research signals.")

    performance = api_get("/api/trading/shadow/performance")
    if performance:
        df = pd.DataFrame(performance)
        # Normalize numeric columns
        for col in ["return_pct", "mfe_pct", "mae_pct"]:
            if col in df.columns:
                df[col] = df[col].apply(lambda x: to_num(x))
        st.dataframe(df, use_container_width=True)

        # Simple Aggregation
        if not df.empty:
            st.subheader("Aggregated Stats")
            stats = df.groupby("horizon_minutes")[["return_pct", "mfe_pct", "mae_pct"]].mean()
            st.table(stats)
    else:
        st.info("No shadow trade performance data available.")

elif page == "Trade Journal":
    st.header("Trade Journal")
    st.write("Full provenance chain for executed trades.")

    journal = api_get("/api/trading/journal")
    if journal:
        df = pd.DataFrame(journal)
        # Normalize numeric columns
        for col in ["quantity", "price"]:
            if col in df.columns:
                df[col] = df[col].apply(lambda x: to_num(x))
        # Select key columns for journal view
        cols = ["id", "symbol", "side", "quantity", "price", "status", "created_at"]
        available_cols = [c for c in cols if c in df.columns]
        st.dataframe(df[available_cols], use_container_width=True)

        selected_trade_id = st.selectbox("Select Trade for Audit Detail", df["id"].tolist())
        if selected_trade_id:
            trade_row = df[df["id"] == selected_trade_id].iloc[0]

            col_a, col_b = st.columns(2)
            with col_a:
                st.write("**Trade Info**")
                st.write(f"Symbol: {trade_row['symbol']}")
                st.write(f"Side: {trade_row['side']}")
                st.write(f"Status: {trade_row['status']}")
                st.write(f"Quantity: {fmt_num(trade_row['quantity'])}")
                st.write(f"Price: {fmt_num(trade_row['price'], prefix='$')}")

                if trade_row["status"] in ["SUBMITTING", "ACCEPTED", "PARTIALLY_FILLED"]:
                    if st.button(f"Cancel Order {selected_trade_id}", type="secondary"):
                        res = api_post(f"/api/trading/orders/{selected_trade_id}/cancel")
                        if res:
                            st.success(f"Cancel result: {res['status']}")
                            st.rerun()

            with col_b:
                st.write("**Audit Timeline**")
                audit = api_get(f"/api/trading/journal/{selected_trade_id}/audit")
                if audit:
                    for event in audit:
                        st.text(
                            f"[{event['timestamp']}] {event['severity']} - "
                            f"{event['event_type']}: {event['message']}"
                        )
                else:
                    st.info("No audit events for this trade.")

            st.divider()
            st.write("**Raw Details**")
            st.json(trade_row.to_dict())
    else:
        st.info("No trades in journal.")

elif page == "System":
    st.header("System Health & Operational Events")

    health = api_get("/api/system/health")
    if health:
        status_color = {"OK": "green", "DEGRADED": "orange", "ERROR": "red"}.get(
            health["status"], "gray"
        )

        st.subheader(f"Status: :{status_color}[{health['status']}]")
        st.write(f"Last Checked: {health['timestamp']}")

        col1, col2, col3 = st.columns(3)
        with col1:
            st.write("**Core Components**")
            st.write(f"Database: {health['components']['database']}")

            broker = health["components"]["broker"]
            if isinstance(broker, dict):
                st.write(f"Broker ({broker['provider']}): {broker['status']}")
                st.write(f"Mode: {broker['mode']}")
            else:
                st.write(f"Broker: {broker}")

            clock = health.get("components", {}).get("market_clock")
            if clock:
                st.write("**Market Clock**")
                status = "OPEN" if clock["is_open"] else "CLOSED"
                st.write(f"Status: `{status}`")
                st.write(f"Next Open: {clock['next_open']}")

        with col2:
            st.write("**Market Data**")
            md = health["components"]["market_data"]
            if isinstance(md, dict):
                st.write(f"Status: {md['status']}")
                st.write(f"Feed: {md['feed']}")
                st.write(f"Age: {fmt_num(md['age_seconds'], fmt='.1f', suffix='s')}")
            else:
                st.write(f"Status: {md}")

        with col3:
            st.write("**Risk & AI**")
            kill_switch_active = health.get("risk", {}).get("kill_switch")
            st.write(f"Kill Switch: `{'ACTIVE' if kill_switch_active else 'OFF'}`")
            ai_status = health.get("model", {}).get("status", "unknown")
            st.write(f"AI Gateway: {ai_status.upper()}")

        st.divider()
        st.write("**Worker Heartbeats**")
        workers = health["components"]["workers"]
        if workers:
            df_workers = pd.DataFrame.from_dict(workers, orient="index")
            st.table(df_workers)
        else:
            st.info("No active workers detected.")

    st.divider()
    if st.button("Run Reconciliation", type="primary"):
        with st.spinner("Running reconciliation..."):
            result = api_post("/api/reconciliation/run")
            if result:
                st.success("Reconciliation complete")
                st.json(result)

    st.divider()
    st.subheader("Operational Events")

    events = api_get("/api/system/events")
    if events:
        df_events = pd.DataFrame(events)
        if not df_events.empty:
            # Sort and filter columns
            cols = ["timestamp", "severity", "component", "event_type", "symbol", "message"]
            st.dataframe(df_events[cols], use_container_width=True)
        else:
            st.info("No operational events recorded.")

    if st.button("Refresh System State"):
        st.rerun()

elif page == "Portfolio":
    st.header("Portfolio Details")
    # Fetch from API and display rich position details
    portfolio = api_get("/api/portfolio")
    if portfolio:
        source = portfolio.get("source", "local").upper()
        st.caption(f"Authority: {source} (Real-time)")

        col1, col2, col3 = st.columns(3)
        col1.metric("Total Equity", fmt_num(portfolio["total_equity"], prefix="$"))
        col2.metric("Cash", fmt_num(portfolio["cash"], prefix="$"))
        col3.metric("Buying Power", fmt_num(portfolio.get("buying_power"), prefix="$"))

        st.divider()
        st.subheader("Authoritative Positions")
        positions = api_get("/api/portfolio/positions")
        if positions:
            df = pd.DataFrame(positions)
            # Normalize numeric columns
            numeric_cols = [
                "quantity",
                "average_price",
                "current_price",
                "market_value",
                "unrealized_pnl",
                "net_exposure",
            ]
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = df[col].apply(to_num)

            st.dataframe(
                df[
                    [
                        "symbol",
                        "quantity",
                        "average_price",
                        "current_price",
                        "market_value",
                        "unrealized_pnl",
                    ]
                ],
                use_container_width=True,
            )
        else:
            st.info("No active positions found at broker.")

elif page == "Orders":
    st.header("Order History")
    orders = api_get("/api/orders")
    if orders:
        df = pd.DataFrame(orders)
        for col in ["quantity", "price", "limit_price", "stop_price"]:
            if col in df.columns:
                df[col] = df[col].apply(to_num)
        st.dataframe(df, use_container_width=True)
    else:
        st.info("No order history.")

elif page == "Backtests":
    st.header("Strategy Backtesting")
    # Keep the existing backtest logic but adapted to the new architecture if possible
    # Or just keep it as is for now if it works.
    st.info("Backtesting engine is integrated with production Risk and Broker logic.")

elif page == "Risk":
    st.header("Risk Management")
    config = api_get("/api/config/public")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Global Controls")
        if st.button("KILL ALL TRADING", type="primary"):
            api_post("/api/trading/kill")
        if st.button("RESUME TRADING"):
            api_post("/api/trading/resume")

    with col2:
        st.subheader("System Status")
        st.write(f"**Trading Enabled:** {config.get('trading_enabled')}")
        st.write(f"**Live Trading:** {config.get('live_trading_enabled')}")
