"""Add derived symbol spans without modifying stored files or snapshot IDs."""
from alembic import op

revision = "002_symbols"
down_revision = "001_snapshots"


def upgrade():
    op.execute("ALTER TABLE versions ADD COLUMN symbol_revision INTEGER NOT NULL DEFAULT 0")
    op.execute("""CREATE TABLE symbols (
        id INTEGER PRIMARY KEY,
        file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        name TEXT NOT NULL COLLATE BINARY,
        kind TEXT NOT NULL CHECK(kind IN ('class','function','method')),
        start_line INTEGER NOT NULL CHECK(start_line>=1),
        end_line INTEGER NOT NULL CHECK(end_line>=start_line),
        start_byte INTEGER NOT NULL CHECK(start_byte>=0),
        end_byte INTEGER NOT NULL CHECK(end_byte>start_byte),
        UNIQUE(file_id,start_byte,end_byte,name)
    )""")
    op.execute("CREATE INDEX symbols_file_name ON symbols(file_id,name)")


def downgrade():
    op.drop_table("symbols")
    op.execute("ALTER TABLE versions DROP COLUMN symbol_revision")
