import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import httpx
import pytest

from app import embeddings, generation, ingest
from conftest import packed
from test_hybrid import publish

FILE = "def amber(value):\r\n    return value.strip()\r\n"


@pytest.fixture(autouse=True)
def memory_for_model(monkeypatch):
    monkeypatch.setattr(generation, "available_memory", lambda: 1024**3)


def test_low_memory_preserves_sources(monkeypatch):
    monkeypatch.setattr(generation, "available_memory", lambda: 200*1024**2)
    result = asyncio.run(generation.generate("why?", [{"snippet": "return 5"}], "", None))
    assert (result["status"], result["reason"]) == ("sources_only","low_memory")


def test_file_symbols_and_document_only_fallback(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([
        ("root/README.md",b"Install the amber package.\r\nRun amber locally.\r\n"),
        ("root/sample.py",FILE.encode())]))
    def no_encoder():
        raise embeddings.Unavailable("absent")
    monkeypatch.setattr(embeddings,"local_encoder",no_encoder)
    async def no_model(*args,**kwargs):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(httpx.AsyncClient,"post",no_model)
    owner=account("docs@example.org")
    other=account("separate@example.org")
    base=publish(owner).removesuffix("/symbols")
    files={f["path"]:f["id"] for f in owner.get(base+"/tree").json()}
    symbols=base+f"/files/{files['sample.py']}/symbols"
    [sym]=owner.get(symbols).json()
    assert (sym["name"],sym["start_line"],sym["end_line"])==("amber",1,2)
    assert other.get(symbols).status_code==404
    cid=owner.post(base+"/conversations").json()["id"]
    question={"question":"How do I install the amber package?", "request_id":str(uuid4())}
    turn=events(owner.post(base+f"/conversations/{cid}/messages",json=question))
    s=turn["sources"][0]
    assert (s["path"],s["start"],s["end"])==("README.md",1,2)
    assert s["snippet"]=="Install the amber package.\nRun amber locally."
    assert turn["reason"]=="model_unavailable"


def events(response):
    assert response.status_code == 200, response.text
    evidence, result = map(json.loads, response.text.splitlines())
    assert evidence["event"] == "evidence" and result["event"] == "result"
    assert evidence["sources"] == result["turn"]["sources"]
    return result["turn"]


def test_snapshot_chat_history_boundaries_and_retry(account, monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/one.py", FILE.encode()),
                                                               ("root/package.json",b'{"main":"one.py"}')]))
    def unavailable():
        raise embeddings.Unavailable("absent")
    monkeypatch.setattr(embeddings,"local_encoder",unavailable)
    owner, other = account("my@example.org"), account("other@example.org")
    base = publish(owner).removesuffix("/symbols")
    other_base = publish(other).removesuffix("/symbols")
    overview = owner.get(base+"/overview").json()
    assert overview["files"] == 2 and overview["symbols"] == 1
    assert overview["entrypoints"][0]["file"]["path"] == "one.py"
    file_id = overview["entrypoints"][0]["file"]["id"]
    chats = base+"/conversations"
    cid = owner.post(chats).json()["id"]
    url = f"{chats}/{cid}/messages"
    assert other.get(url).status_code == 404
    assert other.get(other_base+f"/conversations/{cid}/messages").status_code == 404
    body = {"question":"What does amber return?", "request_id":str(uuid4())}
    calls = []
    async def reply(self, url, json):
        assert url == generation.URL and json["model"] == generation.MODEL
        calls.append(url)
        return httpx.Response(200,request=httpx.Request("POST",url),json={"message":{"content":
            '{"line":%d}' % (2 if "def amber" in json["messages"][1]["content"] else 1)},"eval_count":10})
    monkeypatch.setattr(httpx.AsyncClient,"post",reply)
    turn = events(owner.post(url,json=body))
    assert turn["status"] == "answered" and turn["eval_count"] == 10
    cite = turn["citation"]
    assert cite["file_id"] == file_id and cite["github_url"].endswith("/"+"a"*40+"/one.py#L1-L2")
    canonical = owner.get(base+f"/files/{file_id}?start=1&end=2").json()
    assert all(canonical[k] == cite[k] for k in canonical)
    assert events(owner.post(url,json=body)) == turn
    assert len(calls) == 1 and owner.get(url).json() == [turn]
    assert owner.post(url,json={**body,"question":"Changed"}).status_code == 409
    unrelated = events(owner.post(url,json={"question":"PostgreSQL connection pool?", "request_id":str(uuid4())}))
    assert unrelated["status"] == "insufficient_evidence" and len(calls) == 1
    for selected, status in [({"file_id":file_id,"start":2,"end":2},200),
                             ({"file_id":file_id,"start":3,"end":3},422),
                             ({"file_id":file_id+100,"start":1,"end":1},404)]:
        res = owner.post(url,json={**body,"request_id":str(uuid4()),"selection":selected})
        assert res.status_code == status
        if status == 200:
            assert events(res)["sources"][0]["start"] == 2


@pytest.mark.parametrize("error,reason", [(httpx.ConnectError("down"),"model_unavailable"),
                                         (httpx.ReadTimeout("slow"),"timeout")])
def test_generation_failures_keep_search_available(monkeypatch,error,reason):
    async def fail(*args,**kwargs):
        raise error
    monkeypatch.setattr(httpx.AsyncClient,"post",fail)
    result = asyncio.run(generation.generate("why?",[{"path":"a","snippet":"def a(): pass"}],"",None))
    assert (result["status"],result["reason"]) == ("sources_only",reason)


@pytest.mark.parametrize("content",[
    {"source":0,"answer":"X","quote":"return"},
    {"source":True,"answer":"X","quote":"return"},
    {"source":1,"answer":"X","quote":"missing"},
    {"source":1,"answer":"https://fake.test/file","quote":"return"},
])
def test_unvalidated_answers_are_rejected(content):
    with pytest.raises(ValueError):
        generation.validated(content,[{"snippet":"return 17"}],None)


def test_whole_request_deadline_and_slot_released(monkeypatch):
    async def hang(*_,**__):
        await asyncio.sleep(5)
    monkeypatch.setattr(httpx.AsyncClient,"post",hang)
    monkeypatch.setattr(generation,"DEADLINE",0.05)
    result=asyncio.run(generation.generate("why",[{"path":"a","snippet":"return 1"}],"",None))
    assert result["reason"]=="timeout" and result["latency_ms"]<1000
    assert not generation.slot.locked()


def test_real_line_cannot_authorize_invented_answer(monkeypatch):
    async def unrelated_answer(self,url,**kwargs):
        return httpx.Response(200,request=httpx.Request("POST",url),json={
            "message":{"content":json.dumps({"answer":"invented","line":1})}})
    monkeypatch.setattr(httpx.AsyncClient,"post",unrelated_answer)
    result=asyncio.run(generation.generate("what?",[{"path":"a","snippet":"return value","start":1}],"",None))
    assert result["reason"]=="invalid_evidence" and "answer" not in result


def test_concurrent_duplicate_is_replayable(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([("root/code.py",FILE.encode())]))
    owner=account("retry@example.org")
    base=publish(owner).removesuffix("/symbols")
    file=owner.get(base+"/tree").json()[0]["id"]
    thread=owner.post(base+"/conversations").json()["id"]
    url=f"{base}/conversations/{thread}/messages"
    question={"question":"What does this do?", "request_id":str(uuid4()),
              "selection":{"file_id":file,"start":1,"end":2}}
    entered,release=Event(),Event()
    async def waiting(*_):
        entered.set()
        assert await asyncio.to_thread(release.wait,5)
        return {"status":"sources_only","reason":"timeout","latency_ms":20}
    monkeypatch.setattr(generation,"generate",waiting)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first=executor.submit(owner.post,url,json=question)
        try:
            assert entered.wait(5)
            assert owner.post(url,json=question).status_code==409
        finally:
            release.set()
        saved=events(first.result())
    assert events(owner.post(url,json=question))==saved
    assert owner.get(url).json()==[saved]



def test_support_rejects_wrong_identifier_and_partial_word_matches():
    from app.support import supported

    assert not supported("Where is client.refreshToken called?", "return client.accessToken")
    assert not supported("Where is the cache cleared?", "return cacheable")
    assert supported("Which line calls client.refreshToken?", "await client.refreshToken()")

def test_counter_direction_requires_matching_operation():
    from app.support import supported

    assert not supported("Where is pendingCount decremented?", "pendingCount++;")
    assert supported("Where is pendingCount decremented?", "pendingCount--;")


def test_steps_follow_real_syntax_and_pin_claims():
    from app.explanation import steps
    code = 'const note = "return token";\nfunction read(token) {\n  if (!token) { return null; }\n  return token;\n}'
    cite = dict(path="api.js",file_id=4,sha="a"*40,start=1,end=5,snippet=code)
    result = steps(code.encode(),"JavaScript",cite,"How does read handle a missing token?",
                   lambda path,start,end:f"{path}#L{start}-L{end}")
    assert any(s["text"]=="If (!token), return null." for s in result)
    for step in result:
        ref = step["citation"]
        assert ref["snippet"]=="\n".join(code.splitlines()[ref["start"]-1:ref["end"]])
        assert ref["github_url"]==f"api.js#L{ref['start']}-L{ref['end']}"
    sliced = dict(cite,start=1,end=1,snippet=code.splitlines()[0])
    assert all("statement returns" not in step["text"] for step in
               steps(code.encode(),"JavaScript",sliced,"return token",lambda *_:"link"))


def test_python_request_flow_cites_both_modules(account,monkeypatch):
    monkeypatch.setattr(ingest,"fetch_archive",lambda *_:packed([
        ("root/site/routes.py",b"from .accounts import accepts\n\ndef authorize(user):\n    return accepts(user)\n"),
        ("root/site/accounts.py",b"def accepts(user):\n    return user.active and user.verified\n")]))
    owner=account("flow@example.org")
    base=publish(owner).removesuffix("/symbols")
    cid=owner.post(base+"/conversations").json()["id"]
    turn=events(owner.post(base+f"/conversations/{cid}/messages",json={
        "question":"How does authorize check active and verified users?","request_id":str(uuid4())}))
    assert turn["answer_kind"]=="explanation"
    assert [s["citation"]["path"] for s in turn["steps"]]==["site/routes.py","site/accounts.py"]
    for step in turn["steps"]:
        ref=step["citation"]
        fetched=owner.get(base+f"/files/{ref['file_id']}?start={ref['start']}&end={ref['end']}").json()
        assert ref["snippet"]==fetched["snippet"] and ref["github_url"]==fetched["github_url"]
