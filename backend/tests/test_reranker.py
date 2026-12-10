import socket
from pathlib import Path

import pytest

from app import embeddings, ingest, reranker, semantic, worker
from conftest import packed


class Scores:
    def __init__(self, values):
        self.values = values
        self.pairs = None

    def score(self, query, passages):
        self.pairs = [(query,p) for p in passages]
        return self.values


def test_top_ten_ties_tail_and_atomic_failure(monkeypatch):
    hits = [{"rank":i,"symbol_id":i,"github_url":f"link-{i}"} for i in range(1,14)]
    scorer = Scores([0,0,1,2,3,4,5,6,7,8])
    monkeypatch.setattr(reranker,"_load",lambda directory:scorer)
    passages = [f"text {i}" for i in range(10)]
    result,status = reranker.apply("query",hits,passages)
    assert status == "applied"
    assert scorer.pairs == [("query",p) for p in passages]
    assert [h["hybrid_rank"] for h in result] == [10,9,8,7,6,5,4,3,1,2,11,12,13]
    assert [h["rank"] for h in result] == list(range(1,14))
    assert [h["rank"] for h in hits] == list(range(1,14))
    assert reranker.apply("query",[],[]) == ([], "empty")
    for invalid in ([float("nan")]*10,[1]):
        scorer.values = invalid
        assert reranker.apply("query",hits,passages) == (hits, "failed")


def test_scoped_pairs_pagination_and_fallback(account,monkeypatch):
    client = account("demo@example.org")
    lines = b"export function inspectValue(input) {\n  const parsed = input;\n  return parsed;\n}"
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([
        ("root/one.js",lines),("root/two.js",b"function second() { return 2; }")]))
    class ConstantEncoder:
        def encode(self,texts):
            return [semantic.VECTOR.pack(1,*([0]*383)) for _ in texts]
    monkeypatch.setattr(embeddings,"local_encoder",ConstantEncoder)
    job = client.post("/api/v1/repositories",json={"url":"https://github.com/example/source"}).json()
    assert worker.run_one()
    repo = f"/api/v1/repositories/{job['repository_id']}"
    version = client.get(repo).json()["active_version"]
    path = f"{repo}/versions/{version}/symbols/hybrid"
    baseline = client.get(path,params={"q":"parsed"}).json()
    assert baseline["reranker"] == "disabled"
    old = baseline["hits"]
    assert old[0]["snippet"] != lines.decode()
    enabled = {"q":"parsed","rerank":"true"}
    missing = client.get(path,params=enabled).json()
    assert missing["reranker"] == "unavailable" and missing["hits"] == old
    scorer = Scores([0,1])
    monkeypatch.setattr(reranker,"_load",lambda directory:scorer)
    result = client.get(path,params=enabled).json()
    assert ("parsed","inspectValue\none.js\n"+lines.decode()) in scorer.pairs
    assert result["reranker"] == "applied"
    assert [h["symbol_id"] for h in result["hits"]] == [h["symbol_id"] for h in reversed(old)]
    for hit,original in zip(result["hits"],reversed(old),strict=True):
        for key in ("file_id","sha","github_url","start_line","end_line","snippet","rrf"):
            assert hit[key] == original[key]
    assert client.get(path,params=enabled|{"offset":1,"limit":1}).json()["hits"] == result["hits"][1:]
    def fail(*args):
        raise RuntimeError("inference interrupted")
    monkeypatch.setattr(scorer,"score",fail)
    failed = client.get(path,params=enabled).json()
    assert failed["hits"] == old and failed["reranker"] == "failed"
    assert account("other@example.org").get(path,params=enabled).status_code == 404


def test_provisioned_reranker_offline(monkeypatch):
    directory = Path(__file__).resolve().parents[2] / ".local" / "models" / reranker.REV
    if not (directory/reranker.GRAPH).exists():
        pytest.skip("Optional pinned reranker has not been provisioned")
    def offline(*args,**kwargs):
        pytest.fail("External socket access during local reranking")
    monkeypatch.setattr(socket.socket,"connect",offline)
    monkeypatch.setattr(socket,"getaddrinfo",offline)
    model = reranker._load(directory)
    passages = [embeddings.document("runLoop","benchmark.js",b"for (;;) {}"),
                embeddings.document("Foo","test.js",b"this.x = x;")]
    scores = model.score("benchmark loop",passages)
    assert len(scores) == 2 and all(map(reranker.math.isfinite,scores))
    assert scores == model.score("benchmark loop",passages)
