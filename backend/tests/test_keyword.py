import hashlib

import pytest
from alembic import command
from alembic.config import Config

from app import ingest, keyword, symbols, worker
from app.db import connect
from conftest import BACKEND, packed

REPOS = "/api/v1/repositories"
SOURCE = b"""def prototype():
    return 1

def examine():
    value = 'prototype'
    return value

def verifyJWT_token():
    return 1
"""


def publish(client):
    submitted = client.post(REPOS,json={"url":"https://github.com/example/source"}).json()
    assert worker.run_one()
    repo = f"{REPOS}/{submitted['repository_id']}"
    version = client.get(repo).json()["active_version"]
    return f"{repo}/versions/{version}/symbols", repo


@pytest.fixture
def demo(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/symbols.py",SOURCE)]))
    client = account("demo@example.org")
    endpoint,repo = publish(client)
    return client,endpoint,repo


def search(client,endpoint,q,**pagination):
    response = client.get(endpoint+"/keyword",params={"q":q,**pagination})
    assert response.status_code == 200
    return response.json()


def test_bm25_source_and_name_ranks_and_exact_citations(demo):
    client,endpoint,_ = demo
    hits = search(client,endpoint,"PROTOTYPE")
    assert [(h["rank"],h["name"]) for h in hits] == [(1,"prototype"),(2,"examine")]
    assert hits[0]["bm25"] < hits[1]["bm25"] < 0
    assert search(client,endpoint,"prototype",limit=1,offset=1) == hits[1:]
    body = hits[1]
    assert body["snippet"] == "    value = 'prototype'"
    assert (body["start_line"],body["end_line"]) == (5,5)
    assert body["github_url"] == "https://github.com/example/source/blob/"+"a"*40+"/symbols.py#L5-L5"
    assert client.get(endpoint+"?name=prototype").json()[0]["snippet"] == "def prototype():\n    return 1"


def test_literal_tokens_and_absent_terms(demo):
    client,endpoint,_ = demo
    for q in ("codemindabsentkeyword841", "proto*", 'OR "missing" + prototype', "!!!", "prototype jwt"):
        assert search(client,endpoint,q) == []
    for q in ("jwt token", "verifyJWT_token"):
        assert [h["name"] for h in search(client,endpoint,q)] == ["verifyJWT_token"]


def test_isolation_reindex_cleanup_and_stable_scores(demo,account,monkeypatch):
    client,endpoint,repo = demo
    old = search(client,endpoint,"prototype")
    other = account("other@example.org")
    assert other.get(endpoint+"/keyword?q=prototype").status_code == 404
    other_endpoint,other_repo = publish(other)
    assert search(client,endpoint,"prototype") == old
    assert other.get(other_repo+"/versions/1/symbols/keyword?q=prototype").status_code == 404
    assert search(other,other_endpoint,"prototype")
    assert client.post(repo+"/reindex").status_code == 200
    assert not worker.run_one()
    assert search(client,endpoint,"prototype") == old
    resolve = ingest.resolve
    monkeypatch.setattr(ingest,"resolve",lambda u,b:resolve(u,b) | {"sha":"b"*40})
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/new.js",b"function fresh() {}")]))
    new_endpoint,_ = publish(client)
    assert search(client,new_endpoint,"prototype") == []
    assert search(client,new_endpoint,"fresh")[0]["sha"] == "b"*40
    assert search(client,endpoint,"prototype") == old
    assert client.delete(repo).status_code == 204
    with connect() as db:
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='symbol_fts_1'").fetchone()
    assert search(other,other_endpoint,"prototype")


def test_migration_backfill_idempotence_and_rollback(tmp_path,monkeypatch):
    monkeypatch.setenv("CODEMIND_DATA_DIR",str(tmp_path))
    config = Config(str(BACKEND/"alembic.ini"))
    command.upgrade(config,"002_symbols")
    source = b"function f() { return 'prototype'; }"
    with connect(write=True) as db:
        db.execute("INSERT INTO users VALUES(1,'reader','hash')")
        db.execute("INSERT INTO repositories VALUES(1,1,1,'sample/repo','main',NULL,0,NULL)")
        db.execute("INSERT INTO versions VALUES(7,1,?,'v1','{}',0,1)",("a"*40,))
        db.execute("INSERT INTO files VALUES(3,7,'main.js','JavaScript',?,?,1)",
                   (source,hashlib.sha256(source).hexdigest()))
        db.execute("INSERT INTO symbols VALUES(42,3,'f','function',1,1,0,?)",(len(source),))
    command.upgrade(config,"head")
    symbols.backfill()
    symbols.backfill()
    with pytest.raises(RuntimeError), connect(write=True) as db:
        keyword.drop(db,7)
        raise RuntimeError("interrupt the write transaction")
    with connect() as db:
        assert [r[0] for r in db.execute("SELECT rowid FROM symbol_fts_7")] == [42]
        assert keyword.search(db,7,"prototype",0,5)[0]["snippet"] == source.decode()
    with connect(write=True) as db:
        db.execute("UPDATE versions SET symbol_revision=0 WHERE id=7")
        symbols.index_version(db,7)
        assert db.execute("SELECT count(*) FROM symbol_fts_7").fetchone()[0] == 1
