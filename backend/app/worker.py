"""Single native worker with a fenced, recoverable SQLite lease."""
import json
import logging
import secrets
import time
from zipfile import BadZipFile

from . import ingest, symbols
from .db import connect

LEASE = 180


def claim():
    now = int(time.time())
    with connect(write=True) as db:
        db.execute("""UPDATE jobs SET status='failed',error='Worker repeatedly interrupted.'
                      WHERE status='running' AND expires<=? AND attempts>=3""", (now,))
        row = db.execute("""SELECT j.*,r.name FROM jobs j JOIN repositories r ON j.repo_id=r.id
                            WHERE j.status='queued' OR (j.status='running' AND j.expires<=?)
                            ORDER BY j.id LIMIT 1""", (now,)).fetchone()
        if row:
            lease = secrets.token_hex(16)
            db.execute("""UPDATE jobs SET status='running',lease=?,expires=?,progress=0,
                          attempts=attempts+1 WHERE id=?""", (lease, now+LEASE, row["id"]))
            return dict(row) | {"lease":lease}


def run_one():
    job = claim()
    if not job:
        return False
    fence = (job["id"], job["lease"])
    started = time.perf_counter()

    def progress(count):
        with connect(write=True) as db:
            if not db.execute("""UPDATE jobs SET progress=?, expires=? WHERE id=? AND lease=?
                                 AND status='running'""", (count, int(time.time())+LEASE, *fence)).rowcount:
                raise ingest.ImportIssue("Job superseded.")

    try:
        if job["profile"] != ingest.PROFILE:
            raise ingest.ImportIssue("Index settings changed. Submit the repository again.")
        raw = ingest.fetch_archive(job["name"], job["sha"])
        files, skipped = ingest.parse_archive(raw, progress)
        with connect(write=True) as db:
            if not db.execute("SELECT 1 FROM jobs WHERE id=? AND lease=? AND status='running'", fence).fetchone():
                return True
            version = db.execute("""INSERT INTO versions(repo_id,sha,profile,skipped,created_at)
                                     VALUES(?,?,?,?,unixepoch())""", (job["repo_id"], job["sha"],
                                     job["profile"], json.dumps(skipped))).lastrowid
            db.executemany("""INSERT INTO files(version_id,path,language,source,sha256,line_count)
                              VALUES(?,?,?,?,?,?)""", ((version,*f) for f in files))
            symbols.index_version(db, version)
            count = db.execute("""SELECT count(*) FROM symbols s JOIN files f ON f.id=s.file_id
                                  WHERE f.version_id=?""",(version,)).fetchone()[0]
            db.execute("UPDATE repositories SET active_version=? WHERE id=?", (version,job["repo_id"]))
            db.execute("""UPDATE jobs SET status='ready',version_id=?,progress=?,lease=NULL,
                          expires=NULL WHERE id=?""", (version,len(files)+sum(skipped.values()),job["id"]))
        logging.info(json.dumps({"event":"indexed","job":job["id"],"version":version,"files":len(files),
                                 "symbols":count,"elapsed_ms":round(1000*(time.perf_counter()-started),2)}))
    except Exception as exc:
        reason = str(exc) if isinstance(exc, ingest.ImportIssue) else "Indexing failed; retry the import."
        if isinstance(exc, BadZipFile):
            reason = "Invalid GitHub ZIP archive."
        logging.error("index_error job=%s type=%s", job["id"], type(exc).__name__)
        with connect(write=True) as db:
            db.execute("UPDATE jobs SET status='failed',error=?,lease=NULL WHERE id=? AND lease=?",
                       (reason,*fence))
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,format="%(message)s")
    while True:
        if not run_one():
            time.sleep(0.5)
