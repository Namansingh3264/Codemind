import asyncio
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import quote

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import embeddings, hybrid, ingest, keyword, reranker, semantic, symbols
from .db import ROOT, connect
from .filters import SymbolFilters

Filters = Annotated[SymbolFilters, Depends()]

@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(symbols.backfill)
    yield


app = FastAPI(title="CodeMind Local", version="0.2", docs_url=None, redoc_url=None, lifespan=lifespan)
render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME")
hosts = ["127.0.0.1", "localhost"]
origins = {"http://localhost:8000", "http://127.0.0.1:8000"}
if render_host:
    hosts.append(render_host)
    origins = {"https://" + render_host}
app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
P = "/api/v1"
R = P + "/repositories/{repo}"
V = R + "/versions/{version}"
COOKIE = "codemind_session"
hasher = PasswordHasher()
throttle = deque()
throttle_lock = threading.Lock()


@app.middleware("http")
async def local_requests(request: Request, call_next):
    started = time.perf_counter()
    if request.method not in ("GET","HEAD","OPTIONS"):
        origin = request.headers.get("origin")
        if origin is not None and origin not in origins:
            return JSONResponse({"detail":"Untrusted origin."}, status_code=403)
        if request.headers.get("X-CodeMind-Request") != "1":
            return JSONResponse({"detail":"Missing local request header."}, status_code=403)
    response = await call_next(request)
    if response.status_code >= 400:
        route = request.scope.get("route")
        logging.getLogger("uvicorn.error").info(json.dumps({"event":"request_error","method":request.method,
            "route":getattr(route,"path","unknown"),"status":response.status_code,
            "elapsed_ms":round(1000*(time.perf_counter()-started),2)}))
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith(P):
        response.headers["Cache-Control"] = "no-store"
    return response


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=10, max_length=128)


class ImportRequest(BaseModel):
    url: str = Field(max_length=240)
    branch: str | None = Field(default=None, max_length=255)


def auth_limit():
    with throttle_lock:
        now = time.monotonic()
        while throttle and throttle[0] < now-60:
            throttle.popleft()
        if len(throttle) >= 30:
            raise HTTPException(429,"Try again in one minute.")
        throttle.append(now)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def session(db, uid, response):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires <= unixepoch()")
    db.execute("INSERT INTO sessions VALUES(?,?,unixepoch()+86400)",(digest(token),uid))
    response.set_cookie(COOKIE, token, max_age=86400, httponly=True, secure=bool(render_host), samesite="strict",path="/")


def user(request: Request):
    with connect() as db:
        row = db.execute("""SELECT u.id,u.email FROM users u JOIN sessions s ON s.user_id=u.id
                            WHERE s.digest=? AND s.expires>unixepoch()""",
                         (digest(request.cookies.get(COOKIE,"")),)).fetchone()
        if not row:
            raise HTTPException(401,"Sign in locally.")
        return dict(row)


User = Annotated[dict, Depends(user)]


@app.post(P + "/auth/register",status_code=201)
def register(body: Credentials, response: Response):
    auth_limit()
    password_hash = hasher.hash(body.password)
    with connect(write=True) as db:
        try:
            uid = db.execute("INSERT INTO users(email,password_hash) VALUES(?,?)",
                             (body.email.lower(),password_hash)).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409,"Account already exists.")
        session(db,uid,response)
    return {"id":uid,"email":body.email.lower()}


@app.post(P + "/auth/login")
def login(body: Credentials, response: Response):
    auth_limit()
    with connect() as db:
        row = db.execute("SELECT * FROM users WHERE email=?",(body.email.lower(),)).fetchone()
        try:
            if not row or not hasher.verify(row["password_hash"],body.password):
                raise VerifyMismatchError()
        except VerifyMismatchError:
            raise HTTPException(401,"Invalid credentials.")
        session(db,row["id"],response)
        return {"id":row["id"],"email":row["email"]}


@app.post(P + "/auth/logout",status_code=204)
def logout(request: Request, response: Response, who: User):
    with connect(write=True) as db:
        db.execute("DELETE FROM sessions WHERE digest=?",(digest(request.cookies[COOKIE]),))
    response.delete_cookie(COOKIE)


@app.get(P + "/auth/me")
def me(who: User):
    return who


def owned(db, repo, who):
    row = db.execute("SELECT * FROM repositories WHERE id=? AND owner_id=?",(repo,who["id"])).fetchone()
    if not row:
        raise HTTPException(404,"Repository unavailable.")
    return dict(row)


def public_info(url, branch):
    try:
        return ingest.resolve(url, branch)
    except ingest.ImportIssue as exc:
        raise HTTPException(422,str(exc))


@app.post(P + "/repository-preview")
def preview(body: ImportRequest, who: User):
    return public_info(body.url, body.branch)


def submit(url, branch, who, response, expected=None):
    info = public_info(url, branch)
    with connect(write=True) as db:
        if expected:
            original = owned(db,expected,who)
            if info["github_id"] != original["github_id"]:
                raise HTTPException(409,"Repository identity changed.")
        repo = db.execute("""INSERT INTO repositories(owner_id,github_id,name,branch,description,stars)
                             VALUES(?,?,?,?,?,?) ON CONFLICT(owner_id,github_id,branch) DO UPDATE
                             SET name=excluded.name,stars=excluded.stars,description=excluded.description
                             RETURNING id""",(who["id"],info["github_id"],info["name"],info["branch"],
                                             info["description"],info["stars"])).fetchone()[0]
        live = db.execute("SELECT * FROM jobs WHERE repo_id=? AND status IN ('queued','running')",(repo,)).fetchone()
        if live:
            if live["sha"] != info["sha"] or live["profile"] != ingest.PROFILE:
                raise HTTPException(409,"Another snapshot is indexing. Retry after completion.")
            job, status = live["id"],live["status"]
        else:
            ready = db.execute("SELECT id FROM versions WHERE repo_id=? AND sha=? AND profile=?",
                               (repo,info["sha"],ingest.PROFILE)).fetchone()
            if ready:
                db.execute("UPDATE repositories SET active_version=? WHERE id=?",(ready[0],repo))
                return {"repository_id":repo,"version_id":ready[0],"sha":info["sha"],"status":"ready"}
            job = db.execute("INSERT INTO jobs(repo_id,sha,profile,status) VALUES(?,?,?,'queued')",
                             (repo,info["sha"],ingest.PROFILE)).lastrowid
            status = "queued"
    response.status_code = 202
    return {"repository_id":repo,"job_id":job,"sha":info["sha"],"status":status}


@app.post(P + "/repositories")
def add(body: ImportRequest, response: Response, who: User):
    return submit(body.url,body.branch,who,response)


@app.post(R + "/reindex")
def reindex(repo: int, response: Response, who: User):
    with connect() as db:
        row = owned(db,repo,who)
    return submit("https://github.com/"+row["name"],row["branch"],who,response,repo)


@app.get(P + "/repositories")
def listing(who: User):
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM repositories WHERE owner_id=? ORDER BY id DESC",(who["id"],))]


@app.get(R)
def details(repo: int, who: User):
    with connect() as db:
        return owned(db,repo,who)


@app.delete(R,status_code=204)
def remove(repo: int, who: User):
    with connect(write=True) as db:
        owned(db,repo,who)
        for version in db.execute("SELECT id FROM versions WHERE repo_id=?", (repo,)).fetchall():
            keyword.drop(db, version["id"])
        db.execute("DELETE FROM repositories WHERE id=?",(repo,))


@app.get(R + "/jobs/{job}")
def job_info(repo: int, job: int, who: User):
    with connect() as db:
        owned(db,repo,who)
        row = db.execute("""SELECT id,sha,status,progress,attempts,error,version_id FROM jobs
                            WHERE repo_id=? AND id=?""",(repo,job)).fetchone()
        if not row:
            raise HTTPException(404,"Job unavailable.")
        return dict(row)


@app.get(R + "/jobs/{job}/events")
def events(repo: int, job: int, who: User):
    job_info(repo,job,who)
    async def feed():
        while True:
            state = job_info(repo,job,who)
            yield "data: " + json.dumps(state) + "\n\n"
            if state["status"] in ("ready","failed"):
                break
            await asyncio.sleep(0.5)
    return StreamingResponse(feed(),media_type="text/event-stream")


@app.get(R + "/versions")
def versions(repo: int, who: User):
    with connect() as db:
        owned(db,repo,who)
        return [dict(r) | {"skipped":json.loads(r["skipped"])} for r in db.execute(
            "SELECT * FROM versions WHERE repo_id=? ORDER BY id DESC",(repo,))]


def version_row(db, repo, version, who):
    workspace = owned(db,repo,who)
    row = db.execute("SELECT sha FROM versions WHERE id=? AND repo_id=?",(version,repo)).fetchone()
    if not row:
        raise HTTPException(404,"Version unavailable.")
    return workspace,row["sha"]


@app.get(V + "/tree")
def tree(repo: int, version: int, who: User):
    with connect() as db:
        version_row(db,repo,version,who)
        return [dict(r) for r in db.execute("""SELECT id,path,language,line_count,sha256 FROM files
                                               WHERE version_id=? ORDER BY path""",(version,))]


def permalink(repository, sha, path, start, end):
    return f"https://github.com/{repository}/blob/{sha}/{quote(path)}#L{start}-L{end}"


@app.get(V + "/symbols")
def search_symbols(repo: int, version: int, who: User, name: str = Query(min_length=1),
                   offset: int = Query(0,ge=0), limit: int = Query(20,ge=1,le=50), filters: Filters = SymbolFilters()):
    with connect() as db:
        workspace, sha = version_row(db,repo,version,who)
        clause, values = filters.predicates()
        rows = db.execute(f"""SELECT f.id AS file_id,f.path,s.name,s.kind,
                                    s.start_line,s.end_line,
                                    substr(f.source,s.start_byte+1,s.end_byte-s.start_byte) AS snippet
                             FROM files f JOIN symbols s ON s.file_id=f.id
                             WHERE f.version_id=? AND s.name=?{clause}
                             ORDER BY f.path,s.start_byte,s.end_byte LIMIT ? OFFSET ?""",
                          (version,name,*values,limit,offset))
        return [dict(r) | {"sha":sha, "snippet":r["snippet"].decode(),
                "github_url":permalink(workspace["name"],sha,r["path"],r["start_line"],r["end_line"])}
                for r in rows]


@app.get(V + "/symbols/keyword")
def keyword_symbols(repo: int, version: int, who: User, q: str = Query(min_length=1,max_length=256),
                    offset: int = Query(0,ge=0), limit: int = Query(20,ge=1,le=50), filters: Filters = SymbolFilters()):
    with connect() as db:
        db.execute("BEGIN")
        workspace, sha = version_row(db,repo,version,who)
        hits = keyword.search(db,version,q,offset,limit,filters=filters)
        for hit in hits:
            hit["sha"] = sha
            hit["github_url"] = permalink(workspace["name"],sha,hit["path"],hit["start_line"],hit["end_line"])
        return hits


def scoped_encoder(repo, version, who):
    with connect() as db:
        version_row(db,repo,version,who)
    return embeddings.local_encoder()


@app.exception_handler(embeddings.Unavailable)
async def model_unavailable(request: Request, exc: embeddings.Unavailable):
    return JSONResponse({"detail":str(exc)}, status_code=503)


def semantic_query_vector(repo, version, who, q):
    encoder = scoped_encoder(repo,version,who)
    semantic.prepare(repo,version,who["id"],encoder)
    return encoder.encode([q])[0]


@app.post(V + "/symbols/semantic/index")
def index_embeddings(repo: int, version: int, who: User):
    encoder = scoped_encoder(repo,version,who)
    encoded = semantic.prepare(repo,version,who["id"],encoder)
    return {"encoded":encoded,"model":embeddings.MODEL}


@app.get(V + "/symbols/semantic")
def semantic_symbols(repo: int, version: int, who: User, q: str = Query(min_length=1,max_length=256),
                     offset: int = Query(0,ge=0), limit: int = Query(20,ge=1,le=50), filters: Filters = SymbolFilters()):
    query_vector = semantic_query_vector(repo,version,who,q)
    with connect() as db:
        db.execute("BEGIN")
        workspace, sha = version_row(db,repo,version,who)
        hits = semantic.search(db,repo,version,query_vector,offset,limit,filters)
        for hit in hits:
            hit["sha"] = sha
            hit["github_url"] = permalink(workspace["name"],sha,hit["path"],hit["start_line"],hit["end_line"])
        return hits


@app.get(V + "/symbols/hybrid")
def hybrid_symbols(repo: int, version: int, who: User, q: str = Query(min_length=1,max_length=256),
                   offset: int = Query(0,ge=0), limit: int = Query(20,ge=1,le=50),
                   depth: int = Query(20,ge=1,le=50), rerank: bool = False, filters: Filters = SymbolFilters()):
    fallback = None
    started = time.perf_counter()
    try:
        vector = semantic_query_vector(repo,version,who,q)
    except embeddings.Unavailable:
        vector = None
        fallback = "embedding_model_unavailable"
    encoded = time.perf_counter()
    with connect() as db:
        db.execute("BEGIN")
        workspace, sha = version_row(db,repo,version,who)
        lexical = keyword.search(db,version,q,0,depth,partial=True,filters=filters)
        dense = semantic.search(db,repo,version,vector,0,depth,filters) if vector is not None else []
        ordered = hybrid.fuse(lexical,dense)
        if rerank:
            passages = reranker.documents(db,version,ordered)
    status = "disabled"
    retrieved = time.perf_counter()
    if rerank:
        ordered,status = reranker.apply(q,ordered,passages)
    logging.getLogger("uvicorn.error").info(json.dumps({"event":"hybrid_search","version":version,
        "embedding_ms":round(1000*(encoded-started),2),"retrieval_ms":round(1000*(retrieved-encoded),2),
        "rerank_ms":round(1000*(time.perf_counter()-retrieved),2),"reranker":status,
        "lexical":len(lexical),"semantic":len(dense)}))
    hits = ordered[offset:offset+limit]
    for hit in hits:
        hit["sha"] = sha
        hit["github_url"] = permalink(workspace["name"],sha,hit["path"],hit["start_line"],hit["end_line"])
    return {"hits":hits, "total":len(ordered), "lexical_count":len(lexical),
            "semantic_count":len(dense), "fallback":fallback, "sha":sha, "reranker":status}


@app.get(V + "/files/{file}")
def source(repo: int, version: int, file: int, who: User,
           start: int = Query(1,ge=1), end: int | None = Query(None,ge=1)):
    with connect() as db:
        workspace,sha = version_row(db,repo,version,who)
        row = db.execute("SELECT * FROM files WHERE id=? AND version_id=?",(file,version)).fetchone()
        if not row:
            raise HTTPException(404,"File unavailable.")
    lines = ingest.line_bytes(row["source"])
    if not lines and start == 1 and end is None:
        return {"path":row["path"],"sha":sha,"start":None,"end":None,"snippet":"","github_url":None}
    end = end if end is not None else min(len(lines),start+199)
    if end < start or end > len(lines) or end-start >= 200:
        raise HTTPException(422,"Select up to 200 existing lines.")
    url = permalink(workspace["name"],sha,row["path"],start,end)
    return {"path":row["path"],"sha":sha,"start":start,"end":end,
            "snippet":b"\n".join(lines[start-1:end]).decode(),"github_url":url}


@app.get("/health")
def health():
    with connect() as db:
        return {"status":"ok","schema":db.execute("SELECT version_num FROM alembic_version").fetchone()[0]}


from . import workspace
workspace.install(app, V, User, version_row, source, hybrid_symbols, permalink)

dist = ROOT / "frontend/dist"
if dist.is_dir():
    app.mount("/",StaticFiles(directory=dist,html=True),name="workspace")
