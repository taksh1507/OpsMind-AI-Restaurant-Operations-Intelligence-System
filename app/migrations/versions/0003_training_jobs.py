"""Add background training jobs (one active job per tenant)."""
from app.models.training_job import TrainingJob

revision = "0003_training_jobs"
down_revision = "0002_ai_usage_budgets"
branch_labels = None
depends_on = None

from alembic import op  # noqa: E402


def upgrade():
    TrainingJob.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    TrainingJob.__table__.drop(bind=op.get_bind(), checkfirst=True)
