# CodeMind local MVP

A developer should be able to import an unfamiliar public GitHub repository, find the code behind a question and verify the explanation line by line. The deliverable runs on one Windows laptop for ₹0 in additional spending.

## Acceptance

| User task | Observable result |
|---|---|
| Import and revisit a repository | Validate public GitHub URL and branch, queue bounded indexing, display progress, store exact SHA and source bytes. Repeated imports reuse the same snapshot. |
| Locate code | Search Python, JavaScript and TypeScript symbols by exact name, FTS5 keyword, local dense vector or RRF hybrid score. Filters apply before candidate selection. Local cross-encoder reranking is optional. |
| Inspect evidence | Open the tree or a search hit, jump to a symbol, examine numbered lines and highlight a citation. Both the local view and the GitHub link refer to the indexed commit. |
| Ask and verify | Ask about a snapshot or a selected range. Show excerpts before local generation. Keep history tied to the snapshot. A generated answer needs a matching quote in a retrieved source. |
| Handle missing evidence or resources | Indicate insufficient evidence, missing models, low memory, busy generation, invalid quotes and timeouts. Preserve access to local search and available excerpts. |
| Evaluate on the laptop | Compare real CPU retrieval variants on frozen labels. Verify paths and lines separately from claim support. Record measured latencies and abstentions. Show the actual state when a model is unavailable. |

## Operating boundaries

Imports read public code as untrusted data and never run it. The application enforces local authentication, snapshot ownership, archive and file limits, sensitive-file filtering and loopback inference. All model setup is explicit. No billing credentials, remote inference, or external application database are required.

The local generation model is provisioned. See the measured answer review in evaluation/RESULTS.md. Advanced graph analysis, private repository credentials, hosted deployment, onboarding and interview generation belong to later work.

[Architecture and roadmap](docs/BLUEPRINT.md) · [Windows setup and portfolio walkthrough](README.md) · [Measured evaluation](evaluation/RESULTS.md)

