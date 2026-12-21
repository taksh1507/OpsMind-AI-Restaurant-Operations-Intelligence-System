"""Add single-use password reset tokens."""
from alembic import op

from app.models.password_reset import PasswordResetToken

revision = "0004_password_reset_tokens"
down_revision = "0003_training_jobs"
branch_labels = None
depends_on = None


def upgrade():
    PasswordResetToken.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    PasswordResetToken.__table__.drop(bind=op.get_bind(), checkfirst=True)
