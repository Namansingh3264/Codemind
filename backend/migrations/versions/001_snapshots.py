"""Local accounts, durable jobs, immutable source snapshots."""
from alembic import op

revision = "001_snapshots"
down_revision = None


def upgrade():
    for statement in (
        """CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE,
           password_hash TEXT NOT NULL)""",
        """CREATE TABLE sessions (digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL
           REFERENCES users ON DELETE CASCADE, expires INTEGER NOT NULL)""",
        """CREATE TABLE repositories (id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL
           REFERENCES users ON DELETE CASCADE, github_id INTEGER NOT NULL, name TEXT NOT NULL,
           branch TEXT NOT NULL, description TEXT, stars INTEGER NOT NULL,
           active_version INTEGER, UNIQUE(owner_id, github_id, branch),
           FOREIGN KEY (active_version, id) REFERENCES versions(id, repo_id))""",
        """CREATE TABLE versions (id INTEGER PRIMARY KEY, repo_id INTEGER NOT NULL
           REFERENCES repositories ON DELETE CASCADE, sha TEXT NOT NULL, profile TEXT NOT NULL,
           skipped TEXT NOT NULL, created_at INTEGER NOT NULL, UNIQUE(repo_id, sha, profile),
           UNIQUE(id, repo_id))""",
        """CREATE TABLE files (id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL
           REFERENCES versions ON DELETE CASCADE, path TEXT NOT NULL, language TEXT NOT NULL,
           source BLOB NOT NULL, sha256 TEXT NOT NULL, line_count INTEGER NOT NULL,
           UNIQUE(version_id, path))""",
        """CREATE TABLE jobs (id INTEGER PRIMARY KEY, repo_id INTEGER NOT NULL REFERENCES
           repositories ON DELETE CASCADE, sha TEXT NOT NULL, profile TEXT NOT NULL,
           status TEXT NOT NULL, lease TEXT, expires INTEGER, attempts INTEGER DEFAULT 0,
           error TEXT, progress INTEGER NOT NULL DEFAULT 0, version_id INTEGER,
           FOREIGN KEY(version_id,repo_id) REFERENCES versions(id,repo_id))""",
        """CREATE UNIQUE INDEX jobs_live ON jobs(repo_id) WHERE status IN ('queued','running')""",
        "CREATE INDEX jobs_queue ON jobs(status,expires,id)",
    ):
        op.execute(statement)


def downgrade():
    for table in ("jobs", "files", "versions", "repositories", "sessions", "users"):
        op.drop_table(table)
