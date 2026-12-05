"""Record a shared retry deadline before starting a billable transcription."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ai_content", sa.Column("apify_retry_after", sa.DateTime(timezone=True)))


def downgrade():
    raise RuntimeError("Disable Apify with APIFY_API_TOKEN instead.")
