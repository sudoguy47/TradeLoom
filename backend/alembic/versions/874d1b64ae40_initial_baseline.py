"""initial_baseline

Revision ID: 874d1b64ae40
Revises: 
Create Date: 2026-11-20 03:39:10.759814

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '874d1b64ae40'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema - establish baseline tables for all models."""
    from app.database import Base
    import app.models  # ensure all models are registered on Base.metadata
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    """Downgrade schema."""
    from app.database import Base
    import app.models
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
