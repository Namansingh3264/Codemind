# CodeMind — Intelligent Codebase Understanding Engine

CodeMind lets you follow a search result or a chat citation back to the exact lines of a public GitHub repository on your Windows laptop. Pick an indexed commit, ask about a symbol, inspect the retrieved code, and reopen the conversation later. Repository contents, models, code search and evaluation stay on the laptop. Additional spending is ₹0.

## Hosted preview and local workspace

[Open the Vercel preview](https://codemind-repository-workspace.vercel.app/). Follow the public example's citation to the exact GitHub commit and source line. The hosted page accepts no credentials and makes no API calls to your computer. Authentication, indexing, search, chat and saved history run in the local workspace.

The Vercel project builds only `frontend/` with `npm run build -- --mode hosted` and serves `dist/`. The normal `npm run build` produces the full local client. To repeat the deployment from a checkout, run the following with the Vercel CLI authenticated to the project owner:

```powershell
vercel link --project codemind-repository-workspace --scope naman-singhs-projects-cc0aeb9d
vercel deploy --prod
```

FastAPI shares a persistent SQLite file with a long-running indexing worker. Ollama loads installed model weights on loopback. A static frontend build supplies none of those processes or durable storage. The release uses the existing Vercel account and installed model. No additional paid service or public Ollama endpoint is required.

## Start the existing workspace

```powershell
Set-Location "$env:USERPROFILE\Desktop\Codemind"
.\.venv\Scripts\python.exe scripts/local.py --stop
.\.venv\Scripts\python.exe scripts/local.py
```

Leave the terminal open. The launcher migrates SQLite, rebuilds outdated search indexes and starts the API and indexing worker. Use **Ctrl+C** to stop it. The portfolio URL is [CodeMind on localhost](http://127.0.0.1:8000/).

A new local account starts with an empty repository list. To present the pre-indexed snapshot offline, use the existing demo account. In a second terminal, run the following as the Windows user who created it. The last command copies the password for the sign-in form.

```powershell
Set-Location "$env:USERPROFILE\Desktop\Codemind"
$demo = Import-Clixml -LiteralPath .\.local\demo-account.xml
$demo.UserName
Set-Clipboard -Value $demo.GetNetworkCredential().Password
```

## Two-minute portfolio demo

1. Open **sindresorhus/is-plain-obj**. The overview shows the commit, file counts by language, symbol count and import exclusions. For a fresh import, enter `https://github.com/sindresorhus/is-plain-obj` and leave the branch blank. GitHub access is needed for that step.
2. Under **Search**, choose **Hybrid search** and enter `prototype`. Inspect the lexical and semantic ranks, then choose **Inspect lines**. On the measured commit, the first hit is `isPlainObject`. The explorer highlights lines 6–7. [Verify the indexed lines on GitHub](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/index.js#L6-L7)
3. Choose **Ask about selected lines** and ask “Which prototype does this code inspect?” Evidence arrives first. Open the cited range locally. When Ollama is unavailable, the UI explains that and keeps the excerpts. A generated answer must select a numbered evidence line. The server supplies its exact text and link.
4. Reload, select the repository, and open the question under **Conversations**. Start a new conversation and ask “Which SMTP host delivers password resets?” to exercise insufficient evidence.

## Fresh Windows setup

The tested configuration uses 64-bit CPython 3.14.6, Node.js 22 and a CPU supporting AVX2 for the pinned ONNX graphs. The SQLite supplied with this Python includes FTS5. From the project root:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock -r backend/requirements-semantic.lock
Push-Location frontend
npm.cmd ci --ignore-scripts --no-audit --no-fund
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe scripts/prepare_embeddings.py --download
.\.venv\Scripts\python.exe scripts/prepare_embeddings.py --reranker --download
.\.venv\Scripts\python.exe scripts/local.py
```

The two explicit ONNX setup commands verify the pinned files and reuse existing ones. Registration, imports, explorer, exact names and keyword search also work with just the backend lockfile and compiled UI. Hybrid search reports lexical fallback when embeddings are missing. The local model and package provisioning steps use the existing internet connection and require zero API keys.

### Optional Ollama generation

The pinned portable Ollama v0.40.21 Windows AMD64 archive is **1,742,541,101 bytes**. Qwen2.5-Coder 0.5B Q4_K_M and its support files are **397,821,516 bytes**, plus an 857-byte manifest. **Total additional transfer is 2,140,363,474 bytes** before protocol overhead. The tokenizer is embedded in the model. On the December 10 preflight, Windows reported 1.93 GiB available of 7.68 GiB RAM. The approved runtime and model are provisioned locally. The server selected CPU inference.

```powershell
# Inspect sizes and pinned revisions without downloading
.\.venv\Scripts\python.exe scripts/prepare_generation.py

# Only after opting into the above download, run once
.\.venv\Scripts\python.exe scripts/prepare_generation.py --download

# Start the provisioned runtime in a separate PowerShell window on each restart
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\serve-ollama.ps1
```

Generation uses one CPU request at a time, a 1,024-token context, up to 128 output tokens and a 20-second deadline. Ollama listens on loopback with cloud features disabled. Its model directory is under `.local`. The app releases the model after each response. Two short excerpts are a practical limit for this setting.

Chat streams the retrieved snippets first. For a direct Python constructor-location question, it can verify the assignment in a retrieved module. For a question about a named Python function, it can follow one explicit import to a small helper whose return expression matches the question. Each operation has a file and line link. These features inspect syntax and do not execute imported code.

For other questions Ollama selects a numbered line or abstains. For an accepted excerpt, CodeMind parses the pinned file and describes recognizable operations in source order. Each step opens its own code range locally or on GitHub. Questions that yield an accepted excerpt without a matching syntax rule show the excerpt. An unavailable model leaves the sources available. These constrained descriptions can identify operations accurately while missing the behavior the question asks about. See the [answer review](evaluation/RESULTS.md).

To repeat only the live cold/warm and unsupported checks on the existing demo account:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-generation.ps1
```

## Verify and reproduce

```powershell
Set-Location "$env:USERPROFILE\Desktop\Codemind"
.\.venv\Scripts\python.exe -m pytest -q backend/tests
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-phase1.ps1 -CompareReranker
node scripts/browser-smoke.mjs --second
.\.venv\Scripts\python.exe evaluation/run_mvp.py --chat --output .local\evaluation-repeat.json
```

The reranker comparison expects the original demo receipt. The browser test needs a running app and installed Chrome or Edge. It creates a disposable local account and imports the two public evaluation repositories. The evaluation command needs the two labeled commits already present locally. It restores a consistent SQLite backup into a temporary workspace, checks integrity and foreign keys, runs against that copy and checks citation text against the stored bytes. It exercises the current Ollama state. [Evaluation results and limitations](evaluation/RESULTS.md)

## How the pieces fit together

```mermaid
flowchart LR
  Browser --> API[FastAPI on loopback]
  API --> Jobs[(SQLite jobs and snapshots)]
  Worker -->|Read public archive by SHA| GitHub
  Worker -->|Filtered files and AST spans| Jobs
  API --> Search[SQLite FTS5 and local ONNX vectors]
  Jobs --> Search
  Search --> Evidence[Version-scoped source ranges]
  Evidence --> Browser
  Evidence --> Ollama[Local CPU line selection]
  Ollama --> Validate[Check line ID and slice original code]
  Validate --> History[(SQLite turns and citations)]
  History --> Browser
```

The indexing worker publishes immutable files and symbols. The API caches vectors per repository, input hash and model revision. Chat combines up to ten hybrid symbol hits with overlapping full-file BM25 windows. This lets a caller compete with the definition it references. The context builder inspects up to 180 lines per symbol, ranks smaller windows and streams up to two excerpts. Ollama sees the candidates that pass the lexical support check, or the retrieved set if none pass. Its final selection must pass the support check to appear as an answer.

| Component | Implementation and engineering decision |
|---|---|
| Snapshot ingestion | FastAPI resolves a public branch to its SHA. A leased worker reads a bounded ZIP as data. It applies ignore rules and secret filtering and atomically publishes the accepted files. An earlier snapshot remains browsable during a reindex. |
| Parsing | Tree-sitter preserves byte offsets and one-based lines for Python, JavaScript and TypeScript definitions. A separate FTS index covers contiguous unparsed regions and documentation for chat. |
| Retrieval | SQLite FTS5 ranks identifier and source tokens with BM25. A cached, normalized MiniLM vector per symbol supports exact CPU cosine search. Each hybrid branch applies repository, commit and metadata filters before its top-k cutoff. RRF combines the branch ranks. The optional cross-encoder rescores up to ten pairs. |
| Evidence and chat | The backend rereads selected source spans, streams them first, then validates the model-selected line ID and reads adjacent implementation lines. The server builds the pinned link. Saved turns include retrieval time, generation status, citations and available Ollama token counts. |
| Local ownership | An Argon2 password hash, HTTP-only session cookie, origin checks and repository ownership checks protect each version. Code, credentials and generated turns stay in the ignored data directory. The filtered importer never runs repository code. |

The browser uses the same authenticated API as the regression tests. The machine-readable contract is available locally. [OpenAPI schema](http://127.0.0.1:8000/openapi.json)

## Interview notes

- **Why combine BM25 and dense retrieval?** An exact identifier and a paraphrased question give the two retrievers different signals. RRF combines their ordinal ranks without calibrating BM25 and cosine scores.
- **Why SQLite on this laptop?** FTS5, immutable source bytes, ownership and cached vectors fit in one transactional store. An exact vector scan is straightforward at this scale. Search latency will grow with symbol count.
- **What does a valid citation establish?** It establishes where an exact quote occurs in the indexed commit. A reviewer must separately check whether those lines support the answer. The evaluation records both the mechanical check and the availability of generated claims for review.
- **Where can retrieval fail?** A parent function and a nested method can cover the same line. A correct symbol in the top five can still lose its relevant line when excerpts are shortened. Use the inspector to distinguish those cases.

**Portfolio description:** Built a Windows-native codebase explorer with commit-pinned GitHub ingestion, Tree-sitter symbol extraction, SQLite BM25, local ONNX hybrid search and optional cross-encoder reranking. Evaluated retrieval on 30 labeled cases across two repositories and verified source ranges through the browser and against SQLite.

**Import limits.** Defaults are 25 MiB downloaded, 100 MiB expanded, 10,000 archive entries, 1,000 retained files and 256 KiB per file. The importer accepts public GitHub branches and resolves each to a commit before indexing. Symbol parsing covers Python, JavaScript and TypeScript, including JSX/TSX. Other retained text files support keyword lookup and line citations. GitHub rate limits and pattern-based file exclusions can limit coverage.

## Render deployment

Open [Deploy CodeMind on Render](https://render.com/deploy?repo=https://github.com/Namansingh3264/CodeMind) and select the existing repository's `main` branch. The root [render.yaml](render.yaml) builds the full frontend, migrates SQLite, and starts the API and indexing worker together on Render's assigned port. The app accepts the service hostname as its HTTPS origin and uses secure session cookies there.

The free configuration is a temporary workspace. Accounts, imports and conversations can disappear on restart or idle spin-down. The build provisions neither ONNX weights nor an Ollama runtime. Search uses BM25. The syntax-backed Python paths run without a model. Other questions retain retrieved evidence when generation is unavailable. Keep durable snapshots and CPU inference in the local workspace. [Render free-service limits](https://render.com/docs/free)


## Configuration and troubleshooting

Set `CODEMIND_DATA_DIR` before running the launcher to choose the SQLite and ONNX storage directory. The default is the ignored project-local `.local`. Set `CODEMIND_EXCLUDES` to newline-separated ignore patterns before import. Reindex after changing import settings. Old immutable snapshots retain the filter rules used when created.

If port 8000 is occupied by CodeMind, use `.\.venv\Scripts\python.exe scripts/local.py --stop` before restarting. Check `http://127.0.0.1:8000/health` and `http://127.0.0.1:11434/api/tags` separately. When generation times out or memory is low, search and the stored sources remain available. If GitHub import fails, check the branch, network connection and job error, then resubmit the URL. Stop the foreground Ollama server with Ctrl+C in its terminal.

**Resume bullets**

- Implemented a Windows-native repository explorer with authenticated snapshot access, Tree-sitter symbols, BM25 and local ONNX semantic retrieval.
- Benchmarked local evidence selection against pinned repository source and audited returned line ranges separately from question relevance.
