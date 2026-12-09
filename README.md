# FinGround

[![CI](https://github.com/RudraMantri123/finground/actions/workflows/ci.yml/badge.svg)](https://github.com/RudraMantri123/finground/actions/workflows/ci.yml)

**Faithfulness-first Financial RAG over SEC filings — a system that grounds every
answer in cited evidence, abstains when the filings can't support one, and a
benchmark that measures *hallucination*, not just correctness.**

Most RAG demos optimize "did it get the right answer?" In high-stakes finance the
more dangerous failure is a confident, well-written answer that isn't supported by
the source — or an answer to a question the filings never address. FinGround is
built around that failure mode: answers carry inline `[C#]` citations back to
specific 10-K sections, the system refuses when evidence is weak, and the
evaluation harness scores four dimensions including an explicit, human-validated
**faithfulness / hallucination** metric.

**What the benchmark has already caught** (details in [Results](#results)):

- A **silent context-truncation bug** that cost 8× correctness and 90× hallucination
  with identical model weights — configuration, not parameters.
- Three free **"finance-specialized" models losing to their general base model** on
  every grounding metric; one of them never refuses an unanswerable question.
- A judge whose **faithfulness verdicts agree with humans at κ = 0.84** — and whose
  correctness verdicts (κ = 0.49) are honestly flagged as the weak link. That is
  measured on 13 hand-written examples labelled by one person, the author.

**What it does not show yet.** Grounded is not the same as right: the best
configuration is faithful on every judged claim and still **correct on only about
half to two thirds of 15 answerable questions** (0.47 for the best local model,
0.53 and 0.67 on two runs of the hosted gate model). The 20-question gold set
contains no question about a financial figure, a comparison between companies or
a change between years; a 130-question draft that adds those is committed but not
yet human-reviewed. See [Limitations](#limitations).

---

## Motivation

- **Hallucination is the tail risk that matters.** A wrong number in a financial
  summary, stated fluently and without a source, is worse than a refusal. FinGround
  rewards abstention over guessing and measures unsupported-claim rate directly.
- **Grounding must be verifiable.** Every retrieved chunk and every citation traces
  to a specific filing, item/section, and character span. "Trust me" is not a
  citation.
- **Evaluation is the product.** The differentiator here isn't the retriever — it's a
  harness that decomposes each answer into atomic claims and checks whether the
  *cited* evidence actually supports them, validated against human labels
  (Cohen's κ).

---

## Architecture

1. **Ingest:** SEC EDGAR 10-K filings are converted to text, split by Item, and chunked with provenance.
2. **Index:** BM25 (sparse) and FAISS + BGE (dense).
3. **Retrieve:** hybrid search fused with RRF, then a company filter and a cross-encoder rerank.
4. **Answer or refuse:** an evidence gate refuses off-topic questions without an LLM call; otherwise the LLM answers from the excerpts only, with citations, or refuses when they do not support an answer.
5. **Evaluate:** an LLM judge scores correctness, citation accuracy and faithfulness; refusals are scored for calibration; the judge is validated against human labels.

When the query names a corpus company, retrieval prefers that filer's chunks (an
Apple question is never answered with — or cited to — another company's filing);
a cross-encoder (`ms-marco-MiniLM`) then reranks the fused pool for precision,
degrading gracefully to RRF order when the model can't be downloaded.

Refusal has two layers, and they do different jobs. The **evidence gate** (best
dense cosine below 0.52 ⇒ refuse, no LLM call) only catches questions unrelated
to the filings: it fires on 20 of 20 off-topic questions and on 0 of 115
answerable ones. It does **not** catch in-domain questions the filings cannot
answer ("What was JPMorgan's closing share price on March 15?"): those retrieve
passages as similar as answerable questions do (AUC 0.66 on 35 traps; the
reranker's score is no better at 0.68), so the gate fires on none of them. Every
refusal of an in-domain trap comes from the **model**, which is instructed to
abstain when the excerpts don't support an answer. Reproduce with
`python scripts/eval_evidence_gate.py` (`results/evidence_gate.json`).

---

## Results

Numbers below come from real runs of `scripts/run_benchmark.py` over the 20-question
FinGround gold set, judged by an LLM-as-judge (see **Evaluation methodology**).
Only models that actually ran are listed — numbers are never invented. The
`Judge` column records which LLM judged each row.

> ### 🌍 Help wanted: hosted-model evals
>
> This leaderboard was produced on a machine with **no paid API keys**, so every
> scored model so far runs locally via Ollama. GPT-4o, GPT-4o-mini, and Claude
> are fully supported — someone with a key just needs to press the button.
> **If you have an OpenAI or Anthropic key**, you can put a hosted model on the
> board in ~10 minutes and typically under $1–2:
>
> ```bash
> make setup && make ingest && make index
> .venv/bin/python scripts/run_benchmark.py --models openai:gpt-4o --judge openai:gpt-4o
> make charts && make readme
> ```
>
> Results **merge** — your run only touches your model's row. Open a PR with the
> updated `results/results.csv` and the `results/runs/<model>.jsonl` audit dump.
> Full steps and checklist: [CONTRIBUTING.md](CONTRIBUTING.md).

<!-- RESULTS_TABLE_START -->
| Model | Correctness ↑ | Citation acc ↑ | Hallucination ↓ | Refusal cal ↑ | Cite coverage ↑ | Failure ↓ | Latency p50 / p95 (s) | $/request | n | answered | Judge |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ollama:llama3 | 0.467 [0.21, 0.71] | 0.900 [0.79, 1.00] | 0.007 [0.00, 0.02] | 1.000 [1.00, 1.00] | 0.467 | 0.050 | 50.28 / 67.78 | 0.000000 | 20 | 15 | ollama:llama3 |
| ollama:martain7r/finance-llama-8b:q4_k_m | 0.214 [0.00, 0.44] | 0.415 [0.23, 0.60] | 0.512 [0.32, 0.71] | 0.567 [0.42, 0.77] | 0.000 | 0.600 | 107.15 / 246.99 | 0.000000 | 20 | 18 | ollama:llama3 |
| ollama:0xroyce/plutus:latest | 0.500 [0.25, 0.77] | 0.803 [0.64, 0.93] | 0.207 [0.07, 0.38] | 0.500 [0.50, 0.50] | 0.050 | 0.300 | 57.90 / 120.59 | 0.000000 | 20 | 20 | ollama:llama3 |
| ollama:jjansen/adapt-finance-llama2-7b:latest | 0.267 [0.06, 0.47] | 0.708 [0.51, 0.87] | 0.420 [0.23, 0.60] | 0.600 [0.50, 0.83] | 0.684 | 0.600 | 12.50 / 30.39 | 0.000000 | 20 | 19 | ollama:llama3 |

Brackets: bootstrap 95% CI (1,000 seeded resamples over questions). Cite coverage: share of answers where every sentence carries a valid `[C#]`. Failure: (exceptions + answers with any judge-unsupported claim) / n. Latency: LLM generation time, p50 / p95.
<!-- RESULTS_TABLE_END -->

The same numbers as charts: `results/charts/` (regenerate with `make charts`).

**Judge validation** — the whole benchmark is only as trustworthy as its judge, so
we measure judge-vs-human agreement on the committed human labels:

<!-- JUDGE_VALIDATION_START -->
Judge model: `ollama:llama3` · n = 13 examples

| Axis | Raw agreement | Cohen's κ |
|---|---|---|
| Correctness | 76.9% | 0.494 |
| Faithfulness | 92.3% | 0.843 |
<!-- JUDGE_VALIDATION_END -->

> **Run context.** The committed numbers were produced on a machine with no hosted
> API keys, so every scored model runs locally via Ollama, and `ollama:llama3`
> serves as the fixed judge for all rows (comparable scores; disclosed weakness: an
> 8B judge is noisy on correctness and may favor its own model family). Re-run with
> your own keys to populate the hosted-model rows. Small-n numbers throughout;
> treat as directional.
>
> **Finding: "finance-tuned" ≠ better grounded financial QA.** Three free models
> claiming finance specialization were benchmarked against the general llama3-8B
> baseline on the identical pipeline. The baseline won on every grounding metric —
> near-zero hallucination (0.007), top citation accuracy (0.900), and perfect
> refusal calibration. `plutus` edged correctness (0.500 vs 0.467) but answered
> **all five unanswerable questions** (refusal calibration 0.500 — it never
> refuses) with ~30× the baseline's hallucination rate. `finance-llama-8b`
> (tuned on 500k finance examples) scored worst across the board — domain
> fine-tuning appears to have eroded the instruction-following (inline citation,
> abstention) that grounded RAG depends on. `adapt-finance-llama2-7b` carries a
> hard 4K context window against our ~4-5K-token prompts, so its inputs truncate;
> its scores mostly measure that limit. Marketing claims are not grounding
> guarantees — measure.
>
> **A measured lesson in silent truncation.** An earlier committed run scored
> correctness 0.067 / hallucination 0.833 for llama3. The cause was not the
> model: Ollama's default ~2k `num_ctx` silently truncated the front of the
> RAG prompt, cutting off the system rules and the question itself. Fixing
> `num_ctx` (plus excerpts-first prompt order, semantic refusal detection, and
> company-aware retrieval) moved correctness to ~0.5 and hallucination to ~0.01
> — an 8× / 90× swing from configuration, not parameters. The eval harness is
> what made the bug visible.

---

## Evaluation methodology

Four metrics, each defined in `src/finground/eval/metrics.py` (pure, unit-tested)
and fed by the judge in `eval/judge.py`:

| Metric | What it asks | How it's scored |
|---|---|---|
| **Answer correctness** | Does the answer match the gold answer in meaning? | LLM judge (binary), over answerable questions that were answered. A lexical proxy (`token_f1` + gold-number recall) is also available. |
| **Citation accuracy** | Does each *cited* chunk actually support the answer? | Fraction of cited chunks the judge marks as genuinely supporting. |
| **Faithfulness / hallucination** | Are the answer's claims backed by the cited evidence? | Answer is decomposed into atomic claims; hallucination rate = fraction unsupported by any cited chunk. |
| **Refusal calibration** | Does it abstain iff it should? | Balanced accuracy over the answer/abstain decision (mean of answer-recall and refusal-recall) so "always answer" and "always refuse" both score 0.5. Full confusion matrix retained. |

**LLM-as-judge.** One structured JSON call per answered question returns: the
per-claim support labels (faithfulness), per-citation support labels (citation
accuracy), and a correctness verdict against the gold answer. Refusals are not sent
to the judge — correctness/faithfulness are undefined for an abstention; those are
captured by refusal calibration instead.

**Human validation (essential, not skipped).** `eval/validate_judge.py` runs the
judge over `results/human_labels/seed_labels.jsonl` — self-contained examples
spanning contradictions, wrong numbers, fabricated additions, and correct-but-
mis-cited answers — and reports **Cohen's κ** between judge and human labels for
both correctness and faithfulness.

**Datasets.** The primary set is the FinGround gold set (`results/gold_set.jsonl`),
written to be answerable — or deliberately *not* answerable — from the exact filings
we ingested, so correctness and refusal signals are clean. It includes a
**geoeconomic** category (trade / tariff / export-control exposure drawn from
risk-factor sections). A FinanceBench (`PatronusAI/financebench`) loader anchors to a
public dataset; because its evidence lives in specific filing versions, it is
optionally restricted to the companies in our corpus (coverage caveat below).

**Retrieval eval (CI gate).** Retrieval is scored separately from generation, for
free and without LLM calls. Answerable gold items carry phrase-based `evidence`
labels that survive re-chunking. `scripts/eval_retrieval.py` reports recall@k,
MRR@10 and nDCG@10 for BM25, dense, hybrid RRF and hybrid + rerank. CI runs it on
every push against a committed fixture corpus and fails if any metric drops below
`results/retrieval_thresholds.json`. CI measures *retrieval on the fixture*; the
leaderboard above measures *generation on the full corpus*. Details and current
numbers: [docs/retrieval_eval.md](docs/retrieval_eval.md).

Whether hybrid search and reranking earn their place depends on which questions
you ask. On the 15 reviewed gold questions (full corpus) they do not: BM25 alone
reaches recall@10 of 0.81, hybrid + rerank 0.80. On the 100 answerable questions
of the unreviewed draft set, which adds figures and cross-company questions, they
do (`results/retrieval_eval_full_draft.csv`):

| Config | Recall@5 | Recall@8 | Recall@10 | MRR@10 |
|---|---|---|---|---|
| BM25 | 0.550 | 0.635 | 0.655 | 0.411 |
| Dense | 0.510 | 0.675 | 0.735 | 0.437 |
| Hybrid RRF | 0.620 | 0.680 | 0.745 | 0.489 |
| Hybrid + rerank | 0.690 | 0.765 | 0.805 | 0.524 |

Hybrid + rerank beats BM25 and dense with 95% intervals that exclude zero; its
lead over hybrid RRF alone (recall@5 +0.07, interval −0.005 to +0.15) is not
established. The draft's evidence labels are machine-drafted, so read this as
provisional. Either way the model sees the top 8 passages, and those contain the
evidence for only about three quarters of questions: retrieval, not generation,
caps correctness.

**Faithfulness gate (CI).** `scripts/eval_faithfulness.py` checks a committed,
judged answer set (`results/faithfulness/`, generated over the same fixture
corpus) on every push, with no LLM: every `[C#]` must name a retrieved chunk,
claims must carry citations, every figure must appear in a cited chunk (after
normalising `$`, commas, million/billion, `%`, parenthesised negatives), trap
questions must be refused and answerable ones answered. It also gates the
committed judge scores (faithfulness, hallucination, citation accuracy) and fails
as **stale** when a prompt (id or file contents), the gate's models, the retrieval
config, the fixture, the gold set, or the answering and judging code (`answer.py`,
`citations.py`, `retrieve.py`, `eval/judge.py`, by file hash) changes without
re-running and committing the judged eval. What this gate proves is narrow: the
committed answers still pass, and they were produced by the code as it stands. It
does not re-answer anything on a push. A live job that does re-generate and
re-judge on `main` exists but needs a `COHERE_API_KEY` repository secret, which is
not set on this repo, so it currently skips. The gate's answerer and judge are the
same Cohere model, which is the self-judging weakness described under Limitations. Details: [docs/faithfulness_gate.md](docs/faithfulness_gate.md).

---

## Reproducibility

From a fresh clone (Python 3.11):

```bash
make setup                      # venv + install (pins in pyproject.toml)
cp .env.example .env            # add keys you have; missing providers are skipped

# Build the corpus + indexes (no API key needed):
make ingest                     # ~8 latest 10-Ks from SEC EDGAR -> data/chunks.jsonl
make index                      # BM25 + FAISS/BGE indexes

# Try it:
make serve                      # http://localhost:8000  (demo UI + POST /query)
# The default answer model is openai:gpt-4o-mini; without OPENAI_API_KEY set
# FINGROUND_ANSWER_MODEL (e.g. ollama:llama3) or the first query returns 503.

# Evaluate (needs at least one LLM: a hosted key, or local Ollama):
python scripts/make_gold_set.py         # (already committed; regenerate if edited)
python scripts/check_gold_draft.py      # validate the 130-item draft expansion + write the review sheet
python scripts/make_human_labels.py     # (already committed)
make benchmark                          # -> results/results.csv
make charts                             # -> results/charts/*.png
make validate-judge                     # judge vs human labels (Cohen's kappa)
python scripts/update_readme.py         # wire this README's tables from results/

make eval-faithfulness          # faithfulness gate on the pinned answer set (no LLM)
make test                       # unit tests (chunking, retrieval, metrics, answering)
make lint                       # ruff + black + mypy
```

Set `SEC_EDGAR_USER_AGENT` in `.env` to a descriptive string with contact info —
EDGAR requires it. Local models: point `OLLAMA_BASE_URL` at a running Ollama and use
`--models ollama:<name> --judge ollama:<name>`. `OLLAMA_NUM_CTX` (default 8192) sets
the context window explicitly — never rely on Ollama's small default, which silently
truncates RAG prompts. Retrieval knobs (`company_filter`, `use_reranker`, `top_k`)
live in `src/finground/config.py`; the reranker downloads from Hugging Face on first
use and falls back to RRF order offline. LLM responses are cached on disk
(`llm_cache/`) so re-runs don't re-bill; generation options are part of the cache
key, so changing them re-generates instead of serving stale outputs.

### Hosted models

Model specs are `provider:model`; only the first colon is the separator, so model ids
may contain `/` or `:`. Each provider is enabled by its key in `.env` (see
`.env.example` for signup links); providers without a key are skipped. Besides
`openai`, `cohere` and the other existing adapters, these are supported:

| Provider | Key variable | Example spec | Live-tested (Nov 2026) |
|---|---|---|---|
| `mistral` | `MISTRAL_API_KEY` | `mistral:open-mistral-nemo` | yes: `open-mistral-nemo` and `ministral-8b` on the free tier (the free tier allowed 0 requests/min for `mistral-small` / `-medium`) |
| `gemini` | `GEMINI_API_KEY` | `gemini:gemini-2.5-flash` | no (unit tests only) |
| `groq` | `GROQ_API_KEY` | `groq:llama-3.3-70b-versatile` | no (unit tests only) |
| `cerebras` | `CEREBRAS_API_KEY` | `cerebras:llama-3.3-70b` | no (unit tests only) |
| `openrouter` | `OPENROUTER_API_KEY` | `openrouter:meta-llama/llama-3.3-70b-instruct:free` | no (unit tests only) |
| `github` (GitHub Models) | `GITHUB_TOKEN` | `github:openai/gpt-4.1-mini` | no: requests returned a placeholder reply, not a model answer |

"Unit tests only" means the request/response handling is covered by mocked tests
but no live call was made from this setup. The committed leaderboard was run with
local Ollama models; Cohere (`command-r7b-12-2024`, `command-a-03-2025`) is also
live-tested.

```bash
.venv/bin/python scripts/run_benchmark.py --models mistral:open-mistral-nemo \
    --judge cohere:command-a-03-2025 --limit 20
```

All six share one OpenAI-compatible adapter (`OPENAI_COMPATIBLE` in
`src/finground/llm.py`; adding a provider is one line). Hosted calls retry on
429/5xx with backoff (honouring `Retry-After`), time out, and never include the key
in logs or errors. Free tiers are rate-limited, so long runs may pause; cached
answers make a stopped run resume. Models without a verified price in `PRICING`
report cost as unknown. Free-tier model availability changes; check the provider's
model list if a spec 404s.

## Observability

Aggregate scores say *that* quality moved; traces say *where*. Every `POST /query`
and every benchmark item produces one trace (`src/finground/tracing.py`), appended
as a JSON line to `traces/YYYY-MM-DD.jsonl` (gitignored). A trace records the
question, model, prompt version (when the prompt is versioned), a SHA-256 of the
exact prompt (raw text only with `FINGROUND_TRACE_PROMPTS=1`), the answer, refusal
and evidence-gate outcome, citation coverage, tokens, cost, cache hit, any error,
the retrieved chunks with dense / BM25 / RRF scores, the candidate order before and
after cross-encoder reranking, and per-span latency for `retrieve.bm25`,
`retrieve.dense`, `retrieve.fusion`, `retrieve.company_filter`, `retrieve.rerank`,
`evidence_gate`, `generate` (and `judge.generate` in benchmarks). The API returns
the trace id in an `X-Trace-Id` header. Tracing costs ~0.1 ms per request and can
never fail a request; `FINGROUND_TRACING=0` turns it off.

```bash
make dashboard        # -> traces/dashboard.html (one self-contained file; open it)
make serve            # ...or browse http://localhost:8000/dashboard (rebuilt per request)
```

The dashboard shows error / refusal / citation-coverage / judge-unsupported rates,
latency p50/p95 and cost per day (per hour when all traces fall on one day), span
latency p50/p95 over time, a model × prompt-version breakdown, the leaderboard with
CIs, and a filterable trace list with drill-down (span waterfall, retrieved chunks,
rerank movement, answer). Traces can also be exported to Langfuse (below).

Leaderboard rows written before these columns existed are filled by
`python scripts/recompute_results.py --latency-from-cache`, which recomputes from
the committed `results/runs/*.jsonl` and recovers per-question latencies by
replaying against the LLM cache — accepting a latency only if the cached answer
matches the committed one byte-for-byte (the recovered means reproduce the
committed `avg_latency_s` exactly). Anything it cannot recompute stays blank.

### Observability with Langfuse

The same traces can be exported to a self-hosted [Langfuse](https://langfuse.com)
for search, filtering and per-trace drill-down. The export is optional: without
`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` (or without the `langfuse` package)
the sink is never created, so tests and CI need no Langfuse.

```bash
pip install -e ".[observability]"              # langfuse SDK (tested with 5.2)
deploy/langfuse/init-env.sh                     # random local-only secrets -> deploy/langfuse/.env (gitignored)
docker compose -f deploy/langfuse/docker-compose.yml up -d
# UI + API on http://localhost:3100 (127.0.0.1 only). The org, project, API keys
# and admin login are created headlessly from deploy/langfuse/.env on first start.

# point FinGround at it (values from deploy/langfuse/.env):
cat >> .env <<'ENV'
LANGFUSE_PUBLIC_KEY=<LANGFUSE_INIT_PROJECT_PUBLIC_KEY>
LANGFUSE_SECRET_KEY=<LANGFUSE_INIT_PROJECT_SECRET_KEY>
LANGFUSE_BASE_URL=http://localhost:3100
ENV
make serve                                      # every POST /query now also lands in Langfuse

docker compose -f deploy/langfuse/docker-compose.yml stop      # stop (keeps data)
docker compose -f deploy/langfuse/docker-compose.yml down -v   # remove containers + data
```

![One trace: retrieval stages with latencies, the evidence gate, and the generation with cost and tokens](docs/img/langfuse-trace-detail.png)

*Self-hosted Langfuse on a laptop, live API queries on Cohere Command R7B. One answered query: 5.1 s end to end, of which retrieval 0.35 s and generation 4.76 s ($0.000237).*

Each request becomes one Langfuse trace whose id **is** the `X-Trace-Id` header, so
a bad answer reported by a user opens directly in Langfuse. Observations are nested
and carry their real start / end times:

| Observation | Type | What it carries |
|---|---|---|
| `finground.query` | span | question, model, answer, refused, citations; ERROR level + message on failure |
| `retrieve` | retriever | query in; retrieved chunks with dense / BM25 / RRF scores out |
| `retrieve.bm25` / `.dense` / `.fusion` / `.company_filter` | retriever | per-stage latency, pool sizes |
| `retrieve.rerank` | retriever | rank movement per chunk (`rank_before` → `rank_after`, `moved`, RRF and cross-encoder scores) |
| `evidence_gate` | guardrail | `best_dense_sim`, threshold, `pass` / `refuse` decision (WARNING when it refuses) |
| `generate` | generation | exact system + user prompt, raw response, model, token usage, cost, temperature, `prompt_version` (as the observation version) |
| `judge` → `judge.generate` | evaluator / generation | benchmark runs only |

Traces are tagged `answered` / `refused` / `error`, `gate:evidence_below_threshold`
when the gate fired, plus the source, model and prompt version, so the trace list
filters by outcome. The exact prompt and raw response are exported to Langfuse
but, unless `FINGROUND_TRACE_PROMPTS=1`, still not written to the JSONL files.

---

## Limitations & honesty

- **Small sample.** 20 gold questions and 13 human labels demonstrate the protocol;
  they are not a statistically powerful benchmark. Kappa on 13 items has wide
  confidence intervals. Scale both before drawing strong conclusions. A 130-item
  draft expansion (100 answerable, 30 traps) is committed in
  `results/gold_set_draft.jsonl` and enters the gold set only after human review.
- **Single-annotator seed labels.** The human labels are author-adjudicated. Real
  validation needs multiple independent annotators and inter-annotator agreement.
- **No numeric or comparative questions in the reviewed gold set.** All 15
  answerable questions ask what one named company says about one topic, and the 5
  traps are far-fetched. Figures, cross-company comparisons, year-over-year changes
  and near-miss traps exist only in the unreviewed draft. Every question names its
  company, so the company filter always applies and is never tested on a question
  that leaves the company out. The numeric-grounding check has 4 figures to check.
- **Correctness is low and noisy.** About half to two thirds of answerable
  questions are judged correct, on 15 questions where one flipped answer moves the
  score by 7 points; two runs of the same hosted model gave 0.53 and 0.67.
- **Slow.** Local answers take tens of seconds at the median; nothing here shows
  interactive latency.
- **API hardening is minimal.** `/query` and `/dashboard` are open unless
  `FINGROUND_API_KEY` is set (then they need an `X-API-Key` header). Callers may
  only request the default model or one listed in `FINGROUND_ALLOWED_MODELS`.
  There is no rate limit; do not expose it to the internet as is.
- **Judge bias & self-judging.** An LLM judge shares blind spots with the models it
  scores; using the *same* local model as answerer and judge (as in the committed
  llama3 row) is the weakest configuration and is disclosed as such. When comparing
  models, a fixed llama3 judge may also favor outputs from its own model family
  (two of the finance models are Llama-3 derivatives, partially leveling this).
  Prefer a stronger, unrelated judge.
- **Model context windows.** The pipeline sends ~4-5K-token prompts; models with
  smaller windows (e.g. Llama-2's 4K) silently truncate and their scores reflect
  that limit, not just their weights. `OLLAMA_NUM_CTX` must exceed the prompt size
  or the same failure occurs by configuration.
- **Data contamination.** LLMs have very likely seen these public 10-Ks in
  pretraining, which can inflate correctness independent of retrieval. Faithfulness
  (claims-vs-cited-evidence) is more robust to this than correctness.
- **Sectioning heuristics.** Item splitting uses a longest-segment heuristic to beat
  the table of contents; unusual filing layouts can mislabel a section (provenance
  still points at real text, just possibly the wrong item label).
- **FinanceBench alignment.** Its gold evidence may reference filing versions we did
  not index, so retrieval can miss the intended passage; treat cross-dataset numbers
  as directional.

---

## How I'd scale this

- **Retrieval:** shard the FAISS index (IVF/HNSW) per company/year; distill the
  existing cross-encoder reranker into the bi-encoder to keep its precision without
  its latency. Cache query embeddings.
- **Answering:** stream tokens; batch retrieval; move the evidence gate to a small
  calibrated classifier over retrieval features rather than a single cosine
  threshold.
- **Evaluation:** a judge ensemble with majority vote and disagreement routing to
  humans; per-category and per-section slices; track judge drift over time
  (bootstrap CIs and CI regression gates are already in place).
- **Data:** incremental EDGAR ingestion (only new filings), 10-Q coverage, and
  XBRL-aware chunking on top of the existing table-aware ingest.
- **Serving:** async workers, per-tenant rate limits, and an answer cache keyed by
  (question, index version) with provenance-stable invalidation.

---

## Repository layout

```
src/finground/       ingest · index · retrieve · answer · citations · prompts · llm · serve · tracing · dashboard · eval/
scripts/             run_ingest · run_index · run_benchmark · eval_retrieval · eval_faithfulness · make_retrieval_fixture
                     make_gold_set · check_gold_draft · make_human_labels · make_charts · make_dashboard · update_readme · recompute_results
results/             results.csv · charts/ · judge_validation.json · gold_set.jsonl · gold_set_draft.jsonl · human_labels/
                     retrieval_thresholds.json · faithfulness_thresholds.json · faithfulness/ (pinned judged answers)
deploy/langfuse/     docker-compose for self-hosted Langfuse
docs/                retrieval_eval.md · faithfulness_gate.md · img/
demo/                static grounded-QA page hitting /query
tests/               156 tests: chunking, tables, retrieval, metrics, answering, LLM adapters, tracing, Langfuse, gates
```

## License

MIT — see [LICENSE](LICENSE).
