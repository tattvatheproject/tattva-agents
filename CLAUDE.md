# CLAUDE.md

Tattva turns an English-captioned YouTube video into timestamp-linked notes and checks every
statement against the transcript before publishing. It is a capstone project: the deliverable
is a Baseline A vs Pipeline B comparison on a 10-video benchmark. Start with `README.md`
(components, results, design pivots) and `data/benchmarks/README.md` (benchmark commands).

## Setup and checks

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env            # ANTHROPIC_API_KEY; models and efforts are set here
set -a && source .env && set +a
.venv/bin/pytest                # offline: fake LLM + fake embeddings, no API calls
.venv/bin/ruff check src tests  # line length 100
```

Run both before every commit. `pytest -m live` hits real YouTube; never needed for code changes.

## Layout

- `src/tattva/gateway/` transcript fetch (English captions only, cache-first)
- `src/tattva/indexing/` 120/20-word passages in local Chroma
- `src/tattva/notes/` sectioned notes generator (map-reduce, section checkpoints)
- `src/tattva/evaluation/` retriever, assertion-level judge, coverage, metrics, re-judge
- `src/tattva/pipeline/` LangGraph flow, A/B runner, `tattva-benchmark`
- `src/tattva/publishing/` Markdown / Google Docs; `src/tattva/mcp/` YouTube MCP server
- `data/benchmarks/` golden annotations (always exactly 10 videos). Transcripts are not committed
  (they belong to the creators): `tattva-fetch-transcripts` restores them from
  `data/transcripts.manifest.json`
- `data/pilots/` Claude pilot runs (Uber `MDUYSMJmi8A`, `s9Qh9fWeOAk`, `LPZh9BOjkQs`)
- `data/archive/` older OpenAI/Qwen runs (do not cite)
- `outputs/` local runs, gitignored

CLIs (see `pyproject.toml`): `tattva-gateway`, `tattva-fetch-transcripts`, `tattva-indexer`, `tattva-notes`, `tattva-run`,
`tattva-benchmark`, `tattva-rejudge`, `tattva-assertion-metrics`, `tattva-retrieval-eval`,
`tattva-coverage`, `tattva-judge-agreement`, `tattva-injection-eval`, `tattva-eval`,
`tattva-youtube-mcp`.

## Decisions already made (don't re-litigate without a reason)

- **Models:** generator `anthropic/claude-sonnet-5-5` at effort `high`; judge
  `anthropic/claude-opus-5-5` at effort `medium`. The judge must be a different,
  at-least-as-capable model; the code refuses to run without an explicit judge.
- **Retrieval:** `top_k=5` (recall@5 94.7% on gold spans). The summary has no citations, so it
  is judged against 15 retrieved passages plus up to 25 passages cited by its key ideas.
- **Metrics:** report the **full re-score** (`tattva-rejudge`), not Pipeline B's carry-forward
  score, which overstates B. Unsupported rate is assertion-level, not item-level.
- **One revision only**, bounded; only revised items are re-judged inside the pipeline.
  Rewrites are minimal edits (only the flagged parts change), and the no-regression guard
  (`pipeline/revision_guard.py`) puts back any revised item whose re-judged verdict is worse
  than its draft's, with no extra model calls.
- **Quality gate is strict:** the three §6 targets (≥95% groundedness, ≥95% citations, ≤5%
  unsupported claims) and every item passing. `EvaluationThresholds.max_failing_items` (default
  0) can allow flagged items but is not used for reported results; `gate_status()` recounts saved
  files. bench_v2's run stored a gate allowing one flagged item, so recount it with
  `gate_status()` rather than reading `passed_gate` from those files.
- **Citation repair** (`pipeline/citation_repair.py`): Pipeline B adds the judge's supporting
  passage to items whose only failure is an incomplete citation, without rewording; wholly wrong
  citations still go to the reviser. Judge rubric deliberately unchanged after human labels.
- **Ragas dropped**; judge independence is checked with human labels and a second judge.
- **Guardrails:** untrusted video content is fenced in every prompt (`tattva/llm/untrusted.py`);
  runs refuse videos over `--max-minutes` 120 (`pipeline/limits.py`); unscored items are
  flagged and incomplete notes never go to Google Drive. New LLM prompts must use `fence()` and
  `UNTRUSTED_CONTENT_RULE`; new publishers must pass model text through
  `publishing/sanitize.py`. Injection-scan hits only warn (publish-time tag), never change scores.
  MCP tools that return video text must add `content_trust` and stay read-only; `refresh` is
  off unless `TATTVA_MCP_ALLOW_REFRESH=1`.

## Conventions

- Every number in a README must come from a saved file in `data/` (copy finished runs out of
  `outputs/` before citing them). Keep READMEs crisp; record changes of direction as a bullet
  under "Design pivots".
- Never overwrite saved eval files; re-judging writes new `*.full_rescore.eval.json` /
  `*.rejudge_<model>.eval.json` files.
- New metrics and CLIs get offline tests (see `tests/test_pipeline.py` helpers: `ScriptedLLM`,
  `_KeywordEmbedding`, `_scripted_factory`).
- Anything that calls a real model costs money: say roughly how many calls before running.
- Never commit `.env` or anything under `outputs/`. Work on a branch and open a PR.

## Gotchas

- With an effort set, LiteLLM turns on adaptive thinking and thinking tokens count against
  `max_tokens`; `LiteLLMClient` adds 4k/8k/16k headroom for low/medium/high. Size `max_tokens`
  for the answer only.
- Account-level LLM errors (credit, key, permission) raise `LLMFatalError` (`llm/client.py`): no retries,
  and batch CLIs stop and print a `--skip-existing` resume hint. Don't catch them as ordinary `LLMError`.
- LangGraph thread IDs are unique per run, and Chroma passage IDs hash the transcript SHA and
  chunking. Don't reuse `--out-dir` state across different settings; `--skip-existing` resumes.
- Changing a prompt means bumping `PROMPT_VERSION` (generator, now `2.3`) or
  `JUDGE_PROMPT_VERSION` (now `2.1`); runs with different versions are not comparable.
- Pilots ran with judge effort `low` and `top_k=3`, so their numbers are not comparable with
  benchmark runs; the Uber re-score in `data/pilots/MDUYSMJmi8A/runs/rescore_medium_summary_ctx/`
  uses current settings.

## Pending work

1. Done: all 10 annotations are human-reviewed; retrieval eval refreshed into
   `data/benchmarks/results/retrieval_eval/`.
2. Done: 10-video benchmark, full re-score and coverage are in
   `data/benchmarks/results/bench_v1/` (local working state in `outputs/bench_v1`).
3. Done: judge–human agreement (50 items, Nandhini L001–025, Srividhya L026–050) is in
   `data/benchmarks/results/judge_agreement/`. Verdict calibration is deferred.
4. Done: benchmark v2 (prompt `2.3`, citation repair, minimal-edit rewrites, no-regression
   guard) with full re-score and coverage is in `data/benchmarks/results/bench_v2/` and the
   README. Next lever: citation accuracy on long videos (`kCc8FmEb1nY` 75.8%).
5. Optional second-judge check: `tattva-rejudge --arms verified baseline_a --judge-model <other>`.
