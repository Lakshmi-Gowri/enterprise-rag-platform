from sqlalchemy.orm import DeclarativeBase, MappedColumn
import sqlalchemy as sa
from datetime import datetime, timezone


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""

    # Automatic timestamp columns on all tables
    created_at: MappedColumn[datetime] = sa.Column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: MappedColumn[datetime] = sa.Column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
