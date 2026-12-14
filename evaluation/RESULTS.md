# Local evaluation

## December 14, 2026

Ran the normal authenticated chat endpoint with the installed CPU Ollama model against restored SQLite copies of both labeled commits. The dataset, labels and support thresholds were retained. The sets were visible during development, including the cases marked held-out. The results measure these snapshots and prompts.

| Measure | Original MVP | Previous release | Current run |
|---|---:|---:|---:|
| Frozen answerable questions with the target line retrieved | 19/24 | 21/24 | 21/24 |
| Responses fully answering the frozen question with cited evidence | 8/24 | 12/24 | 12/24 |
| Additional answerable questions fully answered | 0/2 | 2/2 | 1/2 |
| Unsupported questions receiving an abstention, both sets | 7/7 | 7/7 | 7/7 |

The frozen run produced 14 explanations and five excerpts. Ten explanations and two excerpts answered the question with relevant citations. Five answerable questions received abstentions. Five of the eight answerable frozen cases marked held-out were fully answered. Hybrid symbol recall@5 was 22/24 overall and 7/8 for that held-out subset. Returning the right symbol often left the decisive operation outside the model-selected excerpt.

**Review by frozen case number.** Cases 2, 3, 5, 6, 8, 10, 12, 16, 17, 18, 26 and 27 answered the question. In case 17 the exact decrement and its enclosing cited excerpt show the decrement before the next call. Cases 9 and 25 missed the requested loop or wait operation. Cases 19 and 20 showed a nearby assignment or binding. Case 22 described queue clearing despite the getter appearing elsewhere in the retrieved text. Cases 21 and 23 quoted usage documentation where implementation was requested. Cases 1, 4, 7, 11 and 24 abstained despite retrieved evidence. In the extra set the queue condition was correct. The timer question identified the right function and described running the benchmark without identifying the timing call.

All 108 frozen and 13 extra source ranges matched the stored text, SHA, path and URL. A separate reading of the 29 frozen and five extra explanation steps found a corresponding operation in each step's cited lines. This assesses the individual statements. The lower whole-answer score captures wrong operations and omissions. These are syntax-derived explanations without a free-form answer generator or independent blind grading. [Frozen turns and retrieval metrics](dec14-frozen.json), [extra turns](dec14-extra.json)

| Local timing across all turns | Frozen median / p95 | Extra median / p95 |
|---|---:|---:|
| Retrieval | 64 / 89 ms | 319 / 1,525 ms |
| Generation | 2,274 / 3,736 ms | 2,330 / 2,594 ms |
| Retrieval plus generation | 2,342 / 3,810 ms | 2,913 / 3,855 ms |

Timings include abstentions. They exclude client rendering, transport and turn persistence. The extra set contains only three turns.

**Third repository.** A fresh public import of `postmanlabs/httpbin` at `2c4572bb82727dca9f9fe56b835d2232bc15d531` indexed 28 files and 300 symbols. Three illustrative questions exercised lexical search without ONNX weights. For the basic-auth question the final code traced the handler to its imported helper and the username/password comparison in 159 ms. For the Flask construction question it found a real module-level assignment in 106 ms. This establishes that the file constructs a Flask instance, without determining which instance serves the deployed application. The invoice-table question abstained in 78 ms. These prompts were used to diagnose and improve the Python implementation and do not constitute an unseen quality score. [Handler](https://github.com/postmanlabs/httpbin/blob/2c4572bb82727dca9f9fe56b835d2232bc15d531/httpbin/core.py#L1198), [credential comparison](https://github.com/postmanlabs/httpbin/blob/2c4572bb82727dca9f9fe56b835d2232bc15d531/httpbin/helpers.py#L725-L726), [Flask construction](https://github.com/postmanlabs/httpbin/blob/2c4572bb82727dca9f9fe56b835d2232bc15d531/httpbin/filters.py#L31)

Reproduce from the project root with the installed Ollama runtime running:

```powershell
.\.venv\Scripts\python.exe evaluation/run_mvp.py --chat --output .local/repeat-frozen.json
.\.venv\Scripts\python.exe evaluation/run_mvp.py --generation-only --dataset evaluation/held-out-extra.json --output .local/repeat-extra.json
```

## Deployment release

The installed local Qwen model ran on CPU against restored copies of both pinned snapshots. No new model was downloaded. These are new measurements of the release code. Earlier sections below record historical runs.

| Measure | Historical MVP | Deployment release |
|---|---:|---:|
| Frozen answerable questions with labeled line in assembled context | 19/24 | 21/24 |
| Frozen extracts fully supporting the question, reviewed against the returned text | 8/24 | 12/24 |
| Fully supported among extracts actually returned | 8/24 | 12/16 |
| Answerable questions receiving an abstention | 0/24 | 8/24 |
| Unsupported questions receiving an abstention | 6/6 | 6/6 |
| Additional answerable questions fully supported | 0/2 | 2/2 |

The context builder ranks bounded source windows using identifier components, exact symbol names and implementation signals. It streams up to two windows and sends the strongest to Ollama. Short excerpts retain their surrounding implementation. After the model selects a line, the server checks the excerpt against question terms, explicitly named identifiers and recognized operations. These checks are lexical heuristics. They can reject paraphrases or accept an irrelevant mention. The server continues constructing the answer and link from immutable indexed text.

**Review of the 16 frozen extracts.** Cases 2, 3, 6, 8, 10, 12, 16, 17, 19, 20, 26 and 27 fully showed the requested behavior. Cases 21 and 23 provided relevant documentation but omitted the implementation. Case 9 returned the predicate definition instead of its loop call site. Case 25 returned error handling instead of the point where map waits for all promises. The other eight answerable questions abstained. All 76 evidence and citation ranges matched the pinned SHA, path, exact source lines and GitHub link.

The additional timing and queue-condition questions both returned the relevant function bodies. The LDAP question abstained. All eight ranges matched. These small question sets were available during development and cover two JavaScript packages. The results measure extractive answers on those snapshots, and do not establish accuracy on unfamiliar repositories.

**Reproduction.** Run the two generation-only evaluation commands at the end of this document with the existing model serving on loopback. The evaluator copies the database and denies external socket connections. Per-turn outputs remain local. This release also passed 14 focused workspace tests, the TypeScript/Vite production build, the existing browser smoke workflow against a fresh temporary database, and a signed-out browser check of the production preview. The browser smoke's selected-lines question abstained and its retrieved citations still opened at the expected lines. The public preview contains a fixed public citation and requires no backend.



Windows x64, Intel Core i3-1215U, CPU ONNX Runtime. The service used the local SQLite snapshots and pinned model files. The measured default is **hybrid search, reranking off**.

Release checks passed on the native Windows build: 51 pytest cases, TypeScript checking, Vite production build, Python dependency consistency, and the Chrome portfolio workflow. Tests cover authentication and version isolation, parser spans, fallback windows, search filters, citations, chat history, concurrent retries, unavailable models, low memory and the generation deadline.

## Frozen Phase 3B comparison

The same seven symbols and five predeclared targets were evaluated at commit `666df7c10035f7e26f27ec214fe5ae3173435f34`. Each mode received one warm-up per question and seven measured localhost requests per question, alternating order. Times include response decoding. All five expected symbols ranked first in both modes. The runner detected zero exact score ties and verified that reranking preserved snippet text and permalinks. [Frozen questions and supporting lines](phase3b.json)

| Query | Expected symbol | Hybrid rank | Reranked rank | Hybrid median ms | Reranked median ms |
|---|---|---:|---:|---:|---:|
| isPlainObject | isPlainObject | 1 | 1 | 11.39 | 18.35 |
| prototype | isPlainObject | 1 | 1 | 9.99 | 18.16 |
| Which function checks whether a value is an ordinary JavaScript object? | isPlainObject | 1 | 1 | 12.05 | 20.25 |
| Where does the benchmark call the same predicate one hundred million times for one input? | runLoop | 1 | 1 | 12.77 | 22.10 |
| Which function formats a padded label and times each benchmark input separately? | runBenchmarks | 1 | 1 | 11.81 | 21.83 |

Across 35 requests per mode, hybrid median/p95 were **11.75/13.67 ms**. Reranked median/p95 were **20.25/23.50 ms**. The earlier five-query run had the same ranks and medians of 10.91/20.16 ms.

## Two-repository benchmark

The frozen dataset contains 24 answerable questions with one labeled symbol, file and supporting line per question, and six unsupported questions. Eight answerable cases and two unsupported cases carry the held-out label. The snapshots are [is-plain-obj at 666df7c](https://github.com/sindresorhus/is-plain-obj/tree/666df7c10035f7e26f27ec214fe5ae3173435f34) and [p-limit at a8a6fbe](https://github.com/sindresorhus/p-limit/tree/a8a6fbec4e0e866d6d779b10889bb4f5567e70eb).

| Retriever | Top 1 / 24 | Recall@5 | Precision@5 | MRR@5 | Held-out top 1 / 8 | Held-out MRR@5 |
|---|---:|---:|---:|---:|---:|---:|
| Fixed 12-line windows, dense | 13 | .7917 | .1583 | .6389 | 4 | .6042 |
| AST symbols, dense | 16 | .9583 | .1917 | .8056 | 5 | .7500 |
| AST symbols, hybrid | **18** | .9167 | .1833 | .8160 | **5** | .7188 |
| AST symbols, hybrid + reranker | 17 | **1.0000** | **.2000** | **.8208** | 4 | .6917 |

Fixed windows score a hit when the returned path and interval contain the gold line. Symbol modes also require the expected symbol name. With one gold target per question, Precision@5 has a ceiling of 0.2. The fixed-window representation contains a path and source. The AST representation additionally includes the symbol name, so their difference covers both chunk boundaries and symbol metadata. [Dataset](mvp.json) · Per-question ranks and timings (historical local artifact: mvp-observed.json)

Reranking improved four target ranks within the top five, worsened two and left 18 unchanged. For example, the `next` function that decrements the active count moved from outside the top five to third. The benchmark predicate-call question fell from first to second, and the `map` question that waits for scheduled promises fell from first to third. Reranking can help someone reviewing several candidates. Hybrid alone gave the best first-result count at the lower measured latency.

## Earlier baseline with Ollama unavailable

- **Mechanical checks.** Across 30 turns, all 60 retrieved ranges matched the saved UTF-8 file bytes, one-based inclusive lines, path, SHA and expected GitHub URL. Checks read the immutable SQLite blobs independently of the file-view endpoint. A real browser also followed a local citation and compared the highlighted lines to the displayed evidence.
- **Evidence coverage.** On 19 of 24 answerable questions, the two excerpts offered to the generator included the labeled supporting line. Five missed it. Ranking a symbol correctly and including the specific supporting statement are separate outcomes.
- **Unsupported questions.** All six returned `insufficient_evidence`. The other 24 returned `sources_only / model_unavailable`. No answer text or tokens were generated. Claim faithfulness, answer correctness and model inference latency have no observed values in this run.
- **Latency.** For the 24 answerable chat requests, median evidence retrieval was 31.51 ms. Median time waiting for the missing Ollama endpoint was about 2.04 seconds. Unsupported cases had median retrieval of 23.69 ms and skipped generation.
- **Offline and restore.** The evaluator restored a live SQLite backup, passed integrity and foreign-key checks, and ran the two ONNX models with external Python socket connections denied. Chrome blocked external HTTP requests from the page and completed the portfolio workflow. The backend contacted GitHub for the explicit import. These checks ran without changing the laptop's Wi-Fi settings.

**Separate source review.** For the browser question about the prototype, line 6 reads `Object.getPrototypeOf(value)`. That supports the statement “the function reads the prototype of the input value.” The stronger statement “every object with that prototype passes” would be unsupported because line 7 also checks symbols. This is a reviewer’s reading of the source. There was no generated answer to grade in this run. [Indexed lines 6–7](https://github.com/sindresorhus/is-plain-obj/blob/666df7c10035f7e26f27ec214fe5ae3173435f34/index.js#L6-L7)

## Provisioned Ollama results

The pinned Qwen2.5-Coder 0.5B Q4_K_M model ran on CPU through Ollama 0.40.21. The resume check found both loopback services healthy, the model unloaded at rest and 1,031 MiB of available physical memory at inspection. The application unloads weights after each request. The generation check used the installed files and existing snapshots.

**Answer contract.** The model selects a numbered source line and copies a short identifier or expression. The server verifies that the answer occurs in that line and constructs the citation from the stored snapshot. A mismatch yields sources only. The earlier model-copied quote could exhaust the token budget. The numbered-line scheme avoids copying long quotes. Extractive mode provides candidate code, and can still select the wrong code for a question.

**Frozen dataset.** Of 24 answerable questions, 5 returned extracts and 19 returned sources only after evidence validation failed. All 6 unsupported questions returned insufficient evidence. All 65 returned evidence and citation ranges matched the snapshot checks. Median generation-attempt latency across the 24 answerable questions, including rejected output, was 2.98 s. Per-turn model output, tokens and timings (historical local artifact: generation-observed.json)

| Question target | Extract | Review against cited line and indexed implementation |
|---|---|---|
| Constructor storing x | Foo | Correct name. Test file line 5 declares the constructor. The assignment is on line 6. |
| Null-prototype expression | isPlainObject | Incorrect. Line 1 names the function. The requested expression is on line 7. |
| Concurrency validator | validateConcurrency | Correct name. Line 144 declares it. Line 145 contains the validation condition. |
| Decrement active count | simpleTask | Incorrect. The benchmark declaration does not show the decrement in the implementation. |
| Enqueue a queue item | queueItem | Incorrect. Line 51 creates the item. Line 57 enqueues it. |

Under a strict rubric requiring the answer to address the question **and** the cited line alone to demonstrate the requested behavior, **0/5** passed. Two names were correct when checked against neighboring code. The other three answers missed the target.

**Live repeat.** Each cold call started with unloaded weights. Each warm call followed an explicit preload with the same CPU options. Residency was checked through Ollama before timing. Times below include retrieval and localhost response handling. Two questions per condition demonstrate latency on this laptop and do not establish a distribution. Repeat measurements (historical local artifact: generation-latency-repeat.json) and previous measurements (historical local artifact: generation-latency.json)

| Live question | Cold | Warm | Observed outcome |
|---|---:|---:|---|
| Which function checks for an ordinary JavaScript object? | 4.462 s | 2.081 s | Correct identifier on both calls. The citation shows the declaration. The implementation on lines 2 through 7 establishes behavior. |
| How many iterations does runLoop perform per input? | 2.921 s | 2.082 s | Both generations failed evidence validation. The implementation loops to 1e8. |
| Which SMTP host delivers password resets? | 0.061 s | ? | Insufficient evidence, zero generation time. |

The affected workspace suite passed all 12 tests, including rejection of an invented answer paired with a real line ID. [Reproduction commands](../README.md#optional-ollama-generation)

## Final evidence-first MVP

Qwen2.5-Coder 0.5B Q4_K_M (digest 4ff64a7f502a), portable Ollama 0.40.21, CPU, two inference threads and one generation slot. Windows reported 917 MiB available before the run. The 640 MiB preflight, 1,024-token context, 20-second deadline and immediate model unload remained active. Dependencies and weights were already present.

**Diagnosis and outcome.** Hybrid retrieval historically found the target symbol first on 18/24 cases. In both the previous and current chat evaluations only 19/24 assembled contexts contained the labeled line. The implementation now considers ten candidates, prioritizes exact symbol mentions and reserves space for the second excerpt. With the old copying prompt, only 5/24 returned extracts, and 0/5 fully demonstrated the requested behavior. The current model selects a line or abstains. The server alone constructs and validates the neighboring source range. This prevents invented model prose and keeps declaration and body together for short definitions. A model can still select the wrong implementation.

**Frozen results.** All 24 answerable cases returned extracts; zero returned sources-only. Six of six unsupported cases abstained. All 84 source ranges matched snapshot bytes and pinned URLs. Reviewing the returned extract alone, **8/24** fully supported the requested answer, three were partially relevant and 13 missed it. Median generation-attempt time was 3.405 s. No free-form explanations were produced or scored. Increased extract coverage includes wrong selections. Frozen per-turn evidence and usage (historical local artifact: mvp-final.json)

| # | Question | Returned range | Review |
|---:|---|---|---|
| 1 | What values are rejected before the prototype is read? | benchmark.js L5-11 | Miss. Shows benchmark timing, not the early rejection. |
| 2 | Which line obtains the input object's prototype? | index.js L4-8 | Supported. Reads Object.getPrototypeOf(value). |
| 3 | Where is the Symbol.iterator exclusion applied? | benchmark.js L15-19 | Miss. Invokes the predicate without its iterator check. |
| 4 | How many iterations does the benchmark perform per input? | benchmark.js L1-3 | Miss. Only imports appear. |
| 5 | Which constructor stores x on the current instance? | test.js L5-7 | Supported. Foo assigns this.x = x. |
| 6 | Where does the benchmark pad each display name? | benchmark.js L30-30 | Miss. Shows a sample input, not label padding. |
| 7 | Which empty named function is included as a benchmark value? | benchmark.js L11-13 | Miss. Ends timing rather than declaring the sample. |
| 8 | Which benchmark routine ends the named console timer? | benchmark.js L11-13 | Partial. Ends the timer but omits the routine name. |
| 9 | Where does the loop actually call isPlainObject on the value? | benchmark.js L15-19 | Supported. Shows runLoop calling the predicate inside the loop. |
| 10 | Where is the empty ObjectConstructor test helper defined? | test.js L9-9 | Supported. File and empty ObjectConstructor definition are visible. |
| 11 | Where does the sample declare a class named Class? | benchmark.js L40-40 | Supported. The class declaration appears in the sample. |
| 12 | Which expression checks for a null prototype? | benchmark.js L15-19 | Miss. The predicate call omits its null-prototype test. |
| 13 | Where are OAuth access tokens refreshed? | None | Correct abstention. |
| 14 | What Redis TTL is configured? | None | Correct abstention. |
| 15 | Which SMTP host delivers password resets? | None | Correct abstention. |
| 16 | Which function validates positive integer or infinite concurrency? | index.js L6-12 | Partial. Calls the validator but omits its validation condition. |
| 17 | Where is activeCount decremented before another task starts? | benchmark.js L166-170 | Miss. Shows a benchmark task without the decrement. |
| 18 | Which function dequeues and runs the next item? | index.js L19-23 | Supported. Names resumeNext and shows dequeue().run(). |
| 19 | Where is queueItem enqueued to preserve its asynchronous context? | index.js L53-57 | Supported. Shows the internal resolve function and queue.enqueue(queueItem). |
| 20 | Which function resolves the caller's promise with the running result? | index.js L110-114 | Miss. Pushes promises into an array instead of resolving the caller. |
| 21 | Which function wraps a single function with its own concurrency limiter? | index.js L144-148 | Miss. Validates a number rather than wrapping a function. |
| 22 | Which getter reports how many items are pending in the queue? | index.js L53-58 | Miss. Enqueues work without the pending-count getter. |
| 23 | Where are remaining queued promises rejected with an abort reason? | index.js L32-36 | Miss. Shows task execution rather than queue rejection. |
| 24 | Which method schedules more work after changing concurrency? | benchmark.js L166-170 | Miss. Benchmark task instead of the concurrency setter. |
| 25 | Where does map wait for the scheduled promises together? | index.js L32-36 | Miss. Starts one task without awaiting the mapped group. |
| 26 | Where is rejectOnClear checked for a boolean? | index.js L78-82 | Partial. Branches on rejectOnClear but does not check its type. |
| 27 | Which wrapper forwards its rest arguments to the limited function? | index.js L133-137 | Supported. Wrapper accepts rest arguments and forwards them. |
| 28 | Which Stripe webhook signing secret is configured? | None | Correct abstention. |
| 29 | How does the Kubernetes ingress terminate TLS? | None | Correct abstention. |
| 30 | Which MongoDB collection stores invoices? | None | Correct abstention. |

**Additional held-out questions.** These three questions were written after the selection implementation and before running it. Both answerable cases included the gold line in the assembled sources. The selected runBenchmarks excerpt showed runLoop (wrong routine), and the resumeNext excerpt showed enqueue rather than the condition for dequeueing. Neither fully supported the answer. The unsupported LDAP question correctly abstained. All eight ranges matched. [Inputs](held-out-extra.json) and observations (historical local artifact: extra-final.json)

**Live latency.** Elapsed time covers the authenticated message request, retrieval, inference, validation and response decoding. Model load or preload is excluded from warm timing only. Residency was checked before each call. Each value is one observation. For the ordinary-object question the returned loop calls the expected symbol but does not show its test. For the iteration question the returned timing routine omits the loop bound. Opening broader sources remains important. Timings, outputs and residency (historical local artifact: mvp-final-latency.json)

| Question | Cold | Warm |
|---|---:|---:|
| Ordinary object | 4.575 s | 1.987 s |
| Loop iterations | 2.875 s | 2.036 s |

SMTP abstained in 54 ms with zero generation. Historical results above used the old contract and are retained for comparison.

From the project root, use these commands with Ollama running. Set an output path in .local to preserve the recorded artifacts. The evaluator uses restored SQLite snapshots; on low-memory laptops stop the app for the offline dataset run and restart it before the live timing command.

```powershell
.\.venv\Scripts\python.exe evaluation/run_mvp.py --generation-only --output .local/repeat.json
.\.venv\Scripts\python.exe evaluation/run_mvp.py --generation-only --dataset evaluation/held-out-extra.json --output .local/extra-repeat.json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-generation.ps1
```
