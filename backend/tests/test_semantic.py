"""Exercise cache, isolation, and search contracts with a deterministic test encoder."""
import pytest
import socket
from pathlib import Path

from app import embeddings, ingest, semantic, worker
from app.db import connect
from conftest import packed

REPOS = "/api/v1/repositories"


class TestEncoder:
    __test__ = False

    def __init__(self):
        self.encoded = []

    def encode(self, texts):
        self.encoded.extend(texts)
        return [semantic.VECTOR.pack(*([1,0] if "ordinary" in text else [0,1]), *([0]*382))
                for text in texts]


def publish(client):
    job = client.post(REPOS,json={"url":"https://github.com/example/source"}).json()
    repo = f"{REPOS}/{job['repository_id']}"
    assert worker.run_one()
    version = client.get(repo).json()["active_version"]
    return f"{repo}/versions/{version}/symbols"


def test_missing_model_preserves_lexical_and_exact(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/main.js",b"function ordinary() {}")]))
    client = account("local@example.org")
    scope = publish(client)
    assert client.get(scope+"/semantic?q=ordinary").status_code == 503
    assert client.get(scope+"?name=ordinary").json()[0]["name"] == "ordinary"
    assert client.get(scope+"/keyword?q=ordinary").json()[0]["rank"] == 1
    assert account("stranger@example.org").get(scope+"/semantic?q=ordinary").status_code == 404


def test_cache_across_versions_and_search_citations(account,monkeypatch):
    encoder = TestEncoder()
    monkeypatch.setattr(embeddings,"local_encoder",lambda:encoder)
    data = [("root/main.js",b"function ordinary() { return 1; }\nfunction other() {}")]
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed(data))
    client = account("owner@example.org")
    first = publish(client)
    assert client.post(first+"/semantic/index").json()["encoded"] == 2
    assert "ordinary\nmain.js\nfunction ordinary() { return 1; }" in encoder.encoded
    assert client.post(first+"/semantic/index").json()["encoded"] == 0
    hits = client.get(first+"/semantic?q=ordinary").json()
    assert [(h["name"],h["cosine"]) for h in hits] == [("ordinary",1.0),("other",0.0)]
    assert hits[0]["github_url"].endswith("/"+"a"*40+"/main.js#L1-L1")
    assert hits[0]["snippet"] == "function ordinary() { return 1; }"
    assert client.get(first+"/semantic?q=ordinary&limit=1&offset=1").json() == hits[1:]
    resolve = ingest.resolve
    monkeypatch.setattr(ingest,"resolve",lambda u,b:resolve(u,b) | {"sha":"b"*40})
    data[0] = ("root/main.js",b"function ordinary() { return 1; }\nfunction changed() {}")
    second = publish(client)
    assert client.post(second+"/semantic/index").json()["encoded"] == 1
    assert [h["name"] for h in client.get(second+"/semantic?q=ordinary").json()] == ["ordinary","changed"]
    assert client.get(first+"/semantic?q=ordinary").json() == hits
    stranger = account("stranger@example.org")
    assert stranger.post(first+"/semantic/index").status_code == 404
    assert stranger.get(first+"/semantic?q=ordinary").status_code == 404
    third = publish(stranger)
    assert stranger.post(third+"/semantic/index").json()["encoded"] == 2
    monkeypatch.setattr(embeddings,"MODEL","test-new-revision")
    assert client.post(first+"/semantic/index").json()["encoded"] == 2
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0] == 7


def test_interrupted_encoding_is_retryable(account,monkeypatch):
    client = account("reader@example.org")
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/a.py",b"def test(): pass")]))
    scope = publish(client)
    encoder = TestEncoder()
    monkeypatch.setattr(embeddings,"local_encoder",lambda:encoder)
    with monkeypatch.context() as patch:
        def interrupted(texts):
            raise RuntimeError("interrupted")
        patch.setattr(encoder,"encode",interrupted)
        with pytest.raises(RuntimeError,match="interrupted"):
            client.post(scope+"/semantic/index")
    assert client.post(scope+"/semantic/index").json()["encoded"] == 1


def test_provisioned_model_repeats_offline(account,monkeypatch):
    # The ordinary regression suite can also run on a laptop without the optional artifacts.
    directory = Path(__file__).resolve().parents[2] / ".local" / "models" / embeddings.REV
    if not (directory / embeddings.GRAPH).is_file():
        pytest.skip("Provision the approved local model to run the offline inference check.")
    connect_socket, resolve = socket.socket.connect, socket.getaddrinfo
    loopback = {"127.0.0.1","::1","localhost"}
    def offline_connect(sock,address):
        if not isinstance(address,tuple) or address[0] not in loopback:
            pytest.fail("Unexpected external connection during local inference")
        return connect_socket(sock,address)
    def offline_dns(host,*args,**kwargs):
        if host not in loopback:
            pytest.fail("Unexpected external DNS lookup during local inference")
        return resolve(host,*args,**kwargs)
    monkeypatch.setattr(socket.socket,"connect",offline_connect)
    monkeypatch.setattr(socket,"getaddrinfo",offline_dns)
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([
        ("root/main.js",b"function isPlainObject(value) { return Object.getPrototypeOf(value) === null; }")
    ]))
    monkeypatch.setattr(embeddings,"local_encoder",lambda:embeddings._load(directory))
    client = account("offline@example.org")
    scope = publish(client)
    query = {"q":"Which function checks whether a value is an ordinary JavaScript object?"}
    assert client.post(scope+"/semantic/index").json()["encoded"] == 1
    hits = client.get(scope+"/semantic",params=query).json()
    assert hits[0]["name"] == "isPlainObject"
    assert -1.00001 <= hits[0]["cosine"] <= 1.00001
    assert client.get(scope+"/semantic",params=query).json() == hits
    assert client.post(scope+"/semantic/index").json()["encoded"] == 0
