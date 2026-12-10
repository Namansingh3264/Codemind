# CodeMind — localhost engineering blueprint

**Budget: ₹0 additional spending across development, operation, testing, and the portfolio demo.** Use the existing Windows laptop and internet connection. One-time public software/model downloads and an explicit public GitHub import are the online steps. Once provisioned, an indexed snapshot, search, chat, citations, and evaluation work with Wi-Fi disconnected. The portfolio entry point is `http://localhost:8000`. Codex is a development tool only. The application requires zero API keys, subscriptions, credits, trials, billing accounts, or cards.

**Implementation status, December 10, 2026.** The native workspace supports versioned import, filtered search, optional reranking, overview, a highlighted code explorer, evidence-first chat and persistent history. The real-browser acceptance test and 30-case evaluation ran locally. The owner approved the ONNX models. The approved 2,140,363,474-byte portable Ollama and Qwen setup is installed. Chat uses model-selected line IDs and server-built citations. [Run the demo](../README.md) and [inspect measured results](../evaluation/RESULTS.md).

## Laptop and model selection

Windows hardware counters checked on 2026-12-09, before selecting any models:

| Resource | Observed | Design consequence |
|---|---|---|
| CPU | Intel Core i3-1215U, 6 physical cores | Use CPU inference, bounded thread counts and one generation request at a time. |
| Physical memory | 7.68 GiB visible to Windows, 1.57 GiB free at inspection | Native Windows processes, small quantized models, search first. Recheck memory with the browser and API open. |
| GPU | Intel UHD integrated graphics | Budget from system RAM. The adapter's reported memory does not establish a dedicated VRAM budget. GPU acceleration is optional. |
| C: volume | 227.86 GiB free of 475.64 GiB (approximate) | Disk accommodates the proposed weights. RAM and CPU latency drive model choice. |

### Download budget before installation

| Task | Local artifact | Published download size |
|---|---|---|
| Short grounded explanations | Ollama `qwen2.5-coder:0.5b`, Q4_K_M | **398 MB**. Start here with CPU, 1,024 tokens total context and at most 128 output tokens. [Ollama model and quantization](https://ollama.com/library/qwen2.5-coder:0.5b) |
| Dense retrieval | `sentence-transformers/all-MiniLM-L6-v2`, only `onnx/model_quint8_avx2.onnx` | **23 MB** weights, plus tokenizer and configuration. [Embedding files](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/main/onnx) |
| Reranking | `cross-encoder/ms-marco-TinyBERT-L2-v2`, only `onnx/model_quint8_avx2.onnx` | **4.52 MB** weights, plus tokenizer and configuration. [Reranker files](https://huggingface.co/cross-encoder/ms-marco-TinyBERT-L2-v2/tree/main/onnx) |

The three published weight sizes sum to **about 426 MB**. Tokenizers, runtime installers, package dependencies, temporary downloads and indexes are additional. Download size measures disk transfer. Peak working memory also includes model buffers, context, Windows, and the application. Generation fit and speed still need a local smoke test. Keep search as the default while RAM is tight. Before any future pull, display the selected filenames/tag, revision or manifest digest and current sizes, including support files. Provision only on an explicit setup action.

## Product and release scope

A student or developer imports a small public GitHub repository, picks a branch, watches progress, and explores the pinned source. A natural-language or identifier query returns ranked functions/files, verbatim snippets, and exact line ranges. Opening a result highlights the cited lines immediately in the local explorer. The user can then request a short grounded explanation. A reviewer can follow this entire workflow on the laptop.

| Five-day release | Later stages on the same local budget |
|---|---|
| Local login and repository ownership, add/reindex, progress and retry, version history, PY/JS/TS/JSX/TSX structural parsing, hybrid search, reranking, overview, tree, selected-line questions, conversational history, evidence inspector, local benchmark and demo | Evidence-backed onboarding and interview views, resolved dependency graph and cycle detection, graph-assisted retrieval, architecture diagrams, additional parsers and settings |

The dark workspace has navigation/tree/history on the left, search/chat/explorer in the center, and source evidence on the right. Collapse the side panels on small screens. Include empty, indexing, failed, insufficient-evidence, and sources-only states. Show what was excluded and why. Attribute overview findings to source code, manifests, README text, GitHub metadata or an explicitly labeled inference.

## Architecture and stack

```mermaid
flowchart LR
    Browser[Browser on localhost] --> API[FastAPI and static React build]
    API --> Store[(Local SQLite WAL and FTS5)]
    Worker[Local indexing worker] -->|Explicit import only| GitHub[Public GitHub]
    Worker --> Parse[Filter, scan and parse snapshot]
    Parse --> Embed[Local ONNX embedding model]
    Embed --> Store
    API --> Retrieve[Version-scoped dense search and BM25]
    Store --> Retrieve
    Retrieve --> Rank[Local ONNX cross-encoder]
    Rank --> Sources[Ranked cited snippets]
    Sources --> Browser
    Sources -->|Optional explanation| Ollama[Ollama on 127.0.0.1]
    Ollama --> Check[Validate claim references and quotations]
    Check --> Browser
```

Use React, TypeScript, Vite and a lightweight read-only syntax highlighter. Bundle JS, CSS, icons, and fonts locally. FastAPI serves the compiled frontend for the demo. Use Python 3.14 x64, Pydantic, SQLAlchemy, Alembic, stdlib SQLite with FTS5, NumPy, CPU ONNX Runtime, local tokenizer files, and Tree-sitter language grammars. One native worker handles the durable queue. Index and search in small batches and avoid loading a second embedding session into an idle worker. Use local pytest and browser tests. The MVP runs without Docker, WSL, PostgreSQL, Qdrant, Redis or a hosted CI runner.

SQLite simplifies backup and installation on this hardware. Store normalized 384-dimensional float32 vectors as version-scoped BLOBs. Exact cosine ranking is a dot product over bounded batches. At 10,000 vectors the raw values occupy about 14.65 MiB before database and application overhead. FTS5 supplies genuine BM25, weighted toward symbols and paths. Lower FTS5 BM25 values rank first. A worker caps write contention, and short transactions with WAL let readers continue during indexing. [SQLite FTS5 and BM25](https://www.sqlite.org/fts5.html#the_bm25_function)

### Ingestion and publication

1. Accept a canonical public GitHub owner/repo URL and optional named branch. Resolve repository identity, public visibility, branch and exact SHA. Fetch the archive by SHA through allowlisted HTTPS destinations, with bounded redirects and timeouts. Public imports use anonymous access. On rate limiting, show GitHub's retry time and keep existing snapshots usable.
2. Stream with configurable starting caps of 25 MiB compressed, 100 MiB expanded, 10,000 archive entries, 1,000 accepted files, 256 KiB per file and 10,000 chunks. Reject unsafe paths, duplicate normalized paths, links, and special entries. Read regular-file data without executing it. Apply nested ignore patterns, project exclusions, binary/generated/dependency filters and local secret detection before storing accepted text. Keep only safe skip counts/reasons.
3. Capture functions, methods, classes, signatures, decorators, imports/exports, comments, and statically identifiable routes. Chunk on syntax boundaries, split long functions at statements, and record fallback line windows for malformed/unsupported text. Preserve original bytes/line boundaries for exact slices, including CRLF and Unicode.
4. Stage the snapshot, chunks, embeddings and FTS entries under a new version. Reuse unchanged embedding inputs by exact hash and model revision within the owner boundary. Publish the active-version pointer in one guarded transaction. An unchanged SHA with the same indexing profile reuses the existing index. Keep the previous ready snapshot during failure or retry. Conversations pin their original version.

### Retrieval and answer contract

```mermaid
flowchart TD
    Q[Question and optional source selection] --> Scope[Authorize, pin version, apply filters]
    Scope --> D[Embed query and score local vectors]
    Scope --> B[Exact identifiers and FTS5 BM25]
    D --> F[Reciprocal rank fusion]
    B --> F
    F --> R[Optionally rerank top ten locally]
    R --> E[Deduplicate ranges and return evidence]
    E --> UI[Display snippets and local citations]
    E --> G[Optional budgeted Ollama request]
    G --> V[Validate evidence IDs and spans]
    V --> Answer[Grounded answer or sources only]
```

- Preserve identifiers and routes during query rewriting. Resolve a follow-up from a selected symbol or previous cited turn. Split camelCase and snake_case for BM25 while keeping exact forms. Apply authorized version, language, path and symbol filters to both lists before taking their top 20. Fuse ranks with sum of `1/(60+rank)`, then optionally rerank up to ten query/passage pairs. Record each component rank.
- Run embedding inference from local files, attention-mask mean-pool token representations and L2-normalize. Use joint query/passage logits for the reranker. Key the index profile on tokenizer, model revision, pooling and chunker configuration. These are small English text models; benchmark identifiers, conceptual questions and multi-file questions separately.
- Search completes independently of the LLM. Each hit includes a file ID, immutable version, path, one-based inclusive start/end lines, original source, and commit. Link first to the local highlighted range; offer a secondary GitHub permalink of the form `https://github.com/{owner}/{repo}/blob/{sha}/{encoded_path}#L{start}-L{end}`. Offline, the local link continues to work.
- For chat, publish the retrieval event and render sources **before** requesting generation. Select one or two narrow spans that fit alongside the question, instructions and output reserve in the 1,024-token context. Call only the fixed loopback Ollama chat endpoint with the locally installed allowlisted tag, bounded output, one concurrent request and `keep_alive: 0` to release model memory afterward. Treat all imported text as evidence. The backend validates claim-to-evidence IDs, version, quoted lines and excerpts, and builds links itself.
- Missing model, low memory, busy server, timeout (initial whole-request limit 20 seconds), user cancellation, or invalid citations yield `sources_only` with a reason. Cancel outstanding generation and keep results visible; the user can continue searching. If retrieval itself has insufficient evidence, return `insufficient_evidence`. Evaluate claim support separately from mechanical citation validation.

## Data and API

Keep database, accepted file contents, vectors, sessions, job leases, logs, eval fixtures and reports on the laptop. Use foreign keys on every connection, foreign-key cascades for explicit workspace deletion, and composite same-version constraints on chunks, sources and relationship targets. Enable WAL and use SQLite's backup API for a consistent local backup.

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : owns
    USERS ||--o| USER_SETTINGS : configures
    USERS ||--o{ REPOSITORIES : owns
    REPOSITORIES ||--o{ VERSIONS : tracks
    REPOSITORIES ||--o{ JOBS : queues
    VERSIONS ||--o{ FILES : contains
    FILES ||--o{ SYMBOLS : defines
    FILES ||--o{ CHUNKS : supplies
    SYMBOLS ||--o{ RELATIONSHIPS : originates
    VERSIONS ||--o{ CONVERSATIONS : grounds
    CONVERSATIONS ||--o{ MESSAGES : contains
    MESSAGES ||--o{ CITATIONS : references
    CHUNKS ||--o{ CITATIONS : supports
    VERSIONS ||--o{ EVALUATION_RESULTS : benchmarks
```

Use local IDs for entities and an integer rowid for FTS-to-chunk lookup. Unique keys cover normalized email, owner/GitHub ID/branch, repository/SHA/profile, version/path, and conversation/message sequence. Index version/path, qualified symbol name, chunk hashes and queued jobs. Maintain FTS rows alongside chunk writes/deletes. Persist claim ordinals and cited subranges against immutable chunk IDs. Store model revisions and timings with messages and evaluation results.

Routes under `/api/v1`:

| Feature | API contract |
|---|---|
| Auth and dashboard | Register/login/logout/me under `/auth`. `POST /repository-preview`; `GET/POST /repositories`; `GET/DELETE /repositories/{id}`. |
| Jobs and versions | `POST /repositories/{id}/reindex`; list versions and read jobs under the owned repository. Job events use SSE. New work returns 202; an already-ready snapshot returns 200. |
| Explorer and overview | Under an owned repository version, GET `/overview`, `/tree`, `/files/{id}`, `/files/{id}/symbols`. Return snapshot coverage and deterministic source ranges. |
| Search | POST version-scoped `/search` with question, filters, and bounded limit. Return ranked cited snippets and component ranks even when Ollama is stopped. |
| Chat | Create a version-pinned conversation, list history, post an idempotent message and fetch its citations. Stream evidence first, then a validated answer or sources-only terminal state. |
| Extensions | Add version-scoped graph, architecture, onboarding and interview routes when their evidence-backed views ship. |

Use local password hashing, random opaque cookie sessions, CSRF/origin checks, loopback bindings and owner checks on every object including SSE. Disable raw HTML from repository content, escape code, and construct citation URLs on the server. Cap requests and sanitize logs. Return cursor pagination and structured error codes. Serve bundled API documentation locally for offline use.

## Native Windows setup and demo

**Phase 3B · Optional local cross-encoder.** Hybrid search accepts `rerank=true` and defaults to the original RRF order. Candidate texts are constructed from the symbol name, file path and stored definition, independent of the displayed excerpt. Pair encoding uses up to 512 tokens including the query and separators. The CPU session scores at most ten pairs with one raw relevance logit each. Equal scores retain their RRF order. The remaining candidates retain their positions. Pagination follows reranking; snippets and citations are unchanged. The response labels an unavailable or failed model and returns the original ordering.

The proposed TinyBERT revision is `81d1926f67cb8eee2c2be17ca9f793c7c3bd20cc`. Inspect its five-file, 5,231,713-byte manifest with `.\.venv\Scripts\python.exe scripts/prepare_embeddings.py --reranker`. After explicit download approval, add `--download` to provision it locally. The existing Phase 2C CPU dependencies suffice.

The [five frozen cases](../evaluation/phase3b.json) record the exact question, expected symbol, evidence file and line range on the Phase 1 demo commit. The first three reproduce Phase 3A; two additional cases target distinct benchmark functions. The comparison warms both modes once per question, alternates their order for seven measured repetitions, and reports expected-symbol ranks, top-1 hits, exact score ties, and localhost request medians and p95. Latencies include response decoding and exclude authentication and warm-up. A fallback aborts the benchmark so it cannot be counted as a reranking result.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\Desktop\Codemind\scripts\check-phase1.ps1" -CompareReranker
```

**Phase 3A · Local reciprocal rank fusion.** Choose **Hybrid search** in the repository workspace. The authenticated endpoint is `GET /api/v1/repositories/{repo}/versions/{version}/symbols/hybrid?q=…`. It searches the existing per-version FTS5 index and cached local symbol vectors. The hybrid lexical branch joins literal tokens with OR, while standalone keyword search retains AND. By default each branch supplies its top 20 symbols (`depth` accepts 1–50). Both ranked lists are read in the same authorized SQLite snapshot.

Each branch contributes `1/(60+rank)` once per indexed symbol ID. An absent branch rank contributes zero. Fusion sorts by descending score, then file path, symbol start line, and ID. Pagination is applied after fusion. Overlapping hits use the lexical source excerpt; semantic-only hits use the symbol span. Both use the existing permalink builder. If the model is missing, the response labels the lexical fallback even for an empty page. The feature reuses the existing model, with zero additional download or spend.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\Desktop\Codemind\scripts\check-phase1.ps1" -CompareHybrid
```

**Observed on commit `666df7c10035f7e26f27ec214fe5ae3173435f34`.** Each pair below gives the lexical and semantic ranks. A dash indicates the lexical branch returned no match for that symbol. The demo command prints the RRF score and commit-pinned excerpt link for each result.

| Query | Hybrid #1 | Hybrid #2 | Hybrid #3 |
|---|---|---|---|
| isPlainObject | isPlainObject (1, 1) | runLoop (2, 2) | ObjectConstructor (—, 3) |
| prototype | isPlainObject (1, 1) | Class (—, 2) | ObjectConstructor (—, 3) |
| Which function checks whether a value is an ordinary JavaScript object? | isPlainObject (1, 1) | runLoop (2, 4) | ObjectConstructor (3, 3) |

For the question, strict BM25 returned zero candidates. Partial BM25 returned six of the seven indexed symbols and recovered the expected definition at rank 1. Treating that definition as the single labeled relevant result, lexical Recall@20 changed from 0/1 to 1/1. All three hybrid searches kept it at rank 1. These observations cover this snapshot and these three queries.

**Phase 2C local semantic search.** The optional CPU runtime uses the pinned MiniLM ONNX graph and its BERT WordPiece tokenizer. The embedding dependency lock is separate from Phase 1. On Windows x64 CPython 3.14.6, the selected wheels total 39,115,171 bytes and the model bundle totals 23,514,353 bytes. Cost is ₹0 on the existing connection. Inspect the seven-file manifest offline with `.\.venv\Scripts\python.exe scripts/prepare_embeddings.py`. Provisioning requires explicit download approval.

After approval, use the following commands from the project root:

```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r backend/requirements-semantic.lock
.\.venv\Scripts\python.exe scripts/prepare_embeddings.py --download
.\.venv\Scripts\python.exe scripts/local.py --stop
.\.venv\Scripts\python.exe scripts/local.py
```

The launcher applies migration `004_embeddings` and backfills exact embedding-input hashes. The first semantic index or query processes missing symbol inputs in batches of eight. The input is the name, path and verbatim source separated by newlines; the tokenizer truncates at 256 tokens. Attention-mask mean pooling and L2 normalization produce one 384-value float32 vector per input. The SQLite cache key is workspace ID, model/revision and preprocessing configuration, and SHA-256 of the full input. The same input can be reused in another commit of the same workspace. A scoped search joins only symbols from the selected version and sorts by cosine with deterministic ties. The endpoint returns an explicit 503 when the optional local model is unavailable.

To compare the unmodified Phase 2B BM25 query and semantic query for the seven-symbol demo, use a second PowerShell window:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\Desktop\Codemind\scripts\check-phase1.ps1" -CompareSemantic
```

This reports each retriever's top three and the position of `isPlainObject` across the demo results. The stopwatch measures the localhost request including response parsing. Authentication, initial model loading and document indexing occur before the timers. Repeat the command to measure cached document reuse. Run `.\.venv\Scripts\python.exe -m pytest -q backend/tests` for regression coverage. The provisioned-model test loads local files and repeats the actual search with external Python socket connections and DNS blocked. Without the model this specific test skips.

**Measured Phase 2C demo.** On the seven-symbol `sindresorhus/is-plain-obj` snapshot at commit `666df7c10035f7e26f27ec214fe5ae3173435f34`, the question “Which function checks whether a value is an ordinary JavaScript object?” returned zero BM25 hits in 13.64 ms. CPU semantic search ranked all seven in 15.78 ms. These are single localhost request times after indexing.

| Semantic rank | Symbol and source | Cosine |
|---:|---|---:|
| 1 | [isPlainObject, index.js lines 1–8](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/index.js#L1-L8) | 0.540377 |
| 2 | [Foo, test.js lines 5–7](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/test.js#L5-L7) | 0.531878 |
| 3 | [ObjectConstructor, test.js line 9](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/test.js#L9-L9) | 0.462923 |

BM25 requires every query token to match. The semantic result points to the function that examines the input's prototype. With the local model loaded in a fresh sandboxed process and Python network connections and DNS blocked, two replays produced identical rankings and scores across all seven symbols. The cache reused seven 384-value vectors and generated zero new document vectors. All 30 backend tests passed with the real model installed.

**Phase 2B adds ranked keyword search.** Choose **Ranked keywords** in the repository's symbol search, or run the following PowerShell demo against the saved Phase 1 receipt. It prints the observed BM25 ranks, excerpts and pinned links, then checks an absent term.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\Desktop\Codemind\scripts\check-phase1.ps1" -Keyword prototype -CheckEmpty
```

The authenticated endpoint is `GET /api/v1/repositories/{repo}/versions/{version}/symbols/keyword?q=prototype`. It accepts up to 256 query characters, with optional `limit` (1–50) and `offset`. Terms are literal, case-insensitive tokens joined by AND. Names and source retain whole identifiers and add camelCase/snake_case components. SQLite FTS5 weights the name field 4 and the body field 1. Smaller BM25 values rank first, with ties ordered by path and source position.

Each snapshot gets its own contentless FTS5 table so BM25 document frequencies and length statistics belong to that commit and workspace. Each FTS row uses the existing symbol ID. The startup backfill, symbol rebuild, and repository deletion paths manage these derived tables transactionally. Original code stays in the file BLOB. The response includes the full symbol's bounds and a short original-source excerpt with its own inclusive line range and GitHub permalink. An empty result is `[]`. The Phase 1 launcher builds the indexes on upgrade; the Phase 2A exact-name endpoint remains available.

**Phase 2A adds local exact-name symbol search.** The [symbol search runbook](PHASE2A.md) covers parsing and upgrading existing snapshots. The same Windows launcher starts both phases.

**Phase 1 is implemented.** Use the [tested Windows runbook](PHASE1.md) for installation, restart, local login, and the exact pinned-source acceptance check. The foundation uses the laptop's existing CPython 3.14.6, a project-local SQLite database in `.local`, and a single launcher for migrations, API and worker. The model setup below applies to later phases.

The tested native environment uses CPython 3.14.6 x64 and Node.js 22. Use the single launcher to migrate SQLite and run the local API, React build and durable worker. A fresh installation and the exact commands for both ONNX models and the optional Ollama runtime are documented in the [Windows runbook](../README.md#fresh-windows-setup).

```powershell
Set-Location "$env:USERPROFILE\Desktop\Codemind"
.\.venv\Scripts\python.exe scripts/local.py --stop
.\.venv\Scripts\python.exe scripts/local.py
```

The root of the implemented API schema is [localhost OpenAPI](http://127.0.0.1:8000/openapi.json). Snapshot-scoped search uses GET `/symbols`, `/symbols/keyword`, `/symbols/semantic` and `/symbols/hybrid`. Each accepts language, path substring and symbol-kind filters. The local chat POST streams newline-delimited JSON with an evidence event followed by a result. Reopen saved exchanges using GET on the same conversation messages route. SQLite stores the question and result together in a turn, with validated citation fields in the result JSON.

## Project layout and five-day delivery gates

```text
backend/app/          api, auth, db, ingestion, parsing, indexing, retrieval,
                      generation/ollama, intelligence, main.py, worker.py
backend/migrations/   Alembic schema and FTS migrations
backend/tests/        unit, integration, archive and parser fixtures
frontend/src/         app, auth, repositories, workspace, explorer, search, chat
evaluation/           pinned datasets, local runner, measured reports
docs/                 blueprint, setup, architecture, portfolio walkthrough
```

| Day and phase | Acceptance gate |
|---|---|
| 1 · Foundation | Native setup and migrations work. Register, submit public URL/branch, inspect SHA, progress and filtered files, deduplicate on repeat. Cross-user reads fail; an interrupted job can recover. |
| 2 · Core indexing | Golden Python/JS/TS/TSX spans match the local source viewer, including CRLF/Unicode and fallback regions. Store local vectors tied to model revisions. Indexing runs independently of Ollama. |
| 3 · Advanced retrieval | Local dense and BM25 search honor identical ownership/version filters; RRF and cross-encoder ranking have deterministic tests. Display exact cited snippets. Measure retrieval variants on the same fixtures. |
| 4 · Full-stack product | Ask from a selected range, view evidence immediately and navigate citations. Trial Ollama on CPU; record warm/cold latency and available memory. Stop Ollama or force a timeout and verify search remains interactive. |
| 5 · Release and evaluation | Perform the localhost demo with Wi-Fi disconnected after pre-indexing. Run local tests and a restore test. Publish measured results, limitations, runbook, demo walkthrough and interview notes. |
| Subsequent advanced intelligence phase | Add relation resolution, evidence-backed diagrams and guides; verify fixtures for known edges/cycles and benchmark graph expansion on/off before enabling it by default. |

**Evaluation.** Label 30 questions across two pinned, locally cached public repositories, with a held-out subset and at least six unsupported questions. Compare fixed windows versus AST chunks, dense versus hybrid, and reranking on/off. Record Recall@5, Precision@5, MRR, per-claim human-reviewed correctness and support, citation range accuracy, abstentions, cold/warm latency, memory and Ollama token counts. Run test doubles only in deterministic unit tests; use the real local models for reported benchmarks. Report generation timeouts separately from unsupported questions. Log locally; use manual source review for faithfulness. The measured retrieval and evidence results are in the [local evaluation report](../evaluation/RESULTS.md). Real-model generation measurements are included in the release evaluation.

**Portfolio walkthrough.** Pre-index a permitted public repository, record the commit and choose a labeled question. Open localhost, search, inspect the symbol and neighboring lines, then request an explanation. Stop Ollama and repeat the search. Disconnect Wi-Fi and follow the same local citation. A reviewer signed into the local demo account can verify the source offline.

## Cost and operational limits

| Activity | Additional spending | Resource consumed |
|---|---:|---|
| Build, install and provision | ₹0 | Existing laptop and connection, public software distributions and model weights |
| Index, store, retrieve, rerank, generate | ₹0 | CPU time, memory and local disk |
| Test, evaluate and back up | ₹0 | Local fixtures, test process, report files and local backup space |
| Present the portfolio demo | ₹0 | Browser and loopback server, pre-indexed snapshot |
| **Total additional project spend** | **₹0** | Assumes already available power and connectivity; avoid new hardware, paid data top-ups and hosting |

Release requires an offline smoke test with external network disabled. Verify the application sends no remote inference, analytics, evaluation or storage requests, and that a slow or stopped Ollama still yields exact local source links. Keep any future scaling experiment within the same budget unless the owner explicitly changes it.
