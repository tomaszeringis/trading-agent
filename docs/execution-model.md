# Execution Model

The system supports multiple execution modes, all behind a canonical `BrokerAdapter`.

### Modes
- **Local Synthetic:** Completely isolated, uses internal accounting and simulated fills.
- **Alpaca Paper:** Connects to Alpaca's paper trading API for realistic environment.

### Order State Machine
1. `CREATED`: Intent received.
2. `RISK_REJECTED`: Blocked by Risk Engine.
3. `APPROVED`: Passed risk, ready for submission.
4. `SUBMITTING`: Order sent to broker.
5. `ACCEPTED`: Broker acknowledged order.
6. `FILLED`: Execution complete.

### Idempotency
Every `TradeIntent` has a stable ID. The system generates a deterministic `client_order_id` to ensure that duplicate intent submissions never result in duplicate broker orders.
