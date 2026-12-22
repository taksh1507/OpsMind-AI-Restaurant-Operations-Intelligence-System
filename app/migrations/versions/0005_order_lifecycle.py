"""Order lifecycle: status, token/OTP, tracking code, order events, chef role."""
import sqlalchemy as sa
from alembic import op

from app.models.order_event import OrderEvent

revision = "0005_order_lifecycle"
down_revision = "0004_password_reset_tokens"
branch_labels = None
depends_on = None

_COLUMNS = [
    ("order_type", sa.Column("order_type", sa.String(16), nullable=False, server_default="dine_in")),
    ("order_status", sa.Column("order_status", sa.String(16), nullable=False, server_default="completed")),
    ("table_number", sa.Column("table_number", sa.String(20), nullable=True)),
    ("customer_name", sa.Column("customer_name", sa.String(80), nullable=True)),
    ("token", sa.Column("token", sa.String(12), nullable=True)),
    ("tracking_code", sa.Column("tracking_code", sa.String(32), nullable=True)),
    ("pickup_otp", sa.Column("pickup_otp", sa.String(6), nullable=True)),
    ("otp_attempts", sa.Column("otp_attempts", sa.Integer, nullable=False, server_default="0")),
]


def upgrade():
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("sales")}
    for name, column in _COLUMNS:
        if name not in existing:
            op.add_column("sales", column)
    indexes = {i["name"] for i in sa.inspect(bind).get_indexes("sales")}
    if "ix_sales_order_status" not in indexes:
        op.create_index("ix_sales_order_status", "sales", ["order_status"])
    if "ux_sales_tracking_code" not in indexes:
        op.create_index("ux_sales_tracking_code", "sales", ["tracking_code"], unique=True)
    OrderEvent.__table__.create(bind=bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'CHEF'")


def downgrade():
    bind = op.get_bind()
    OrderEvent.__table__.drop(bind=bind, checkfirst=True)
    op.drop_index("ux_sales_tracking_code", table_name="sales")
    op.drop_index("ix_sales_order_status", table_name="sales")
    with op.batch_alter_table("sales") as batch:
        for name, _ in reversed(_COLUMNS):
            batch.drop_column(name)
