"""Track the local FTS index independently of structural parsing."""
from alembic import op

revision = "003_keyword"
down_revision = "002_symbols"


def upgrade():
    op.execute("ALTER TABLE versions ADD COLUMN keyword_revision INTEGER NOT NULL DEFAULT 0")


def downgrade():
    versions = op.get_bind().exec_driver_sql("SELECT id FROM versions").scalars().all()
    for version in versions:
        op.execute(f"DROP TABLE IF EXISTS symbol_fts_{int(version)}")
    op.execute("ALTER TABLE versions DROP COLUMN keyword_revision")
