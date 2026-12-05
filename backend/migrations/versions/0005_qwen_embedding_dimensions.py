"""Require 1024-dimensional metadata for Qwen indexes while preserving legacy rows."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_check_constraint(
        "rag_qwen_dimensions",
        "rag_documents",
        "embedding_model <> '@cf/qwen/qwen3-embedding-0.6b' OR embedding_dimensions = 1024",
    )


def downgrade():
    raise RuntimeError("Use application rollback; revision 0005 permits legacy models.")
