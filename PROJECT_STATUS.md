# CodeMind release status

The public frontend preview is deployed on Vercel. The full workspace runs locally. See the [deployment and launch instructions](README.md) and [current answer-quality measurements](evaluation/RESULTS.md#deployment-release).

The Windows workspace is operational at http://127.0.0.1:8000/. Local retrieval, snapshot browsing and chat history are ready to demonstrate. Chat offers source excerpts. Reliable explanatory generation remains unsolved under the installed CPU model and memory budget.

## Completed

- Public GitHub archive import, branch resolution, immutable snapshots, durable jobs, failed-job retry and version-scoped ownership checks.
- Local Python/JS/TS parsing, exact names, SQLite BM25, ONNX semantic search, filtered hybrid ranking and optional reranking. The measured default keeps reranking off.
- Repository overview, directory and symbol navigation, highlighted source ranges, selected-code questions, persistent conversations and explicit resource/error states.
- Model selection of bounded source spans, adjacent implementation context and an explicit extract label. The server builds answer text and citations. Rejected or unavailable model output leaves retrieved sources available.
- Added filtering for quoted JSON credential keys. New imports and reindexes use a new filter profile. Previously saved immutable versions preserve their original contents. Repository text renders as escaped React content. Archive paths and ownership checks run before serving source.

## Historical local MVP verification

| Command or workflow | Observed |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_foundation.py backend/tests/test_workspace.py` | 29 passed, covering paths, sensitive files, authentication/isolation, failure recovery, retries, model failures, citation handling and persisted turns |
| `npm.cmd run build` in frontend | TypeScript and production bundle succeeded |
| `node scripts/browser-smoke.mjs` | Live Chrome registration, real public import, overview, hybrid search, explorer, selected code, chat, evidence and history after reload passed. Unsupported query abstained. Zero external HTTP requests from the page. |
| Native launcher stop/start | Stopped for the RAM-bounded evaluation, then restarted against the existing SQLite workspace. Chrome and the live latency check used the restarted service. |
| Frozen and additional questions | 8/24 frozen selections fully supported the requested behavior, 0/2 additional answerable selections did. All seven unsupported questions across both sets abstained. Full per-case judgments and reproduction commands are in the report. |

The earlier 51-test release run and reranking measurements are historical. The project directory contained no local Git metadata or repository-specific AGENTS.md. This work used the files on disk, without a push, deployment or additional model download. Additional spend was ₹0.

## Continue or demonstrate

Use the [Windows runbook and demo](README.md), the [implemented architecture](README.md#how-the-pieces-fit-together) and the [final evaluation](evaluation/RESULTS.md#final-evidence-first-mvp). In the project root, start CodeMind with `.\.venv\Scripts\python.exe scripts/local.py`; stop it with the same command plus `--stop`. Start the installed Ollama runtime separately with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/serve-ollama.ps1` if its loopback endpoint is down.

The main limitation is choosing relevant evidence on unfamiliar questions. Five frozen contexts missed the labeled line before generation, and the selector also chose wrong lines from contexts containing the target. Generalization beyond these small JavaScript repositories is unmeasured. Graphs, private repositories and hosting remain outside the local MVP.
