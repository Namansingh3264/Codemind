# Phase 2A · Exact symbol search

With CodeMind running, this PowerShell command authenticates using the saved demo account and searches the exact version in the Phase 1 receipt:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\Desktop\Codemind\scripts\check-phase1.ps1" -SymbolName isPlainObject
```

The expected definition is [isPlainObject in index.js, lines 1–8](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/index.js#L1-L8). Localhost returns the complete source even offline. In the browser, sign in, open a repository, enter its case-sensitive **Exact symbol name**, and choose **Search symbols**. The API is `GET /api/v1/repositories/{id}/versions/{version}/symbols?name=…` with optional `limit` and `offset`. An empty result is an empty JSON array. Each result carries the kind, name, path, snapshot SHA, inclusive lines, complete source and permalink.

## Design

- Tree-sitter parses stored UTF-8 bytes using pinned Python, JavaScript, TypeScript and TSX grammars. The traversal extracts named class, function and method implementations, including named variable-bound arrow functions. Decorators and single-binding exports are included in the span. Calls, anonymous callbacks without a binding, computed member names and TypeScript type-only signatures are outside this search. Syntax errors in a definition exclude that definition; intact definitions elsewhere remain searchable.
- Alembic revision `002_symbols` adds a foreign-keyed symbol table and a parser-revision marker. Path and SHA come from the immutable file and version rows. One-based line ranges give human-readable GitHub anchors; half-open byte offsets let two adjacent definitions share a line without including each other's source. SQLite slices the original BLOB, so a full function can exceed the preview's 200-line limit.
- On startup, CodeMind backfills each existing snapshot from local bytes in a transaction. The revision marker advances after the last file succeeds. The worker indexes future snapshots in the existing publication transaction. Repeating a run at the same revision reuses the index, and a failed transaction leaves its previous state intact. A change to the extraction rules or pinned grammars should increment the parser revision.

## Installation and verification

Use the [Phase 1 Windows setup](PHASE1.md) for a new checkout. For an existing checkout, update its environment and frontend from the project root, then restart:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
Push-Location frontend
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe scripts/local.py --stop
.\.venv\Scripts\python.exe scripts/local.py
```

Run `.\.venv\Scripts\python.exe -m pytest -q backend/tests` in a second terminal. Tests include small Python and TypeScript fixtures, JavaScript and TSX parsing, exact case-sensitive matching, ownership and snapshot isolation, repeatable backfill and full-body source slicing. For an empty search, check the exact spelling, selected snapshot, and whether the file contains a definition with a body. For a connection error, restart the launcher. The demo login uses the Windows account that created the Phase 1 receipt.
