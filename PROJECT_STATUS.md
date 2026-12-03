# Smallville project status

## Gemini text generation

- The active branch is `gemini-integration`. The workspace uses the existing Python 3.9.12 virtual environment.
- `gemini_client.py` calls Gemini's REST API with the existing `requests` dependency. It reads `GEMINI_API_KEY` and optional `GEMINI_MODEL` from the process environment. The default model is `gemini-3.5-flash-lite`.
- The original prompt wrapper signatures are retained. The legacy completion wrapper maps temperature, output token limit, top-p and stop sequences to Gemini. The current templates use non-streaming requests and zero penalties. Prompt validation and cleanup remain in the wrappers.
- The transport makes at most three attempts for retryable HTTP statuses. A 429 requires a usable numeric `Retry-After` delay of at most 30 seconds. Timeouts fail immediately because a timed-out request may have already been processed. Terminal request errors propagate through the prompt retry loops.
- The backend and prompt modules imported with both API keys absent. Eleven mocked tests passed using the existing virtual environment.

Run the offline suite from the workspace root in PowerShell.

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s reverie/backend_server -p test_gemini.py -v
```

## How the components fit together

Reverie advances the simulation clock and coordinates the personas. A persona perceives the map, retrieves relevant memories, plans or reflects, and selects an action. Prompt templates and wrappers translate those decisions into text requests and parse the answers. Associative memory stores vectors for retrieval. Django presents the map and reads recorded movement for replay.

## Phase 2 save and load

- Scratch saves `curr_time`, `act_start_time`, and `chatting_end_time` as JSON null when unset. The loader accepts missing optional fields and preserves the existing date format. Loading a missing action start no longer clears the persona clock. Associative-memory expiration was already nullable, while node creation time and the simulation clock are required.
- A failed step restores all personas and affected maze events, preserves the step counter and clock, and publishes no movement for the failed step. Terminal Gemini errors now propagate out of two conversation and action fallbacks. The CLI reports where the run stopped.
- Save serializes memories before replacing checkpoint files and writes metadata last. If file publication raises an exception, it restores previously replaced files when the filesystem permits. If the browser has yet to post an environment frame for the saved step, save reconstructs that frame from the last committed movement.
- All 18 offline tests passed in Python 3.9.12. They cover `fin` at step 0, timestamp compatibility, a mocked Gemini 429 after another persona changed state, save after a failed step, checkpoint write failures, and saving and resuming a committed step before the next browser frame.

Run the full offline suite from the workspace root in PowerShell.

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s reverie/backend_server -v
```

## Existing simulation data

`my-first-simulation` was inspected read-only. All 17 JSON files parse and all expected base JSON paths are present. Metadata and the environment are at step 0, there are no movement records, and all three agents have empty associative nodes and embeddings. Isabella's spatial memory includes Ryan Park's apartment beyond the seed, while her scratch file matches the seed. Her keyword-strength file differs only in formatting. The run is structurally complete at step 0 and contains a partial memory update consistent with the earlier failed save. Treat the base as the clean startup source.

## Remaining limitations

- Checkpoint publication is atomic per file. A hard shutdown during multi-file publication or a filesystem failure during rollback can still leave a mixed checkpoint.
- Step rollback is local. It does not undo consumed API quota or restore random-number state. It copies in-memory personas once per step, which adds overhead for large memories. The pre-existing save format does not persist transient maze object events or associative-memory last-accessed times.
- Browser replay and live Gemini behavior remain unverified.

## Phase 3 Gemini memory embeddings

- The default is stable `gemini-embedding-2` at 768 dimensions. It supports 128 through 3072 dimensions. `GEMINI_EMBEDDING_MODEL` and `GEMINI_EMBEDDING_DIMENSIONS` configure the embedding space independently of the text-generation model. Requests reuse `GEMINI_API_KEY` and the existing REST transport.
- Memories use Google's document format and searches use its paired query format. With the optional `gemini-embedding-001` model, the corresponding retrieval task types are sent as API fields. Text preprocessing replaces line breaks with spaces and trims text, with a fixed placeholder for empty input. Returned vectors are L2-normalized after dimension, finite-value, and nonzero-norm checks.
- Stores record provider, model, dimensions, normalization, document and query task configuration, and preprocessing alongside vectors. The loader accepts empty untagged seeds and rejects incompatible populated stores before retrieval. An already-loaded memory also detects changes to the process embedding settings.
- Standard synchronous `embedContent` requests send one text per request. The transport uses 5-second connect and 30-second read timeouts, at most three attempts for retryable HTTP failures, and stops on a 429 without a short usable numeric retry delay. Errors reach the existing step rollback.
- The process caches up to 256 successful normalized vectors by model, dimension, role, and normalized text. Failures are not cached. Agent memories reuse saved vectors, and migration deduplicates normalized document text across personas before publishing a staged copy.
- Google lists standard Embedding 2 text requests as free on the Free tier and $0.20 per million input tokens on paid projects. Exact RPM, TPM, RPD, billing tier, and access for this project must be checked in AI Studio before any approved live calls. Free-tier text can be used to improve Google's products. [Model and pricing](https://aistudio.google.com/docs/models/gemini-embedding-2) ? [Rate-limit documentation](https://aistudio.google.com/docs/rate-limits)
- The revised dependency lists retain the original typing-extensions pin and omit OpenAI. The local embedding modules and optional inference requirements were removed. The existing Python 3.9.12 environment was used without installing packages or downloading weights.
- All 29 offline tests passed. They cover payloads and caching, quotas and timeouts, rejection of mixed spaces, migration and retrieval on temporary forks, and rollback after a mocked embedding failure. The seed simulations and `my-first-simulation` were preserved. Live interoperability, semantic quality, and project quotas remain unverified.

## Development and live execution

Codex handles code changes and offline tests with mocked Gemini responses. The user runs live API tests and simulations manually from PowerShell with a confirmed Free-tier project and an existing process-scoped `GEMINI_API_KEY`.

Run the standalone smoke test from the repository root in the PowerShell session that has the key.

```powershell
$env:GEMINI_EMBEDDING_MODEL = "gemini-embedding-2"
$env:GEMINI_EMBEDDING_DIMENSIONS = "768"
& .\.venv\Scripts\python.exe .\reverie\backend_server\smoke_test_embeddings.py
```

The script uses the production embedding client and synthetic text. It permits one HTTP attempt, disables retries, checks parsing and vector validity, records HTTP latency, and checks that the identical lookup reuses the process cache. A missing key exits before dispatch. Exit code 0 means PASS and 1 means FAIL.

All 34 offline tests passed in Python 3.9.12, including 5 new smoke-test cases. Codex made no live request.

## Phase 3 manual live verification

The user ran the synthetic smoke test on the confirmed Free-tier project. `gemini-embedding-2` authenticated and returned a parseable embedding with 768 finite values and an L2 norm of 1.000000000. The single HTTP attempt took 734.8 ms. An identical lookup reused the cache with zero additional HTTP requests.

## Phase 4A API monitoring and quota protection

- The shared REST transport accounts for dispatched attempts, full response successes and failures, retries, blocked attempts, HTTP latency, and available token metadata. Embedding cache hits and misses are measured separately. Reports break down each operation by model for the session and for each simulation step.
- Optional generation and embedding limits cap dispatched attempts per process, per simulation step, and per model in a rolling 60-second window. Retries reserve budget before dispatch. A rejected request raises a Gemini error that reaches the existing rollback. Consumed attempts and token reports live outside the simulation state and survive rollback.
- The backend prints step summaries and supports the `usage` command for session totals. Step limits accumulate across failed retries of the same numbered step within the process. Limits and counters are process-local. Project-wide daily usage and token quotas still need to be checked in AI Studio.
- All 40 offline tests passed in Python 3.9.12, including 6 new monitoring and quota tests. The rollback test verified that a blocked generation request causes no extra HTTP attempt and that previously consumed usage remains recorded. Phase 4A made no live calls and did not start a simulation.
- The README records the manual PowerShell commands for the first three-agent step, including loopback binding, a new simulation name, and configuration using the project's actual quota headroom.

## Confirmed Free-tier quotas and first live run settings

The user confirmed these limits for their project in Google AI Studio. Local limits count HTTP attempts, including retries.

| Model | Project RPM | Project input TPM | Project RPD | Local RPM | Local session cap | Local step cap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.5 Flash-Lite | 15 | 250,000 | 500 | 12 | 100 | 100 |
| Gemini Embedding 2 | 100 | 30,000 | 1,000 | 80 | 200 | 200 |

Positive local RPM limits now pause until a slot opens in the rolling 60-second window. The backend prints the wait and includes it in usage summaries. Session and step caps still fail before dispatch and roll back the step. Zero RPM blocks immediately. The full offline suite passed with 42 tests. No live request or simulation was started.

A first-pass estimate for a midnight start with 6?8 a.m. wake-up times is about 75?84 generation calls before decomposition, reactions, and retries. The estimate includes six wake-up and broad-plan calls, 48?54 hourly prompts, and roughly 21?24 action/object prompts. A schedule diversity rerun can add 24 generation calls per agent, so 100 is a trial cap and may abort initialization. Base perception has up to eight events per agent and each agent embeds one plan, for roughly 27 embedding lookups before optional reactions or reflections. The 200-attempt embedding cap has ample expected headroom.

Local RPM controls do not enforce input TPM, RPD, or usage by other processes. At full local RPM and with no other project traffic, the project's TPM divided by local RPM is about 20,833 input tokens per generation request or 375 per embedding request on average. Initial document embeddings should usually be short. Check actual token usage and provider quota in AI Studio, especially for longer input or other project traffic.

The first live run should fork `base_the_ville_isabella_maria_klaus` as `gemini-first-live`, use the limits above, and issue only `run 1`. Record `usage` before `fin`. A failed attempt can consume quota despite rollback. Review usage and project headroom before retrying.

## First live simulation attempt

The user reported 31 successful generation requests and 7 successful embedding requests, with zero HTTP failures, retries, or budget blocks. Generation used 31,371 input and 1,079 output tokens and scheduled eight local RPM waits totaling 98 seconds. Embeddings used 182 input tokens.

A read-only audit of `gemini-first-live` found a valid step-0 checkpoint at February 13, 2023, 00:00:00. All 17 JSON files parse, the step-0 environment names match metadata, and the scratch and associative-memory loaders accepted all three agents. Each agent has an empty node and vector store with the expected Gemini Embedding 2 configuration at 768 dimensions and client L2 normalization. There is no `movement/0.json` or `environment/1.json`. The available files do not establish an advance to step 1 or persist any live memory vectors. The recovered traceback identifies why no movement was published, as described below.

## Frontend camera and clock

The live simulator and standard replay now share mouse-wheel zoom, zoom buttons, full-map fit, pointer dragging, camera reset, and arrow-key panning. A toolbar displays the checkpoint-derived simulation date and time before the first movement frame and updates it once per frame. The camera operates independently of agent sprites and leaves map and simulation data intact.

The 42 Python offline tests, Node camera regression checks, Django system check, and offline Django template rendering checks passed. Browser rendering and animation playback were not exercised in this pass.

## Prompt compatibility and mocked first step

- The recovered `gemini-first-live` traceback shows Isabella's sleeping plan stopped while reading the state of a bed. The JSON wrapper returned `False` after unsuccessful validation and ignored the configured fallback. The object-state prompt then fell through without returning its usual pair, causing the index operation in planning to fail. The exact rejected model text is unavailable.
- The legacy and JSON wrappers now distinguish model-content rejection from operational Gemini errors. JSON examples are encoded correctly, and the parser accepts raw and fenced JSON. Invalid text gets bounded validation attempts and a typed fallback. Transport, quota, and budget errors still propagate to step rollback. Diagnostics identify the prompt and rejection category without logging the rejected text.
- The audit fixed other conditional returns, event triple fallbacks, task decomposition duration handling, arena selection fallback, and conversation result shapes. Hourly schedule cleanup selects the requested row and strips repeated time, activity, and speaker prefixes while retaining internal punctuation. It also uses a larger output allowance and no newline stop. Gemini responses marked `MAX_TOKENS` are rejected and retried within the prompt budget. The historical cause of truncation cannot be established without the original outputs.
- All 47 offline tests passed in Python 3.9.12. The suite reproduced the bed/sleeping failure with mocked HTTP 200 responses and exercised a complete step on a temporary three-agent fork. The real cognition and persistence paths published movement, advanced the clock by ten seconds, saved event and thought memories with validated embeddings, and reloaded at step 1. No live call or simulation run was made. The original `gemini-first-live` checkpoint and base data were preserved.

## Phase 6A first successful live step ? closed

- Audited `gemini-second-live-02` read-only. The checkpoint is at step 1 on February 13, 2023 at 00:00:10. All 19 JSON files parsed. Movement frame 0 records a start time of 00:00:00 and lists the same three agents as both environment frames. Its destinations match `environment/1.json` for Isabella (73, 14), Maria (123, 57), and Klaus (127, 46).
- Each agent's original and active daily schedule totals 1440 minutes and has nonempty activity names. The active schedules have one zero-minute sleeping entry each, from the existing schedule padding. All three are sleeping at this checkpoint. The associative stores contain 7 nodes and vectors for Isabella, 7 for Maria, and 6 for Klaus. Each node's embedding key exists and all vectors load under the expected Gemini Embedding 2 configuration at 768 dimensions with L2 normalization. The backend reloaded at step 1 on a temporary copy without a Gemini request.
- User-reported usage was 93 generation attempts, 78 successes, 15 failures, zero retries and zero blocks, 79,806 input and 2,159 output tokens, and 39 RPM waits with 345.3 seconds scheduled. Embeddings reported 14 successful attempts, zero failures, and 6 cache hits / 14 misses. The checkpoint contains no request-level diagnostics. The failure count alone cannot identify HTTP status or response rejection reasons. The original terminal diagnostics would be needed to classify the 15 failures.

## Phase 6B clock and character display ? closed

- The saved movement timestamp is the frame start time. The old browser used it as the displayed clock and held it after playback. Django now derives the frame completion time by adding the simulation duration per step, and the browser applies it only when the animation finishes. Saved data is unchanged.
- The simulator and standard replay now load the original directional character atlases, generate per-character walking sequences, and show optional world-positioned name labels. The camera controls remain in place. Standard replay starts from the requested environment frame when available and no longer writes environment frames during playback.
- All 47 backend tests, four Django view regressions, both Node frontend regressions, and the Django system check passed. The sprite test exercises the actual shared update loop with mocked graphics objects. The user subsequently passed all eight manual checks on the saved `gemini-second-live-02` replay: map loading, distinct Isabella/Maria/Klaus appearances, the names toggle, label alignment during zoom, label alignment during pan, fit entire map, reset camera, and the clock advancing from 00:00:00 to 00:00:10.

### Outstanding limitations

- Walking animations during sustained movement have not been manually verified.
- Extended autonomous simulation has not been tested.
- The cause of the 15 failed generation requests remains undetermined.

### Readiness to continue from step 1

The audited checkpoint is ready for a controlled continuation test on a new fork. At 00:00:10, all three agents have ongoing sleeping actions scheduled through 08:00 and are well above the reflection trigger. The next step is on the same simulation date, so daily planning should be skipped. Sleeping also suppresses social reactions. New observations can still require embeddings and importance scoring, and a new process starts with an empty in-process cache while keeping saved vectors.

Expect zero to a handful of generation and embedding requests on an uneventful step. With attention bandwidth 8 per agent, the normal perception path can consider up to 24 events across three agents, before deduplication and cache reuse. Only new observations can consume embedding requests, and idle observations skip Gemini importance scoring. Validation attempts and transport retries can increase generation HTTP attempts. Use these as code-based estimates, pending a live continuation measurement.

Start the backend manually with the existing models, embedding dimensions, and limits. Fork `gemini-second-live-02` into an unused name such as `gemini-second-live-02-resume-01`. Confirm the live view opens at 00:00:10, run exactly one step, capture the step summary and `usage`, then use `fin`. On the fork, verify `movement/1.json`, `environment/2.json`, and checkpoint step 2 at 00:00:20. Preserve the source. If anything fails, capture the validation messages or traceback before deciding whether to retry.

## Continuation checkpoint found

Offline preflight reloaded the original step-1 checkpoint and verified that all 19 source JSON files were unchanged. The existing `gemini-second-live-02-resume-01` fork already records step 2 at February 13, 2023, 00:00:20. Movement frame 1 starts at 00:00:10 and its destinations match environment frame 2 for all three agents. No usage report was available from these checkpoint files. No API request was made during the preflight. If another fresh fork is needed, `gemini-second-live-02-resume-02` was unused at this check.
