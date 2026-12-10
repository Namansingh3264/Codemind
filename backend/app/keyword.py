"""One local FTS5 corpus per immutable version keeps BM25 statistics isolated."""
import re
from .filters import SymbolFilters

REVISION = 2
WORDS = re.compile(r"\w+", re.UNICODE)
BOUNDARY = re.compile(r"_+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def tokens(text):
    for word in WORDS.findall(text):
        yield word
        parts = BOUNDARY.split(word)
        if len(parts) > 1:
            yield from filter(None, parts)


def table_name(version):
    # SQLite identifiers cannot be bound as parameters. Only an integer ID enters SQL.
    return f"symbol_fts_{int(version)}"


def drop(db, version):
    db.execute(f"DROP TABLE IF EXISTS {table_name(version)}")
    db.execute(f"DROP TABLE IF EXISTS source_windows_{int(version)}")


def rebuild(db, version):
    table = table_name(version)
    drop(db, version)
    db.execute(f"""CREATE VIRTUAL TABLE {table} USING fts5(
        name, body, content='', tokenize="unicode61 remove_diacritics 0 tokenchars '_'")""")
    rows = db.execute("""SELECT s.id,s.name,substr(f.source,s.start_byte+1,s.end_byte-s.start_byte)
                         FROM files f JOIN symbols s ON s.file_id=f.id WHERE f.version_id=?""", (version,))
    db.executemany(f"INSERT INTO {table}(rowid,name,body) VALUES(?,?,?)",
                   ((sid, " ".join(tokens(name)), " ".join(tokens(raw.decode())))
                    for sid,name,raw in rows))
    windows = f"source_windows_{int(version)}"
    db.execute(f"CREATE VIRTUAL TABLE {windows} USING fts5(path,body,file_id UNINDEXED,first UNINDEXED,last UNINDEXED)")
    from .ingest import line_bytes
    for file in db.execute("SELECT id,path,source FROM files WHERE version_id=? ORDER BY path",(version,)):
        # Index uncovered top-level statements, prose and parser fallbacks. Whole-file bytes remain canonical.
        spans = db.execute("SELECT start_line,end_line FROM symbols WHERE file_id=? ORDER BY start_line",(file["id"],))
        covered = [(r[0],r[1]) for r in spans]
        upto = cursor = 0
        pending = []
        lines = line_bytes(file["source"])
        for n, line in enumerate(lines,1):
            while cursor < len(covered) and covered[cursor][0] <= n:
                upto = max(upto,covered[cursor][1])
                cursor += 1
            if n > upto:
                pending.append(line)
            if pending and (n <= upto or len(pending)==16 or n==len(lines)):
                last = n-1 if n<=upto else n
                body = b"\n".join(pending).decode()
                if body.strip():
                    db.execute(f"INSERT INTO {windows} VALUES(?,?,?,?,?)",
                               (file["path"],body,file["id"],last-len(pending)+1,last))
                pending.clear()
    db.execute("UPDATE versions SET keyword_revision=? WHERE id=?", (REVISION,version))


def source_windows(db,version,terms):
    words = sorted({w for term in terms for w in WORDS.findall(term) if len(w)>2})
    if not words:
        return []
    table = f"source_windows_{int(version)}"
    expr = " OR ".join(f'"{w}"' for w in words)
    return [tuple(r) for r in db.execute(f"""SELECT file_id,first,last FROM {table}
            WHERE {table} MATCH ? ORDER BY bm25({table},3,1),path,first LIMIT 2""",(expr,))]


def excerpt(source, first_line, terms):
    """Return the two adjacent original lines covering the most distinct query terms."""
    lines = source.decode().split("\n")
    matches = [{word.casefold() for word in tokens(line)} & terms for line in lines]
    matches.append(set())  # Empty lookahead for the last line.
    start = max(range(len(lines)), key=lambda i: (len(matches[i] | matches[i+1]), len(matches[i])))
    stop = start + 1
    if stop < len(lines) and matches[stop]:
        stop += 1
    return first_line+start, first_line+stop-1, "\n".join(line.removesuffix("\r") for line in lines[start:stop])


def search(db, version, query, offset, limit, *, partial=False, filters=SymbolFilters()):
    words = list(dict.fromkeys(WORDS.findall(query)))
    if not words:
        return []
    # Quoting each token treats FTS operators as literal code keywords.
    operator = " OR " if partial else " AND "
    expression = operator.join(f'"{word}"' for word in words)
    table = table_name(version)
    clause, values = filters.predicates()
    rows = db.execute(f"""SELECT s.id AS symbol_id,s.name,s.kind,f.id AS file_id,f.path,
                          s.start_line AS symbol_start_line,s.end_line AS symbol_end_line,
                          substr(f.source,s.start_byte+1,s.end_byte-s.start_byte) AS source,
                          bm25({table},4.0,1.0) AS bm25
                          FROM {table} JOIN symbols s ON s.id={table}.rowid
                          JOIN files f ON f.id=s.file_id
                          WHERE {table} MATCH ? AND f.version_id=?{clause}
                          ORDER BY bm25,f.path,s.start_byte,s.id LIMIT ? OFFSET ?""",
                      (expression,version,*values,limit,offset))
    hits = []
    terms = {word.casefold() for word in words}
    for rank, row in enumerate(rows, offset+1):
        hit = dict(row)
        start, end, snippet = excerpt(hit.pop("source"),hit["symbol_start_line"],terms)
        hits.append(hit | {"rank":rank,"start_line":start,"end_line":end,"snippet":snippet})
    return hits
