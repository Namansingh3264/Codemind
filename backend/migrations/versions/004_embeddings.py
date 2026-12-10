"""Content-addressed vectors scoped to a repository workspace."""
from alembic import op

revision = "004_embeddings"
down_revision = "003_keyword"


def upgrade():
    op.execute("ALTER TABLE symbols ADD COLUMN embedding_hash TEXT")
    op.execute("""CREATE TABLE embeddings (
        repo_id INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
        model TEXT NOT NULL, input_hash TEXT NOT NULL, vector BLOB NOT NULL,
        CHECK(length(vector)=1536), PRIMARY KEY(repo_id,model,input_hash)
    ) WITHOUT ROWID""")


def downgrade():
    op.drop_table("embeddings")
    op.execute("ALTER TABLE symbols DROP COLUMN embedding_hash")
