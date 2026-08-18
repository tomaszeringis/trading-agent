# Data Provenance

All market data events carry provenance metadata to ensure auditability.

### Fields
- **Provider:** The source of the data (e.g., Alpaca, Synthetic).
- **Feed:** The specific data feed or dataset name.
- **Event Time:** The authoritative timestamp from the provider.
- **Processing Time:** When the data was normalized by the system.

### Traceability
Every trading decision can be traced back to the specific market data point that triggered it, including the provider and the exact version of the technical indicators used.
