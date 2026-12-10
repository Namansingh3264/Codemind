"""Exact cosine search over normalized, little-endian float32 symbol vectors."""
import heapq
import math
import struct
import threading

from . import embeddings
from .db import connect
from .filters import SymbolFilters

_index_lock = threading.Lock()
VECTOR = struct.Struct("<384f")


def prepare(repo, version, owner, encoder):
    encoded = 0
    with _index_lock:
        while True:
            with connect() as db:
                rows = db.execute("""SELECT s.embedding_hash,s.name,f.path,
                                            substr(f.source,s.start_byte+1,s.end_byte-s.start_byte) AS source
                                     FROM repositories r JOIN versions v ON v.repo_id=r.id
                                     JOIN files f ON f.version_id=v.id JOIN symbols s ON s.file_id=f.id
                                     LEFT JOIN embeddings e ON e.repo_id=r.id AND e.model=?
                                          AND e.input_hash=s.embedding_hash
                                     WHERE r.id=? AND r.owner_id=? AND v.id=? AND e.input_hash IS NULL
                                     GROUP BY s.embedding_hash LIMIT ?""",
                                  (embeddings.MODEL,repo,owner,version,embeddings.BATCH)).fetchall()
            if not rows:
                return encoded
            texts = [embeddings.document(r["name"],r["path"],r["source"]) for r in rows]
            vectors = encoder.encode(texts)
            # Encoding can take seconds. Hold the SQLite writer lock only for publication.
            with connect(write=True) as db:
                valid = db.execute("""SELECT 1 FROM repositories r JOIN versions v ON v.repo_id=r.id
                                      WHERE r.id=? AND r.owner_id=? AND v.id=?""",(repo,owner,version)).fetchone()
                if not valid:
                    return encoded
                for row,vector in zip(rows,vectors,strict=True):
                    db.execute("INSERT OR IGNORE INTO embeddings VALUES(?,?,?,?)",
                               (repo,embeddings.MODEL,row["embedding_hash"],vector))
            encoded += len(rows)


def search(db, repo, version, query_vector, offset, limit, filters=SymbolFilters()):
    query = VECTOR.unpack(query_vector)
    clause, values = filters.predicates()
    rows = db.execute(f"""SELECT s.id,f.path,s.start_byte,e.vector FROM files f
                         JOIN symbols s ON s.file_id=f.id JOIN embeddings e ON e.input_hash=s.embedding_hash
                         WHERE f.version_id=? AND e.repo_id=? AND e.model=?{clause}""",
                      (version,repo,embeddings.MODEL,*values))
    scores = ((-math.sumprod(query,VECTOR.unpack(r["vector"])),r["path"],r["start_byte"],r["id"]) for r in rows)
    top = heapq.nsmallest(offset+limit,scores)[offset:]
    hits = []
    for rank,(negative,path,_,sid) in enumerate(top,offset+1):
        row = db.execute("""SELECT s.name,s.kind,s.file_id,s.start_line,s.end_line,
                                   substr(f.source,s.start_byte+1,s.end_byte-s.start_byte) AS snippet
                            FROM symbols s JOIN files f ON f.id=s.file_id
                            WHERE s.id=? AND f.version_id=?""",(sid,version)).fetchone()
        hits.append(dict(row) | {"symbol_id":sid,"snippet":row["snippet"].decode(),"path":path,
                                 "rank":rank,"cosine":-negative})
    return hits
