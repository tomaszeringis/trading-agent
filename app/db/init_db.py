from app.db.migrations import apply_migrations
from app.db.session import Base, engine


def init_db() -> None:
    # First create new tables if any
    Base.metadata.create_all(bind=engine)
    # Then apply migrations for existing tables
    apply_migrations()


if __name__ == "__main__":
    init_db()
