import logging
import os
import sqlite3

from app.core.config import settings

logger = logging.getLogger(__name__)


def get_db_path():
    # DATABASE_URL is typically 'sqlite:///./data/trading.db'
    url = settings.DATABASE_URL
    if url.startswith("sqlite:///"):
        path = url.replace("sqlite:///", "")
        # Handle both ./ and absolute paths
        if path.startswith("./"):
            path = path[2:]
        return path
    return "data/trading.db"


def apply_migrations():
    db_path = get_db_path()
    if not os.path.exists(db_path):
        logger.info(f"Database {db_path} does not exist. Skipping migrations.")
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Ensure migrations table exists
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("SELECT MAX(version) FROM schema_migrations")
    row = cursor.fetchone()
    current_version = row[0] if row[0] is not None else 0

    logger.info(f"Current schema version: {current_version}")

    migrations = [
        # Version 1: Add net_exposure to portfolio_snapshots
        {
            "version": 1,
            "description": "Add missing columns to portfolio_snapshots, trade_intents, and orders",
            "actions": [
                "ALTER TABLE portfolio_snapshots ADD COLUMN net_exposure FLOAT DEFAULT 0.0",
                "ALTER TABLE portfolio_snapshots ADD COLUMN drawdown FLOAT DEFAULT 0.0",
                "ALTER TABLE portfolio_snapshots ADD COLUMN daily_pnl FLOAT DEFAULT 0.0",
                "ALTER TABLE trade_intents ADD COLUMN radar_event_id VARCHAR",
                "ALTER TABLE trade_intents ADD COLUMN radar_score FLOAT",
                "ALTER TABLE trade_intents ADD COLUMN features JSON",
                "ALTER TABLE trade_intents ADD COLUMN conditions JSON",
                "ALTER TABLE orders ADD COLUMN intent_id VARCHAR",
                "ALTER TABLE orders ADD COLUMN client_order_id VARCHAR",
                "ALTER TABLE orders ADD COLUMN updated_at DATETIME",
                "ALTER TABLE orders ADD COLUMN broker_order_id VARCHAR",
                "ALTER TABLE orders ADD COLUMN rejection_reason VARCHAR",
            ],
        },
        # Add more versions here as needed
    ]

    for m in migrations:
        if m["version"] > current_version:
            logger.info(f"Applying migration version {m['version']}: {m['description']}")
            for action in m["actions"]:
                try:
                    cursor.execute(action)
                except sqlite3.OperationalError as e:
                    # Ignore "duplicate column name" error if migration was partially applied
                    if "duplicate column name" in str(e).lower():
                        logger.warning(f"Column already exists, skipping action: {action}")
                    else:
                        raise e

            cursor.execute("INSERT INTO schema_migrations (version) VALUES (?)", (m["version"],))
            conn.commit()
            logger.info(f"Successfully applied migration version {m['version']}")

    conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    apply_migrations()
