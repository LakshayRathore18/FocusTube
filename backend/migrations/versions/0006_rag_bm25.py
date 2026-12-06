"""Build a native BM25 index from existing RAG chunk text."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        DO $$ BEGIN
            IF current_setting('server_version_num')::int < 160000 THEN
                RAISE EXCEPTION 'RAG BM25 requires PostgreSQL 16 or later';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_available_extensions WHERE name = 'lakebase_text'
            ) THEN
                RAISE EXCEPTION 'RAG BM25 requires the lakebase_text extension';
            END IF;
        END $$
    """)
    op.execute("CREATE EXTENSION IF NOT EXISTS lakebase_text")
    op.execute("""
        ALTER TABLE rag_chunks ADD COLUMN search_terms tsvector
        GENERATED ALWAYS AS (to_tsvector('pg_catalog.simple', text)) STORED
    """)
    op.execute("""
        CREATE INDEX rag_chunks_bm25 ON rag_chunks USING lakebase_bm25 (search_terms)
        WITH (k1 = 1.2, b = 0.75, prefilter = true)
    """)
    op.execute("ALTER TABLE rag_chunks SET (autovacuum_vacuum_insert_scale_factor = 0)")


def downgrade():
    raise RuntimeError("Set RAG_HYBRID_SEARCH_ENABLED=false for application rollback.")
