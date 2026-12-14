# Pilot runs (current models)

Single-video A/B pilots on `anthropic/claude-sonnet-5-5` (generator) and
`anthropic/claude-opus-5-5` (judge), `standard` detail, generator prompt `2.1`, judge prompt `2.0`,
3 judge workers. They are separate from the 10-video benchmark in [`../benchmarks/`](../benchmarks).
Older OpenAI/Qwen runs are archived in [`../archive/`](../archive).
Transcripts are not in the repository: `.venv/bin/tattva-fetch-transcripts` restores each to
`<id>/transcript.json` (see [DISCLAIMER.md](../../DISCLAIMER.md)).

| Video | Run folder | Annotation |
|---|---|---|
| `MDUYSMJmi8A` (Uber AI infra, 94 min) | [`MDUYSMJmi8A/runs/claude_standard`](MDUYSMJmi8A/runs/claude_standard), [`rescore_medium_summary_ctx`](MDUYSMJmi8A/runs/rescore_medium_summary_ctx) | [`annotation.json`](MDUYSMJmi8A/annotation.json) (9 ideas) |
| `LPZh9BOjkQs` | [`LPZh9BOjkQs/runs/claude_standard`](LPZh9BOjkQs/runs/claude_standard) | [`annotation.json`](LPZh9BOjkQs/annotation.json) (10 ideas; removed from the benchmark) |
| `s9Qh9fWeOAk` (system design) | [`s9Qh9fWeOAk/runs/claude_standard`](s9Qh9fWeOAk/runs/claude_standard), [`claude_standard_handoff`](s9Qh9fWeOAk/runs/claude_standard_handoff) | draft only (not human-reviewed) |

Each run folder holds `<id>.{baseline_a,verified}.{json,md,eval.json}`, `<id>.ab_report.json`,
`<id>.run_metadata.json` and, where measured, `*.coverage.json` and
`<id>.verified.full_rescore.eval.json` (Pipeline B re-judged in full, with no carry-forward).
`*/experiments/` holds the summary-retrieval and revision-handoff experiments.

These pilots ran before per-run LangGraph thread IDs existed. Each one used its own SQLite
checkpoint file (recorded in `run_metadata.json`), so none of them reused a thread.
