"""Snapshot overview, evidence-first chat and persistent conversations."""
import asyncio
import json
import re
import time
from pathlib import PurePosixPath
from uuid import UUID
from weakref import WeakValueDictionary

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from . import explanation, generation, keyword, python_facts
from .db import connect
from .support import operation_patterns, retrieval_query, terms as code_terms


class Selection(BaseModel):
    file_id: int = Field(gt=0)
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def bounded(self):
        if not self.start <= self.end < self.start + 40:
            raise ValueError("Choose up to 40 consecutive lines.")
        return self


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=256, pattern=r"\S")
    request_id: UUID
    selection: Selection | None = None


def conversation(db, version, cid):
    if not db.execute("SELECT 1 FROM conversations WHERE id=? AND version_id=?", (cid, version)).fetchone():
        raise HTTPException(404, "Conversation unavailable.")


def serialized(row):
    return {"question": row["question"], "request_id": row["request_id"], **json.loads(row["result"])}


STOP = set("a an are as at be by can check checks code defined does explain file for from function how i in is it its me of on or ordinary return returns show that the these this to value what when where whether which why with".split())


def addresses(question, evidence):
    words = set(re.findall(r"[a-z0-9]+", question.lower())) - STOP
    if not words:
        return False
    text = " ".join(s["path"]+" "+s["snippet"] for s in evidence).lower()
    return any(len(w) > 2 and w in text for w in words)


def install(app, prefix, User, version_row, source, hybrid, permalink):
    base = prefix + "/conversations"
    # One launcher owns the API loop. The request body stays alive until its stream ends.
    in_progress = WeakValueDictionary()

    @app.get(prefix + "/files/{file}/symbols")
    def file_symbols(repo: int, version: int, file: int, who: User):
        with connect() as db:
            version_row(db, repo, version, who)
            if not db.execute("SELECT 1 FROM files WHERE id=? AND version_id=?", (file,version)).fetchone():
                raise HTTPException(404,"File unavailable.")
            return [dict(r) for r in db.execute("""SELECT id,name,kind,start_line,end_line FROM symbols
                    WHERE file_id=? ORDER BY start_byte,id""", (file,))]

    @app.get(prefix + "/overview")
    def overview(repo: int, version: int, who: User):
        with connect() as db:
            space, sha = version_row(db, repo, version, who)
            files = [dict(x) for x in db.execute(
                "SELECT id,path,language,line_count FROM files WHERE version_id=? ORDER BY path", (version,))]
            count = db.execute("SELECT count(*) FROM symbols JOIN files ON files.id=symbols.file_id WHERE version_id=?",
                               (version,)).fetchone()[0]
            skipped = json.loads(db.execute("SELECT skipped FROM versions WHERE id=?", (version,)).fetchone()[0])
        languages = {}
        for f in files:
            languages[f["language"]] = languages.get(f["language"], 0) + 1
        # Named manifest entry points are verified against indexed files before linking.
        by_path = {f["path"]: f for f in files}
        manifests = [f for f in files if PurePosixPath(f["path"]).name in
                     {"package.json", "pyproject.toml", "requirements.txt", "Dockerfile", "Cargo.toml"}]
        entrypoints, dependencies = [], []
        if "package.json" in by_path:
            with connect() as db:
                row = db.execute("SELECT source FROM files WHERE version_id=? AND path='package.json'", (version,)).fetchone()
            try:
                config = json.loads(row[0])
                if isinstance(config, dict):
                    for key in ("main", "module", "exports"):
                        value = config.get(key)
                        if isinstance(value, str) and value.removeprefix("./") in by_path:
                            entrypoints.append({"key": key, "file": by_path[value.removeprefix("./")]})
                    deps = config.get("dependencies", {})
                    if isinstance(deps, dict):
                        dependencies = sorted(deps)[:100]
            except (ValueError, RecursionError):
                pass
        return {"name": space["name"], "description": space["description"], "branch": space["branch"],
                "stars": space["stars"], "sha": sha, "files": len(files), "symbols": count,
                "languages": languages, "skipped": skipped, "manifests": manifests, "entrypoints": entrypoints,
                "dependencies": dependencies, "test_files": [f for f in files if "test" in f["path"].lower()][:50]}

    @app.post(base, status_code=201)
    def create(repo: int, version: int, who: User):
        with connect(write=True) as db:
            version_row(db, repo, version, who)
            cid = db.execute("INSERT INTO conversations(version_id,title) VALUES(?,'New conversation')", (version,)).lastrowid
        return {"id": cid}

    @app.get(base)
    def conversations(repo: int, version: int, who: User):
        with connect() as db:
            version_row(db, repo, version, who)
            return [dict(r) for r in db.execute(
                "SELECT id,title FROM conversations WHERE version_id=? ORDER BY id DESC LIMIT 100", (version,))]

    @app.get(base + "/{cid}/messages")
    def history(repo: int, version: int, cid: int, who: User):
        with connect() as db:
            version_row(db, repo, version, who)
            conversation(db, version, cid)
            return [serialized(x) for x in db.execute("""SELECT * FROM (SELECT * FROM turns WHERE
                    conversation_id=? ORDER BY id DESC LIMIT 100) ORDER BY id""", (cid,))]

    def evidence(repo, version, who, body, previous):
        if body.selection:
            selection = body.selection
            spans = [(selection.file_id, selection.start, selection.end)]
        else:
            query = body.question
            if previous and re.search(r"\b(it|that|this|those|they)\b", query, re.I):
                query = (query + " " + previous)[:256]
            expanded = retrieval_query(query)
            hits = hybrid(repo, version, who, expanded, 0, 10, 20, False)["hits"]
            identifiers = set(re.findall(r"\w+",query.casefold()))
            hits.sort(key=lambda h: h["name"].casefold() not in identifiers)
            named = {}
            spans = []
            for h in hits:
                first, last = h.get("symbol_start_line",h["start_line"]), h.get("symbol_end_line",h["end_line"])
                # Inspect the lexical match and its body, even when it occurs deep in a symbol.
                if last-first >= 180:
                    first = max(first, h["start_line"]-60)
                span = (h["file_id"],first,min(last,first+179))
                spans.append(span)
                if h["name"].casefold() in identifiers:
                    named[span] = h["name"]
            terms = set(re.findall(r"[a-z0-9]+",expanded.lower())) - STOP
            with connect() as db:
                fallback = keyword.source_windows(db,version,terms)
            documentation = terms & {"readme","install","configuration","package","dependencies","license"}
            if documentation:
                named.clear()
            if not any(h["lexical_rank"] for h in hits) or documentation:
                spans = fallback + spans
            else:
                spans += fallback
        sources, budget = [], 1500
        candidates = []
        seen = set()
        anchors = code_terms(body.question)
        patterns = operation_patterns(body.question)
        for file_id, start, end in spans:
            if not body.selection and (file_id,start,end) in seen:
                continue
            seen.add((file_id,start,end))
            excerpt = source(repo, version, file_id, who, start, end)
            raw = excerpt["snippet"].split("\n")
            if body.selection:
                focus = 0
                score = 0
            else:
                matches = [len(code_terms(line) & anchors) + 3 * sum(bool(re.search(p, line)) for p in patterns) for line in raw]
                if not documentation:
                    for i,line in enumerate(raw):
                        if matches[i] and re.search(r"\b(return|await|raise|throw|if)\b|\w+\s*\([^)]*\)|\w+\s*=(?!=)",line):
                            matches[i] += 1
                focus = max(range(len(raw)), key=lambda i: (matches[i], sum(matches[max(0,i-2):i+3])))
                nearby = "\n".join(raw[max(0,focus-3):focus+7])
                score = matches[focus] + len(code_terms(nearby) & anchors)
                if not documentation and PurePosixPath(excerpt["path"]).suffix in {".py",".js",".ts",".tsx",".jsx",".mjs",".cjs"}:
                    score += 2
                    path = excerpt["path"].lower()
                    if not anchors & {"test","fixture","sample","example","benchmark"} and re.search(
                            r"(^|[./_\-])(tests?|spec|examples?|benchmarks?)([./_\-]|$)|\.d\.ts$",path):
                        score -= 4
                if (file_id,start,end) in named:
                    score += 4
            first = min(max(0, focus - 3), max(0, len(raw) - 10))
            window = raw[first:first+10] if not body.selection else raw
            subject = None if body.selection else named.get((file_id,start,end))
            candidates.append((score, file_id, start+first, window, subject))
        candidates.sort(key=lambda item: -item[0])
        for _, file_id, start, window, subject in candidates:
            if len(sources) == 2:
                break
            lines, used = [], 0
            for line in window:
                if used + len(line.encode()) + 1 > (min(950,budget) if not body.selection else budget):
                    break
                lines.append(line)
                used += len(line.encode()) + 1
            if not lines or not any(s.strip() for s in lines):
                continue
            clipped = source(repo, version, file_id, who, start, start+len(lines)-1)
            if not any(s["file_id"] == file_id and
                       max(0,min(s["end"],clipped["end"])-max(s["start"],start)+1) >= len(lines)*0.6
                       for s in sources):
                item = {"file_id": file_id, **clipped}
                if subject:
                    item["symbol"] = subject
                sources.append(item)
                budget -= used
        return sources

    @app.post(base + "/{cid}/messages")
    async def ask(repo: int, version: int, cid: int, body: Question, who: User):
        rid = str(body.request_id)
        selection = body.selection.model_dump_json() if body.selection else "null"
        def replay(row):
            if row["question"] != body.question or row["selection"] != selection:
                raise HTTPException(409, "Request ID already used for another question.")
            return serialized(row)
        with connect() as db:
            space, sha = version_row(db, repo, version, who)
            conversation(db, version, cid)
            existing = db.execute("SELECT * FROM turns WHERE conversation_id=? AND request_id=?", (cid,rid)).fetchone()
            saved = replay(existing) if existing else None
            prior = db.execute("SELECT question FROM turns WHERE conversation_id=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
        key = (cid,rid)
        if not saved:
            if key in in_progress:
                raise HTTPException(409,"This request is in progress. Reopen the conversation or retry shortly.")
            in_progress[key] = body
        previous = prior[0] if prior else ""
        started = time.perf_counter()
        facts = []
        try:
            sources = saved["sources"] if saved else await asyncio.to_thread(evidence,repo,version,who,body,previous)
            if not saved and not body.selection:
                def read(file_id,first,last):
                    return {"file_id":file_id,**source(repo,version,file_id,who,first,last)}
                facts = await asyncio.to_thread(python_facts.find,version,body.question,sources,read)
                if facts:
                    sources = [step["citation"] for step in facts]
        except BaseException:
            if not saved:
                in_progress.pop(key,None)
            raise
        retrieval_ms = round(1000*(time.perf_counter()-started),2)

        async def events():
            yield json.dumps({"event": "evidence", "sources": sources}) + "\n"
            if saved:
                result = saved
            else:
                relevant = body.selection or addresses(body.question, sources) or (
                    previous and re.search(r"\b(it|that|this|those|they)\b",body.question,re.I) and addresses(previous,sources))
                def link(path, start, end):
                    return permalink(space["name"],sha,path,start,end)
                if facts:
                    outcome = {"status":"answered","answer_kind":"explanation","steps":facts,
                               "answer":"\n".join(s["text"] for s in facts),"latency_ms":0}
                else:
                    outcome = await generation.generate(body.question, sources if relevant else [], previous, link)
                if outcome.get("answer_kind") == "extract":
                    cite = outcome["citation"]
                    with connect() as db:
                        file = db.execute("SELECT source,language FROM files WHERE id=? AND version_id=?",
                                          (cite["file_id"],version)).fetchone()
                    steps = explanation.steps(file["source"],file["language"],cite,body.question,link)
                    if steps:
                        outcome.update(answer_kind="explanation",steps=steps,
                                       answer="\n".join(step["text"] for step in steps))
                result = {**outcome,"sources":sources,"retrieval_ms":retrieval_ms}
                with connect(write=True) as db:
                    conversation(db,version,cid)
                    db.execute("""INSERT INTO turns(conversation_id,request_id,question,selection,result)
                                  VALUES(?,?,?,?,?) ON CONFLICT(conversation_id,request_id) DO NOTHING""",
                               (cid,rid,body.question,selection,json.dumps(result)))
                    db.execute("UPDATE conversations SET title=? WHERE id=? AND title='New conversation'",
                               (body.question[:80],cid))
                    result = replay(db.execute("SELECT * FROM turns WHERE conversation_id=? AND request_id=?",
                                               (cid,rid)).fetchone())
            yield json.dumps({"event":"result","turn":result}) + "\n"
        async def stream():
            try:
                async for event in events():
                    yield event
            finally:
                if not saved:
                    in_progress.pop(key,None)
        return StreamingResponse(stream(), media_type="application/x-ndjson")

