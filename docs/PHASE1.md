# Phase 1 · Local repository snapshots

Run from Windows PowerShell on the demo laptop. Phase 1 stores a public repository's accepted UTF-8 files in SQLite and lets you read a versioned line range through the authenticated API or React dashboard. The API and worker run natively. Network access is needed for package setup, an explicit GitHub import/reindex, or an independent permalink check. Reading the saved snapshot works offline.

## Restart and check

The current checkout already has the virtual environment, compiled frontend, encrypted demo login and indexed snapshot. In PowerShell:

```powershell
Set-Location "$env:USERPROFILE\Desktop\Codemind"
.\.venv\Scripts\python.exe scripts/local.py --stop
.\.venv\Scripts\python.exe scripts/local.py
```

Leave that window open. The launcher applies Alembic migrations and runs one local worker alongside FastAPI on loopback port 8000. Ctrl+C stops both. In a **second** PowerShell window:

```powershell
Set-Location "$env:USERPROFILE\Desktop\Codemind"
Invoke-RestMethod http://127.0.0.1:8000/health
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-phase1.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-phase1.ps1 -VerifyGitHub
.\.venv\Scripts\python.exe -m pytest -q backend/tests
```

The first check reads the saved version over localhost. The second also downloads the file from GitHub's raw endpoint **at the stored SHA** and compares the inclusive range, preserving indentation and normalizing line endings. Expected output includes `MATCH`, the SHA, path, lines and permalink. On a fresh checkout, the first check creates a random local demo account and imports the repository. Use `-Reindex` only to resolve the current upstream branch again. If the branch changes, this refreshes the demo receipt to the new SHA.

## Verified snapshot

| Field | Observed value |
|---|---|
| Repository and branch | `sindresorhus/is-plain-obj` · `main` |
| Indexed commit | `666df7c10035f7e26f27ec214fe5ae3173435f34` |
| Stored files | 9 |
| Acceptance range | [index.js, lines 1–4 at the indexed commit](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/index.js#L1-L4) |

```javascript
export default function isPlainObject(value) {
	if (typeof value !== 'object' || value === null) {
		return false;
	}
```

Open [the local dashboard](http://localhost:8000) to register a separate account or sign in to the imported demo workspace. The demo script saves its generated credential under Windows user protection. To view the demo email and copy the password for the sign-in form, run these commands as the same Windows user:

```powershell
$demo = Import-Clixml -LiteralPath .\.local\demo-account.xml
$demo.UserName
Set-Clipboard -Value $demo.GetNetworkCredential().Password
```

## Fresh setup

The tested interpreter was the preinstalled 64-bit CPython 3.14.6. The lockfiles describe the Python and JavaScript dependencies. Run these commands from the project root on Windows with Python, Node.js and npm installed:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
Push-Location frontend
npm.cmd ci --ignore-scripts --no-audit --no-fund
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe scripts/local.py
```

The generated database is `.local/codemind.sqlite3`. `CODEMIND_DATA_DIR` can override the database location before launch. The demo script keeps its credential and receipt in this checkout's `.local` directory. Use the same checkout and database for replay. The `.local` directory is excluded from version control.

## How the import works

1. The API accepts a canonical GitHub URL, verifies public visibility and resolves the requested branch through GitHub's API. It captures the SHA before queuing work. A moving branch cannot change which archive the worker fetches.
2. The worker reads a bounded, commit-addressed archive in memory. It rejects unsafe paths/special entries and skips disallowed names, generated directories, ignored paths, oversized or binary files, and detected secrets. File bytes are stored as BLOBs. The importer never extracts a working tree or executes scripts from it.
3. The worker computes per-file SHA-256 and LF-based line counts. SQLite publishes files, the ready version, and the workspace pointer in a single transaction. A poll or SSE subscriber can inspect job progress. An abandoned lease expires after three minutes; a replacement worker can reclaim it. A stale worker cannot publish over its successor.
4. A range request checks repository ownership and file/version identity, slices the stored bytes, and builds the permalink with the recorded SHA. Repeated ingestion of an unchanged commit and indexing profile reuses the snapshot. Existing versions stay readable.

**Interview question:** Why use two hashes? The Git commit identifies the repository snapshot for GitHub links. The per-file SHA-256 identifies the exact bytes persisted locally and can support reuse across future versions.

## API and troubleshooting

- Inspect the implemented API schema at [localhost OpenAPI](http://localhost:8000/openapi.json). Authentication uses an HTTP-only local session cookie. Mutation requests include `X-CodeMind-Request: 1`. Browser requests must originate from the local app.
- If port 8000 is occupied, stop the CodeMind launcher first. If another program owns the port, close that program or free the port before starting CodeMind.
- If the import fails, check the job's error in the dashboard, then use **Reindex branch**. GitHub limits anonymous imports; an existing version can still be inspected while waiting. A missing file in the tree may have been excluded. The versions API reports skip counts by reason.
- A second Windows account cannot decrypt the demo credential. It can register its own CodeMind account from the dashboard and import the public repository independently.
- The 16 backend checks exercise URL validation, public branch resolution, archive bounds and unsafe entries, filtering, CRLF/Unicode ranges, authentication/origin checks, owner isolation, repeated imports, deletion, lease recovery and failed reindex preservation. The frontend build type-checks the UI. A test-client deprecation warning concerns the installed Starlette/HTTPX adapter.
