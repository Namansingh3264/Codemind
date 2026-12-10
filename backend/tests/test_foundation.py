import json
import stat
from zipfile import ZipInfo

import pytest
from app import ingest, worker
from app.db import connect
from conftest import packed

P = "/api/v1"


def test_quoted_json_credential_is_excluded():
    files,skips=ingest.parse_archive(packed([("root/settings.json",b'{"api_key":"synthetic-fixture"}')]))
    assert files==[] and skips["binary_or_sensitive"]==1


@pytest.mark.parametrize("url", ["http://github.com/o/r","https://example.org/o/r","https://github.com@localhost/o/r",
                                  "https://github.com/o/r/tree/main","https://github.com/o/..","https://github.com/o/r?q=1"])
def test_url_rejects_other_destinations(url):
    with pytest.raises(ingest.ImportIssue):
        ingest.repo_name(url)


def test_public_resolution(monkeypatch):
    ref = {"name":"feature/a","commit":{"sha":"f"*40}}
    meta = {"id":12,"default_branch":"feature/a","private":False,"full_name":"owner/repo","stargazers_count":1}
    seen = []
    def download(url,limit):
        seen.append(url)
        return json.dumps(ref if "branches/" in url else meta).encode()
    monkeypatch.setattr(ingest,"download",download)
    assert ingest.resolve("https://github.com/owner/repo.git",None)["sha"] == "f"*40
    assert seen[-1].endswith("feature%2Fa")
    meta["private"] = True
    with pytest.raises(ingest.ImportIssue):
        ingest.resolve("https://github.com/owner/repo",None)


@pytest.mark.parametrize("name",["root/../file.py","root/drive:C","/etc/file","root/a\\file.py"])
def test_unsafe_archive(name):
    # Windows' ZIP writer normalizes backslashes, so use an equal-length
    # marker and replace it in both the local and central directory records.
    raw = packed([(name.replace("\\","~"),b"data")]).replace(b"~",b"\\")
    with pytest.raises(ingest.ImportIssue):
        ingest.parse_archive(raw)


def test_links_duplicates_and_limits(monkeypatch,fixture_zip):
    link = ZipInfo("root/link")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    for entries in [[(link,b"target")],[("root/A.py",b""),("root/a.py",b"")]]:
        with pytest.raises(ingest.ImportIssue):
            ingest.parse_archive(packed(entries))
    monkeypatch.setitem(ingest.LIMITS,"expanded",10)
    with pytest.raises(ingest.ImportIssue):
        ingest.parse_archive(fixture_zip)


def test_ignore_secret_binary_filters_and_lines(fixture_zip,monkeypatch):
    files,skipped = ingest.parse_archive(fixture_zip)
    assert {r[0] for r in files} == {"sub/skip-me.js","raise.py","empty.py"}
    assert sum(skipped.values()) == 8
    assert ingest.line_bytes("α\r\n\nβ".encode()) == ["α".encode(),b"","β".encode()]
    monkeypatch.setitem(ingest.LIMITS,"files",1)
    with pytest.raises(ingest.ImportIssue):
        ingest.parse_archive(fixture_zip)


def submit(client):
    return client.post(P+"/repositories",json={"url":"https://github.com/example/source"})


def test_local_auth_and_origins(account):
    client = account("first@example.org")
    assert client.get(P+"/auth/me").json()["email"] == "first@example.org"
    assert client.post(P+"/auth/logout",headers={"Origin":"https://other.example"}).status_code == 403
    assert client.post(P+"/auth/logout").status_code == 204
    assert client.get(P+"/repositories").status_code == 401
    assert client.post(P+"/auth/login",json={"email":"first@example.org","password":"wrong password"}).status_code == 401
    assert client.post(P+"/auth/login",json={"email":"first@example.org","password":"local test password"}).status_code == 200


def test_publication_dedup_and_owner_isolation(account):
    owner, other = account("owner@example.org"),account("other@example.org")
    response = submit(owner)
    assert response.status_code == 202
    job = response.json()
    repo = P+f"/repositories/{job['repository_id']}"
    assert submit(owner).json()["job_id"] == job["job_id"]
    assert worker.run_one()
    ready = submit(owner)
    assert ready.status_code == 200
    v = repo+f"/versions/{ready.json()['version_id']}"
    rows = owner.get(v+"/tree").json()
    f = next(r for r in rows if r["path"].endswith(".js"))
    path = v+f"/files/{f['id']}"
    snippet = owner.get(path+"?start=2&end=3").json()
    assert snippet["snippet"] == "two\nthree"
    assert snippet["github_url"] == "https://github.com/example/source/blob/"+"a"*40+"/sub/skip-me.js#L2-L3"
    assert owner.get(path+"?end=99").status_code == 422
    assert owner.get(v+f"/files/{next(r['id'] for r in rows if r['path']=='empty.py')}").json()["github_url"] is None
    for suffix in ("","/versions",f"/jobs/{job['job_id']}",f"/jobs/{job['job_id']}/events"):
        assert other.get(repo+suffix).status_code == 404
    assert other.get(path).status_code == 404
    assert other.get(v+"/tree").status_code == 404
    assert other.delete(repo).status_code == 404
    assert owner.delete(repo).status_code == 204
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0


def test_expired_worker_and_failed_reindex_preserve_snapshot(account,monkeypatch):
    client = account("recover@example.org")
    job = submit(client).json()
    first = worker.claim()
    assert first and worker.claim() is None
    with connect(write=True) as db:
        db.execute("UPDATE jobs SET expires=0 WHERE id=?",(first["id"],))
    assert worker.run_one()
    repo = P+f"/repositories/{job['repository_id']}"
    previous = client.get(repo).json()["active_version"]
    assert client.get(repo+f"/jobs/{first['id']}").json()["attempts"] == 2
    resolver = ingest.resolve
    monkeypatch.setattr(ingest,"resolve",lambda u,b: resolver(u,b) | {"sha":"b"*40})
    monkeypatch.setattr(ingest,"fetch_archive",lambda name,sha:b"invalid ZIP")
    new = client.post(repo+"/reindex").json()
    assert worker.run_one()
    assert client.get(repo+f"/jobs/{new['job_id']}").json()["status"] == "failed"
    assert client.get(repo).json()["active_version"] == previous
    assert len(client.get(repo+"/versions").json()) == 1
