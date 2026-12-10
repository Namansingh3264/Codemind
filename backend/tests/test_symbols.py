import hashlib
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app import ingest, symbols, worker
from app.db import connect
from conftest import BACKEND, packed

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(("filename", "language", "expected"), [
    ("symbols.py", "Python", [
        ("twice","function",1,2), ("Counter","class",5,10),
        ("café","method",6,10), ("increment","function",8,9),
    ]),
    ("symbols.ts", "TypeScript", [
        ("twice","function",1,3), ("Counter","class",5,9),
        ("increment","method",6,8), ("identity","function",11,11),
    ]),
])
def test_fixture_ranges(filename, language, expected):
    source = (FIXTURES / filename).read_bytes().replace(b"\r\n",b"\n").replace(b"\n",b"\r\n")
    found = list(symbols.parse(filename,language,source))
    assert [s[:4] for s in found] == expected
    for s in found:
        text = source[s.start_byte:s.end_byte].decode()
        assert s.name in text
        assert len(text.splitlines()) == s.end_line-s.start_line+1
    if language == "Python":
        assert source[found[2].start_byte:].startswith(b"@staticmethod")


def test_js_same_line_and_nested_method():
    code = b"const first = () => 1; export class Box { read() { return 42; } }"
    found = list(symbols.parse("a.js","JavaScript",code))
    assert [s[:4] for s in found] == [("first","function",1,1),("Box","class",1,1),("read","method",1,1)]
    assert code[found[1].start_byte:found[1].end_byte] == code[23:]


def test_recovery_and_tsx():
    raw = b"const broken = ;\nexport const View = () => <span />;"
    found = list(symbols.parse("view.tsx","TypeScript",raw))
    assert [s[:4] for s in found] == [("View","function",2,2)]
    assert not list(symbols.parse("lib.d.ts","TypeScript",b"export declare function run(): void;"))
    assert not list(symbols.parse("doc.md","Markdown",b"function run() {}"))


def test_upgrade_backfills_existing_bytes_and_preserves_ids(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMIND_DATA_DIR",str(tmp_path))
    config = Config(str(BACKEND / "alembic.ini"))
    command.upgrade(config,"001_snapshots")
    raw = b"export default function hello() {\r\n  return 'hello';\r\n}\r\n"
    with connect(write=True) as db:
        db.execute("INSERT INTO users VALUES(1,'demo','hash')")
        db.execute("INSERT INTO repositories VALUES(1,1,1,'example/demo','main',NULL,0,NULL)")
        db.execute("INSERT INTO versions VALUES(7,1,?,'legacy','{}',0)",("a"*40,))
        db.execute("UPDATE repositories SET active_version=7")
        db.execute("INSERT INTO files VALUES(12,7,'code.js','JavaScript',?,?,3)",
                   (raw,hashlib.sha256(raw).hexdigest()))
    command.upgrade(config,"head")
    symbols.backfill()
    with connect() as db:
        original = tuple(db.execute("SELECT * FROM symbols").fetchone())
    symbols.backfill()
    with connect() as db:
        assert [tuple(r) for r in db.execute("SELECT * FROM symbols")] == [original]
        assert db.execute("SELECT source FROM files WHERE id=12 AND version_id=7").fetchone()[0] == raw
        assert db.execute("SELECT active_version FROM repositories").fetchone()[0] == 7
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_worker_exact_search_with_commit_isolation(account,monkeypatch):
    first = account("reader@example.org")
    other = account("other@example.org")
    # Exceed the Phase 1 file preview limit to check full-symbol retrieval.
    code = b"export function sample() {\n" + b"  // data\n"*201 + b"  return 1;\n}"
    archive = packed([("root/library.js",code),("root/another.js",b"function sample() {}")])
    monkeypatch.setattr(ingest,"fetch_archive",lambda name,sha:archive)
    payload = {"url":"https://github.com/example/source"}
    repo = "/api/v1/repositories"
    rid = first.post(repo,json=payload).json()["repository_id"]
    assert worker.run_one()
    reused = first.post(repo,json=payload)
    assert reused.status_code == 200
    version = reused.json()["version_id"]
    base = f"{repo}/{rid}/versions/{version}/symbols"
    hits = first.get(base,params={"name":"sample"}).json()
    assert [h["path"] for h in hits] == ["another.js","library.js"]
    assert hits[1]["snippet"] == code.decode()
    assert hits[1]["github_url"] == "https://github.com/example/source/blob/"+"a"*40+"/library.js#L1-L204"
    for name in ("Sample","sam","s%"):
        assert first.get(base,params={"name":name}).json() == []
    assert other.get(base,params={"name":"sample"}).status_code == 404
    resolve = ingest.resolve
    monkeypatch.setattr(ingest,"resolve",lambda u,b:resolve(u,b) | {"sha":"b"*40})
    monkeypatch.setattr(ingest,"fetch_archive",lambda n,s:packed([("root/library.js",b"function newer() {}")]))
    assert first.post(f"{repo}/{rid}/reindex").status_code == 202
    assert worker.run_one()
    new_version = first.get(f"{repo}/{rid}").json()["active_version"]
    assert first.get(f"{repo}/{rid}/versions/{new_version}/symbols?name=sample").json() == []
    assert first.get(base+"?name=sample").json() == hits
