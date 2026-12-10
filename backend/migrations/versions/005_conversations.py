"""Snapshot-pinned conversations, idempotent turns and validated evidence."""
from alembic import op

revision = "005_conversations"
down_revision = "004_embeddings"


def upgrade():
    op.execute("""CREATE TABLE conversations (
        id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES versions ON DELETE CASCADE,
        title TEXT NOT NULL, created_at INTEGER NOT NULL DEFAULT (unixepoch()))""")
    op.execute("CREATE INDEX conversation_version ON conversations(version_id,id)")
    op.execute("""CREATE TABLE turns (
        id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations ON DELETE CASCADE,
        request_id TEXT NOT NULL, question TEXT NOT NULL, selection TEXT NOT NULL,
        result TEXT NOT NULL, created_at INTEGER NOT NULL DEFAULT (unixepoch()),
        UNIQUE(conversation_id,request_id))""")


def downgrade():
    op.drop_table("turns")
    op.drop_table("conversations")

