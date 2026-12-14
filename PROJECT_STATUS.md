# CodeMind release status

The full workspace runs locally. Vercel serves the fixed citation preview. A free Render Blueprint is available for an ephemeral UI, API and indexing worker. See the [deployment and launch instructions](README.md) and [current answer-quality measurements](evaluation/RESULTS.md).

The Windows workspace serves http://127.0.0.1:8000/. Import progress, snapshot browsing, search, saved chat and evidence inspection work locally. Chat can describe a parsed operation and cite its exact lines. Cross-file explanations, broad architecture questions and unfamiliar vocabulary remain uneven.

## Completed

The December 14 checks passed all 57 backend tests and the TypeScript/Vite production build. Chrome exercised two real imports, search, source navigation, abstention and history after reload. The selected-lines demo question abstained. The original Vercel page and its hosted example bundle returned HTTP 200. The Render hostname, UI, health route, origin policy and authenticated HTTPS cookie were exercised in a local integration check. A live Render deployment is pending.

On the frozen set, 12/24 answerable questions received fully supported answers, including 10 syntax-backed explanations. The extra set scored 1/2. All seven unsupported questions abstained. A real Python import also exercised one cross-file basic-auth lookup. See the [per-case review and timings](evaluation/RESULTS.md).

- Public GitHub archive import, branch resolution, immutable snapshots, durable jobs, failed-job retry and version-scoped ownership checks.
- Local Python/JS/TS parsing, exact names, SQLite BM25, ONNX semantic search, filtered hybrid ranking and optional reranking. The measured default keeps reranking off.
- Repository overview, directory and symbol navigation, highlighted source ranges, selected-code questions, persistent conversations and explicit resource/error states.
- Overlapping full-file windows retrieve implementation and caller candidates independently of symbol boundaries. Exact named subjects can constrain the local model's selection. The server derives explanations from parsed operations and links every step to the imported commit. Sources stay available when the model abstains or fails.
- Added filtering for quoted JSON credential keys. New imports and reindexes use a new filter profile. Previously saved immutable versions preserve their original contents. Repository text renders as escaped React content. Archive paths and ownership checks run before serving source.

## Historical local MVP verification

| Command or workflow | Observed |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_foundation.py backend/tests/test_workspace.py` | 29 passed, covering paths, sensitive files, authentication/isolation, failure recovery, retries, model failures, citation handling and persisted turns |
| `npm.cmd run build` in frontend | TypeScript and production bundle succeeded |
| `node scripts/browser-smoke.mjs` | Live Chrome registration, real public import, overview, hybrid search, explorer, selected code, chat, evidence and history after reload passed. Unsupported query abstained. Zero external HTTP requests from the page. |
| Native launcher stop/start | Stopped for the RAM-bounded evaluation, then restarted against the existing SQLite workspace. Chrome and the live latency check used the restarted service. |
| Frozen and additional questions | 8/24 frozen selections fully supported the requested behavior, 0/2 additional answerable selections did. All seven unsupported questions across both sets abstained. Full per-case judgments and reproduction commands are in the report. |

The 51-test release run and the observations in the table above predate the current branch.

## Continue or demonstrate

Use the [Windows runbook and demo](README.md), the [implemented architecture](README.md#how-the-pieces-fit-together) and the [evaluation](evaluation/RESULTS.md). In the project root, start CodeMind with `.\.venv\Scripts\python.exe scripts/local.py`. Stop it with the same command plus `--stop`. Start the installed Ollama runtime separately with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/serve-ollama.ps1` if its loopback endpoint is down.

The main limitation is choosing the operation that explains the question. A valid function call in the selected range can belong to a test or a caller with a different purpose. The report reviews question relevance separately from source-range integrity.
