import pytest

from app import embeddings, hybrid, ingest, semantic, worker
from conftest import packed


def candidate(sid, path, rank):
    return {"symbol_id":sid, "name":"sameName", "path":path, "start_line":1, "rank":rank}


def test_rrf_counts_each_branch_once_and_breaks_ties_by_path():
    a = candidate(1,"a.js",1)
    b = candidate(2,"b.js",2)
    lexical = [a,b,dict(a,rank=3)]
    dense = [dict(b,rank=1),dict(a,rank=2)]
    hits = hybrid.fuse(lexical,dense)
    assert [(h["symbol_id"],h["rank"],h["lexical_rank"],h["semantic_rank"]) for h in hits] == [
        (1,1,1,2),(2,2,2,1)]
    assert hits[0]["rrf"] == hits[1]["rrf"] == 1/61+1/62


@pytest.mark.parametrize("lexical,dense", [([],[]),([candidate(1,"a",1)],[]),([],[candidate(2,"b",1)])])
def test_empty_lists(lexical,dense):
    hits = hybrid.fuse(lexical,dense)
    assert [h["symbol_id"] for h in hits] == [h["symbol_id"] for h in lexical+dense]
    if hits:
        assert hits[0]["rrf"] == 1/61
        assert (hits[0]["lexical_rank"],hits[0]["semantic_rank"]) == ((1,None) if lexical else (None,1))


class ConstantEncoder:
    def encode(self, texts):
        return [semantic.VECTOR.pack(1,*([0]*383)) for _ in texts]


def publish(client):
    submitted = client.post("/api/v1/repositories",json={"url":"https://github.com/example/source"})
    assert submitted.status_code == 202
    repo = f"/api/v1/repositories/{submitted.json()['repository_id']}"
    assert worker.run_one()
    version = client.get(repo).json()["active_version"]
    return f"{repo}/versions/{version}/symbols"


def test_partial_matching_and_labelled_fallback(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/one.js",b"function amber() {}")]))
    client = account("one@example.org")
    endpoint = publish(client)
    def unavailable():
        raise embeddings.Unavailable("model absent")
    monkeypatch.setattr(embeddings,"local_encoder",unavailable)
    assert client.get(endpoint+"/keyword?q=amber+unicorn").json() == []
    result = client.get(endpoint+"/hybrid?q=amber+unicorn").json()
    assert result["fallback"] == "embedding_model_unavailable"
    assert (result["lexical_count"],result["semantic_count"]) == (1,0)
    hit, = result["hits"]
    assert hit["lexical_rank"] == 1 and hit["semantic_rank"] is None
    assert hit["snippet"] == "function amber() {}"
    assert hit["github_url"].endswith("/"+"a"*40+"/one.js#L1-L1")
    empty = client.get(endpoint+"/hybrid?q=unicorn").json()
    assert empty["hits"] == [] and empty["fallback"] == result["fallback"]
    monkeypatch.setattr(embeddings,"local_encoder",ConstantEncoder)
    only_dense = client.get(endpoint+"/hybrid?q=unicorn").json()
    assert only_dense["fallback"] is None
    assert only_dense["hits"][0]["semantic_rank"] == 1 and only_dense["hits"][0]["lexical_rank"] is None


def test_search_filters_precede_branch_limits(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([
        ("root/a.js",b"function amber(){}"),
        ("root/sub/a.py",b"class Amber:\n    def amber(self): pass\n")]))
    monkeypatch.setattr(embeddings,"local_encoder",ConstantEncoder)
    owner=account("filters@example.org")
    endpoint=publish(owner)
    for mode in ("", "/keyword", "/semantic", "/hybrid"):
        params={"name" if not mode else "q":"amber","limit":1,"depth":1,
                "language":"python","path":"sub/","kind":"method"}
        result=owner.get(endpoint+mode,params=params)
        assert result.status_code==200
        payload=result.json()
        [hit]=payload["hits"] if mode=="/hybrid" else payload
        assert (hit["path"],hit["kind"])==("sub/a.py","method")
        if mode=="/hybrid":
            assert hit["lexical_rank"]==hit["semantic_rank"]==1
        absent=owner.get(endpoint+mode,params=params|{"path":"absent"}).json()
        assert (absent["hits"] if mode=="/hybrid" else absent)==[]


def test_repository_and_commit_isolation_pagination_and_citations(account,monkeypatch):
    monkeypatch.setattr(embeddings,"local_encoder",ConstantEncoder)
    names = ["alpha","beta","gamma"]
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([
        (f"root/{name}.py",f"def {name}():\n    return 'common'\n".encode()) for name in names]))
    owner,other = account("owner@example.org"),account("other@example.org")
    first = publish(owner)
    params = {"q":"common absent"}
    old = owner.get(first+"/hybrid",params=params).json()
    assert (old["total"],old["semantic_count"],old["lexical_count"]) == (3,3,3)
    assert owner.get(first+"/hybrid",params=params | {"offset":1,"limit":2}).json()["hits"] == old["hits"][1:]
    assert owner.get(first+"/hybrid",params=params | {"depth":1}).json()["total"] == 1
    names[:] = ["outsider"]
    second = publish(other)
    assert other.get(first+"/hybrid",params=params).status_code == 404
    assert owner.get(second+"/hybrid",params=params).status_code == 404
    wrong_version = first.replace("/versions/1/","/versions/2/")
    assert owner.get(wrong_version+"/hybrid",params=params).status_code == 404
    assert owner.get(first+"/hybrid",params=params).json() == old
    resolve = ingest.resolve
    monkeypatch.setattr(ingest,"resolve",lambda u,b:resolve(u,b) | {"sha":"b"*40})
    names[:] = ["newer"]
    latest = publish(owner)
    hit, = owner.get(latest+"/hybrid",params=params).json()["hits"]
    assert (hit["name"],hit["sha"],hit["lexical_rank"],hit["semantic_rank"]) == ("newer","b"*40,1,1)
    assert hit["github_url"].endswith("/"+"b"*40+"/newer.py#L2-L2")
    assert owner.get(first+"/hybrid",params=params).json() == old
