"""Repeatable evaluation on a restored SQLite copy with all external socket connections denied."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import statistics
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from fastapi.testclient import TestClient
from app import embeddings, ingest, main, semantic
from app.db import connect, database


def fixed_index(version, encoder):
    windows = []
    with connect() as db:
        files = db.execute("""SELECT path,source FROM files WHERE version_id=? AND language IN
                           ('JavaScript','TypeScript','Python') ORDER BY path""",(version,))
        for path, data in files:
            lines = ingest.line_bytes(data)
            for i in range(0,len(lines),12):
                part = lines[i:i+12]
                windows.append({"path":path,"start_line":i+1,"end_line":i+len(part),
                                "text":path+"\n"+b"\n".join(part).decode()})
    for i in range(0,len(windows),8):
        batch = windows[i:i+8]
        for w,vec in zip(batch,encoder.encode([s["text"] for s in batch]),strict=True):
            w["vec"] = semantic.VECTOR.unpack(vec)
    return windows


def summarize(rows, split):
    group = [r for r in rows if "ranks" in r and (split=="all" or r["split"]==split)]
    result = {}
    for method in group[0]["ranks"]:
        ranks = [r["ranks"][method] for r in group]
        # A case has one labeled target. A missing top-five target contributes zero.
        result[method] = {"n":len(group),"top1":ranks.count(1),
                          "recall@5":round(sum(bool(r) for r in ranks)/len(group),4),
                          "precision@5":round(sum(bool(r) for r in ranks)/(5*len(group)),4),
                          "mrr@5":round(statistics.mean(1/r if r else 0 for r in ranks),4)}
    return result


def evaluate(cases,chat,generation_only=False):
    encoder = None if generation_only else embeddings.local_encoder()
    rows = []
    with TestClient(main.app,base_url="http://localhost:8000",headers={"X-CodeMind-Request":"1"}) as client:
        for name,sha in cases["snapshots"].items():
            with connect(write=True) as db:
                snapshot = db.execute("""SELECT r.id,v.id,r.owner_id FROM repositories r JOIN versions v
                    ON v.repo_id=r.id WHERE r.name=? AND v.sha=? ORDER BY r.id LIMIT 1""",
                    ("sindresorhus/"+name,sha)).fetchone()
                if not snapshot:
                    raise SystemExit("Import the pinned snapshot for "+name+" first.")
                repo,version,owner=snapshot
                token = secrets.token_urlsafe(32)
                db.execute("INSERT INTO sessions VALUES(?,?,unixepoch()+3600)",(main.digest(token),owner))
            client.cookies.set(main.COOKIE,token)
            base=f"/api/v1/repositories/{repo}/versions/{version}"
            windows=[] if generation_only else fixed_index(version,encoder)
            for case in (c for c in cases["cases"] if c["repo"]==name):
                row={**case}
                query=case["question"]
                if not generation_only and not case.get("unsupported"):
                    qvec=semantic.VECTOR.unpack(encoder.encode([query])[0])
                    fixed=sorted(windows,key=lambda w:-math.sumprod(w["vec"],qvec))[:5]
                    sets={"fixed_dense":fixed}
                    for method in ("semantic","hybrid","reranked"):
                        path="hybrid" if method=="reranked" else method
                        res=client.get(base+"/symbols/"+path,params={"q":query,"limit":5,"rerank":method=="reranked"})
                        res.raise_for_status()
                        payload=res.json()
                        if method=="reranked":
                            assert payload["reranker"]=="applied"
                        sets[method]=payload if method=="semantic" else payload["hits"]
                    ranks={}
                    for method,hits in sets.items():
                        ranks[method]=next((i for i,h in enumerate(hits,1) if h["path"]==case["path"]
                            and (method=="fixed_dense" or h["name"]==case["symbol"])
                            and h.get("symbol_start_line",h["start_line"])<=case["line"]<=h.get("symbol_end_line",h["end_line"])),None)
                    row["ranks"]=ranks
                if chat:
                    cid=client.post(base+"/conversations").json()["id"]
                    response=client.post(base+f"/conversations/{cid}/messages",json={"question":query,"request_id":str(uuid4())})
                    response.raise_for_status()
                    turn=json.loads(response.text.splitlines()[-1])["turn"]
                    citations = turn["sources"]+([turn["citation"]] if "citation" in turn else [])
                    citations.extend(step["citation"] for step in turn.get("steps", []))
                    with connect() as db:
                        for s in citations:
                            stored = db.execute("SELECT path,source FROM files WHERE id=? AND version_id=?",
                                                (s["file_id"],version)).fetchone()
                            assert stored and s["path"]==stored[0] and s["sha"]==sha
                            lines = stored[1].decode("utf-8").split("\n")
                            if lines[-1]=="":
                                lines.pop()
                            first,last = s["start"],s["end"]
                            assert 1<=first<=last<=len(lines)
                            assert "\n".join(line.removesuffix("\r") for line in lines[first-1:last])==s["snippet"]
                            expected_url=f"https://github.com/sindresorhus/{name}/blob/{sha}/{quote(stored[0])}#L{first}-L{last}"
                            assert s["github_url"]==expected_url
                    if not case.get("unsupported"):
                        row["context_has_labeled_line"]=any(s["path"]==case["path"] and
                            s["start"]<=case["line"]<=s["end"] for s in turn["sources"])
                    row["chat"]={k:v for k,v in turn.items() if k not in {"sources","request_id","question"}}
                    row["source_ranges_checked"]=len(citations)
                rows.append(row)
    return rows


def main_eval():
    parser=argparse.ArgumentParser()
    parser.add_argument("--chat",action="store_true",help="Also exercise real localhost Ollama or its unavailable path.")
    parser.add_argument("--generation-only",action="store_true",help="Exercise chat on the frozen dataset and skip retrieval comparisons.")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--dataset",type=Path,default=Path(__file__).with_name("mvp.json"))
    args=parser.parse_args()
    dataset=args.dataset
    original=database()
    with tempfile.TemporaryDirectory(dir=original.parent,prefix="eval-") as directory:
        restored=Path(directory)/original.name
        with closing(sqlite3.connect(original)) as live, closing(sqlite3.connect(restored)) as copy:
            live.backup(copy)
            assert copy.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert not copy.execute("PRAGMA foreign_key_check").fetchall()
        shutil.copytree(original.parent/"models",restored.parent/"models",copy_function=os.link)
        connect_socket=socket.socket.connect
        def local_only(sock,address):
            if isinstance(address,tuple) and address[0] not in ("::1","127.0.0.1"):
                raise AssertionError("External socket attempted")
            return connect_socket(sock,address)
        with patch.dict(os.environ,{"CODEMIND_DATA_DIR":directory,"HF_HUB_OFFLINE":"1"}),patch.object(socket.socket,"connect",local_only):
            rows=evaluate(json.loads(dataset.read_bytes()),args.chat or args.generation_only,args.generation_only)
    summary={} if args.generation_only else {s:summarize(rows,s) for s in ("all","held-out")}
    statuses=Counter(r["chat"].get("reason",r["chat"]["status"]) for r in rows if "chat" in r)
    report={"dataset_sha256":hashlib.sha256(dataset.read_bytes()).hexdigest(),"summary":summary,
            "chat_outcomes":statuses,"rows":rows}
    args.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(json.dumps({"summary":summary,"chat_outcomes":statuses},indent=2))


if __name__=="__main__":
    main_eval()

