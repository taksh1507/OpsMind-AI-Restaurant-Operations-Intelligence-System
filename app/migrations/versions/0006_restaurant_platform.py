"""Customer app: restaurant setup, reservations, app orders, payments, pickup codes.

Additive only: no existing table is altered, so existing data is untouched.
"""
from alembic import op

from app.models.base import Base
from app.models import commerce, dining

revision = "0006_restaurant_platform"
down_revision = "0005_order_lifecycle"
branch_labels = None
depends_on = None


def _tables():
    names = {
        model.__tablename__
        for module in (dining, commerce)
        for model in vars(module).values()
        if isinstance(model, type) and hasattr(model, "__tablename__")
        and model.__module__ == module.__name__
    }
    return [table for table in Base.metadata.sorted_tables if table.name in names]


def upgrade():
    Base.metadata.create_all(bind=op.get_bind(), tables=_tables(), checkfirst=True)


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind(), tables=_tables(), checkfirst=True)
