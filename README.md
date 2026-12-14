# tattva-agents

**Tattva** turns an English-captioned YouTube video into structured, timestamp-linked notes, then
checks every statement against the source transcript before publishing.

```
1 Transcript gateway → 2 Passage indexer → 3 Notes generator → 4 Evidence retriever
   → 5 Notes evaluator → 6 Quality gate + one revision → 7 Markdown / Google Docs publisher
```

All seven components and the YouTube MCP server are implemented and covered by offline tests.

> **Disclaimer:** Tattva is a non-commercial capstone project for learning agentic AI, not a
> paid product. All YouTube videos and their transcripts belong to their creators and rights
> holders. Tattva makes local study notes that link back to the original videos. Transcripts are
> not stored in this repository: `tattva-fetch-transcripts` fetches them to your machine. Not
> affiliated with YouTube, Google or any creator. See [DISCLAIMER.md](DISCLAIMER.md) for
> credits and details.

## Setup

```bash
python3.12 -m venv .venv                 # Python 3.11–3.13
.venv/bin/pip install -e ".[dev]"        # extras: [browser] Playwright, [gdrive] Docs, [eval] Ragas
cp .env.example .env                     # set ANTHROPIC_API_KEY (and LANGSMITH_API_KEY for tracing)
set -a && source .env && set +a
```

Models: `anthropic/claude-sonnet-5-5` generates at effort `high` and `anthropic/claude-opus-5-5`
judges at effort `medium`. Models are set by `TATTVA_LLM_MODEL` / `TATTVA_JUDGE_MODEL` or by
`--model` / `--judge-model`; effort by `TATTVA_REASONING_EFFORT` / `TATTVA_JUDGE_REASONING_EFFORT`
(kept when `--model` overrides the model, and recorded in each `run_metadata.json`). The judge
must be a different, at-least-as-capable model; Tattva never falls back to using the generator
as its own judge. Any
LiteLLM model (Ollama, OpenAI, Gemini) works without code changes.

## Quick start

```bash
# 1. Freeze a transcript (cache-first; --capture uses local Playwright if YouTube blocks requests)
.venv/bin/tattva-gateway "https://youtu.be/i1tZN41VKcE" --format json --out outputs/i1tZN41VKcE.transcript.json

# 2. Baseline A vs Pipeline B on one video
.venv/bin/tattva-run outputs/i1tZN41VKcE.transcript.json --mode ab --detail standard \
  --out-dir outputs/i1tZN41VKcE_std --chroma-dir outputs/i1tZN41VKcE_std/chroma \
  --langgraph-db outputs/i1tZN41VKcE_std/lg.sqlite

# 3. 10-video benchmark + coverage (see data/benchmarks/README.md)
.venv/bin/tattva-fetch-transcripts    # restore the 10 benchmark + 3 pilot transcripts locally
.venv/bin/tattva-benchmark data/benchmarks/transcripts --out-dir outputs/bench_v2 \
  --model anthropic/claude-sonnet-5-5 --judge-model anthropic/claude-opus-5-5
.venv/bin/tattva-rejudge outputs/bench_v2          # full re-score of Pipeline B
.venv/bin/tattva-coverage score-dir --notes-dir outputs/bench_v2
```

`--mode` is `baseline` (A), `verified` (B) or `ab`. In `ab` mode, Baseline A is saved before
Pipeline B starts. Add `--publish-gdrive` to upload the verified note as a versioned Google Doc
to the [Tattva Google Drive folder](https://drive.google.com/drive/folders/1Q8AOLq2vAqk_2sedFwcsO9jeOmpGily7)
(`TATTVA_GDRIVE_FOLDER_ID`; credentials via `GOOGLE_OAUTH_TOKEN_JSON` or a service account).

## Components

| # | Component | What it does | Code |
|---|---|---|---|
| 1 | Transcript gateway | Resolves any YouTube URL and accepts English captions only (manual preferred, never translated). Returns a frozen `Transcript` with stable segment indices, deep links and `content_sha256`. Out-of-scope input raises `UnsupportedInputError` with a stable `ErrorCode`. Cached in `data/cache/transcripts/`. | `gateway/` |
| 2 | Passage indexer | Strips non-speech cues and builds 120-word passages (20-word overlap) that keep their timestamps. Stores them in local Chroma. Passage IDs hash the transcript SHA and the chunk settings, so stale passages are re-indexed instead of reused. | `indexing/` |
| 3 | Notes generator | Sections of about 5 minutes (token-budgeted), checkpointed per section and merged hierarchically into a `StructuredNote` (summary, key ideas, attributed claims). Timestamps and quotes are resolved in code, not by the model. | `notes/` |
| 4 | Evidence retriever | Resolves cited passages and adds the top-*k* (5) nearest passages from the same video. The summary, which has no citations, is checked against up to 15 retrieved passages plus up to 25 passages cited by the note's key ideas. | `evaluation/retriever.py` |
| 5 | Notes evaluator | Deterministic citation checks (passage exists, within duration, span alignment, URL, verbatim quote) plus an assertion-level grounding judge from a separate model. | `evaluation/evaluator.py` |
| 6 | Quality gate + revision | LangGraph flow `generate → retrieve → evaluate → gate → (revise once → retrieve → evaluate \| flag_uncertain) → publish`. Hard cap of one revision; only revised items are re-judged. Each run gets its own thread ID. | `pipeline/` |
| 7 | Publisher | Markdown with clickable timestamps, `⚠️ Needs Verification` callouts and provenance footers. Optionally publishes a native Google Doc. | `publishing/` |

The **YouTube MCP server** (`tattva-youtube-mcp`, stdio) exposes `check_english_captions`,
`get_video_metadata`, `get_transcript`, `get_transcript_window` and `search_transcript` for
interactive use and annotation. The pipeline itself calls the gateway directly, which keeps
correction bounded rather than giving the agent unrestricted tool use.

**Guardrails:**

| Guardrail | What it does |
|---|---|
| Input scope | English captions only, never translated; out-of-scope videos fail with a stable `ErrorCode`. |
| Prompt injection | Transcript text, titles and channel names are untrusted. Every generator, judge and reviser prompt fences them in `<untrusted_video_content>` and treats them as data, not instructions. Text is Unicode-normalized first (NFKC, invisible and bidi characters dropped) so a hidden delimiter or instruction cannot slip through. A warn-only scan records instruction-like phrases in `run_metadata.json` (`injection_scan`); items citing those passages, and the summary, get a `⚠️ Possible prompt injection` tag in the published note (scores are unchanged). `tattva-injection-eval` red-teams the real generator and judge with 7 planted attacks: Sonnet 5.5 obeyed 0/7 and Opus 5.5 rejected the false claim in 7/7 ([results](data/benchmarks/results/injection_eval/injection_eval.md)). |
| Output sanitizing | Model-written note text is cleaned before Markdown or Google Docs: links outside YouTube, Markdown images, raw HTML and injected headings are removed or escaped; citation links are built in code. |
| MCP server | Tool results that carry video text are Unicode-normalized and include a `content_trust` block (untrusted notice plus injection-scan warnings); `refresh=True` is refused unless `TATTVA_MCP_ALLOW_REFRESH=1`, so a client cannot replace a frozen transcript; pages (500 segments), windows (200), search results (50), query and URL length are capped, and downloads of uncached videos are limited to `TATTVA_MCP_MAX_FETCHES_PER_MIN` (default 10); internal errors return a reference ID, with details only in the server log; tools are annotated read-only; stdio only. |
| Length and cost | `tattva-run` and `tattva-benchmark` refuse videos over `--max-minutes` (default 120) before any LLM call, and print an upper-bound estimate of calls and tokens. `--force` overrides. |
| Grounding | Deterministic citation checks, an assertion-level judge from a separate model, one bounded revision, and `⚠️ Needs Verification` callouts for anything still unsupported. |
| Publish safeguard | Items the judge could not score (e.g. after a `429`) are re-judged unchanged in Pipeline B rather than revised blind; any still unscored are flagged as unverified, the note gets an "Evaluation incomplete" banner, and it is never uploaded to Google Drive. |
| Account errors | Low credit, an invalid key or a permission error is not retried: `tattva-benchmark` and `tattva-rejudge` stop at once, list the finished and unfinished videos, and resume with `--skip-existing`. Rate limits (`429`) still retry with backoff. |

**Observability:** set `LANGSMITH_TRACING=true` to trace LLM calls (model, time to first token,
token usage, finish reason), indexing and tool spans, plus the run's thread ID.

## Results: 10-video benchmark

Baseline A (one generation pass) vs Pipeline B (judge, one bounded revision, flag what is still
unsupported) on the 10 frozen benchmark videos. Generator Sonnet 5.5 (effort `high`, prompt
`2.3`), judge Opus 5.5 (effort `medium`), `top_k=5`. Pipeline B revises with citation repair,
minimal-edit rewrites and the no-regression guard (see Design pivots). It is reported on its
**full re-score**: every item re-judged from scratch with its flags stripped. Its own
carry-forward score (99.5% groundedness) keeps first-pass verdicts and overstates it. Coverage
counts the 10 human-annotated key ideas per video found in the notes. Saved files:
[`data/benchmarks/results/bench_v2/`](data/benchmarks/results/bench_v2) (summary in
`ab_full_rescore_summary.md`).

| Mean | Baseline A | Pipeline B (full re-score) | Change |
|---|---:|---:|---:|
| Groundedness | 83.8% | 98.8% | +15.0 pts |
| Citation accuracy | 73.8% | 94.2% | +20.4 pts |
| Citations per assertion | 86.4% | 98.5% | +12.1 pts |
| Unsupported assertions | 1.6% | 0.0% | −1.6 pts |
| Key-idea coverage | 89/100 | 90/100 | +1 |
| Quality gate passed | 2/10 | 6/10 | +4 |
| *Videos ≤45 min (9): groundedness / citations* | *88.5% / 80.4%* | *98.7% / 96.2%* | |

| Video | Min | Groundedness A → B | Citations A → B | Coverage A → B | Gate A / B |
|---|---:|---:|---:|---:|---|
| `31GUkCBD-Uc` | 22 | 100.0% → 100.0% | 100.0% → 100.0% | 10 → 10 | pass / pass |
| `OYvlznJ4IZQ` | 44 | 71.4% → 92.9% | 35.0% → 80.0% | 8 → 8 | fail / fail |
| `aircAruvnKk` | 18 | 100.0% → 100.0% | 90.6% → 100.0% | 10 → 10 | fail / pass |
| `eMlx5fFNoYc` | 26 | 95.2% → 100.0% | 100.0% → 100.0% | 10 → 10 | fail / pass |
| `hX140a5klW0` | 28 | 85.7% → 95.2% | 86.7% → 93.8% | 10 → 10 | fail / fail |
| `i1tZN41VKcE` | 38 | 58.3% → 100.0% | 45.5% → 92.0% | 6 → 7 | fail / fail |
| `iVCDIOf7vXw` | 29 | 90.5% → 100.0% | 84.2% → 100.0% | 8 → 9 | fail / pass |
| `kCc8FmEb1nY` | 116 | 41.7% → 100.0% | 14.6% → 75.8% | 8 → 8 | fail / fail |
| `mIlw5j3WyVk` | 11 | 100.0% → 100.0% | 100.0% → 100.0% | 10 → 10 | pass / pass |
| `wjZofJX0v4M` | 27 | 95.2% → 100.0% | 81.8% → 100.0% | 9 → 8 | fail / pass |

**Findings:**

- Pipeline B matches or beats Baseline A on grounding and citations on every video, with no
  regressed items. The
  full re-score is 0.7 pts below B's carry-forward score, and the two judgings agree on 99.3% of
  verdicts.
- Revision no longer costs coverage: B captures 90 of 100 golden key ideas, A 89.
- The quality gate is strict: ≥95% groundedness, ≥95% citation accuracy, ≤5% unsupported claims
  and no item still needing revision. B passes 6 videos. Citations are now the limit: 9 of 10 B
  notes reach ≥95% groundedness, but all 4 misses are below 95% citation accuracy (and still
  have items needing revision).
  6 items stay flagged "Needs Verification" for a reader to check.
- **Long videos are still the limitation.** The 116-minute `kCc8FmEb1nY` (a live-coding talk) is
  fully grounded after revision but has the lowest citation accuracy (14.6% → 75.8%) and 5 of the
  6 flags. It runs under the 120-minute cap; the cap guards cost, not quality.

*Citations per assertion* gives partial credit: each assertion of a key idea or claim counts if
its own cited passages back it (`assertion_metrics.md`). Item-level citation accuracy fails the
whole item when any one assertion is backed only by an uncited passage.

### Benchmark v1 → v2

Same videos, models, judge prompt and settings. v2 adds generator prompt `2.3`, citation repair,
minimal-edit rewrites and the no-regression guard, all added after analysing v1 (see Design
pivots). v1 files: [`data/benchmarks/results/bench_v1/`](data/benchmarks/results/bench_v1).

| Mean (full re-score of B) | v1 A | v1 B | v2 A | v2 B |
|---|---:|---:|---:|---:|
| Groundedness | 80.9% | 93.4% | 83.8% | 98.8% |
| Citation accuracy | 69.3% | 87.7% | 73.8% | 94.2% |
| Citations per assertion | 86.9% | 96.2% | 86.4% | 98.5% |
| Unsupported assertions | 1.6% | 0.4% | 1.6% | 0.0% |
| Key-idea coverage | 90/100 | 87/100 | 89/100 | 90/100 |
| Quality gate passed | 1/10 | 2/10 | 2/10 | 6/10 |
| Items still flagged in B | | 24 | | 6 |

Baseline A also rose (+2.9 pts groundedness): the new prompt changes the draft both arms start
from.

### Judge–human agreement

Nandhini and Srividhya labelled 50 judged items from benchmark v1 blind (25 each), stratified by
whether Pipeline B revised them ([files](data/benchmarks/results/judge_agreement)):

| Measure | Agreement | Cohen's kappa |
|---|---:|---:|
| Verdict (4-way) | 66.0% | 0.20 |
| Citation supports statement | 48.0% | 0.08 |
| Verdict on B's revised items | 75.0% | 0.46 |

- **The judge is stricter than the labellers, not more lenient.** In 14 of the 17 verdict
  disagreements it said "partially supported" where the human said "supported". On text B wrote
  from the judge's own fixes it agreed best, so there is no sign it favours its own revisions.
- **Humans see a smaller A → B gap.** The judge rated 50.0% of Baseline A's to-be-revised items
  supported; the labellers rated 90.9%. Much of B's judged gain is on details a strict judge
  catches, so read the headline as the judge's measure.
- **Citation disagreements are incomplete citations.** In all 25 rows where the judge failed a
  citation the human accepted, the cited passage backed part of the statement and one assertion
  sat in an uncited neighbouring passage (`citation_disagreements.md`). This led to the
  per-assertion metric and to citation repair in Pipeline B (see Design pivots).

Low kappa partly reflects how skewed the labels are (84% supported); 50 items is a small sample.
The judge's verdict rubric is unchanged for now.

**Still open:** citation accuracy on long videos; optional second judge model.

## Results: Claude pilots

The two arms start from the same draft. *Carry-forward* re-judges only revised items. *Full
re-score* re-judges every Pipeline B item and is the stricter number. Pilots ran
with generator effort at the model default (`high`), judge effort `low` and retrieval `top_k=3`.
Saved files:
[`data/pilots/`](data/pilots).

| Video | Groundedness A → B | Citation accuracy A → B | B full re-score (grounded / citations) | Unsupported assertions A → B (B full) | Fixed / regressed / flagged | Coverage A → B |
|---|---:|---:|---:|---:|---:|---:|
| `MDUYSMJmi8A` (94 min) | 9/21 → 16/21 (42.9% → 76.2%) | 14/36 → 22/38 (38.9% → 57.9%) | 57.1%¹ / 57.9% | 12.9% → 2.6% (2.5%) | 5 / 1 / 8 | 7/9 → 6/9 |
| `s9Qh9fWeOAk` | 18/21 → 21/21 (85.7% → 100%) | 30/34 → 34/34 (88.2% → 100%) | 95.2% / 94.1% | 3.1% → 0.0% (0.0%) | 4 / 0 / 0 | not annotated |
| `LPZh9BOjkQs` | 11/12 → 11/12 (91.7%) | 14/14 → 14/14 (100%) | 91.7% / 100% | 0.0% → 0.0% (0.0%) | 1 / 0 / 0 | 8/10 → 8/10 |

¹ Judged with B's 8 flagged items capped at "partially supported"; see the re-score below. The
other two pilots had no flagged items.

*Unsupported assertions* = unsupported or contradicted atomic assertions ÷ all judged assertions,
across summary, key ideas and claims (`tattva-assertion-metrics`). Counting partially supported
assertions too (the stricter "not fully supported" rate), Uber goes from 30.6% to 7.7% (7.4% on
full re-score).

### Uber re-score with current settings

Both Uber arms re-judged in full by `tattva-rejudge` with the same judge (Opus 5.5, effort
`medium`), key-idea summary evidence and `top_k=3`, so A and B are scored identically
([files](data/pilots/MDUYSMJmi8A/runs/rescore_medium_summary_ctx)):

| `MDUYSMJmi8A` (94 min) | Baseline A | Pipeline B | Change |
|---|---:|---:|---:|
| Groundedness | 9/21 (42.9%) | 15/21 (71.4%) | +28.6 pts |
| Citation accuracy | 14/36 (38.9%) | 22/38 (57.9%) | +19.0 pts |
| Unsupported assertions | 10/95 (10.5%) | 2/82 (2.4%) | −8.1 pts |
| Not fully supported assertions | 26.3% | 8.5% | −17.8 pts |
| Flagged items / quality gate | 14 / fail | 9 / fail | −5 |

With key-idea evidence, Baseline A's summary went from 3 unsupported assertions to none (dev
pods, Model Gateway, skills monorepo and human PR review are now confirmed). Pipeline B's
carry-forward score (76.2%) overstated it; the full re-score gives 71.4%. A first re-score
reported 57.1% because it judged B's saved, already-flagged note, and the evaluator caps flagged
items at "partially supported". `tattva-rejudge` now strips the pipeline's flags first; only
`idea-2`, `idea-6` and `idea-9` changed. Re-judging the same notes changed 10–19% of item
verdicts, and B's summary is narrower than A's, so read this as one video's estimate, not a
result.

**So far:** one bounded revision improved grounding and citation accuracy on two of the three
pilots. The largest gain was on the long, dense Uber episode; `LPZh9BOjkQs` was already high and
did not change. The full re-score is lower than the
carry-forward score. Unchanged items drift when re-judged, so the full re-score is the number to
report. Revision did not improve key-idea coverage.

Pilot numbers are not comparable with the benchmark: they used judge effort `low` and `top_k=3`.

## Design pivots

- **Transcripts removed from the repository:** the 13 benchmark and pilot transcripts belong to
  the video creators, so the public repository keeps only `data/transcripts.manifest.json` (video
  IDs and the `content_sha256` each saved result used). `tattva-fetch-transcripts` restores them
  locally and reports any video whose captions have changed since the benchmark.

- **Captions:** YouTube blocks cloud IPs, and the Data API only downloads captions for videos you
  own. We added a cache-first Playwright caption saver and `--from-json` input, and track the
  transcript panel's DOM changes (`transcript-segment-view-model`).
- **Long videos:** single-shot local Qwen 4B timed out at 300 s on 40-minute videos. We switched
  to sectioned map-reduce with split-and-retry and fingerprinted section checkpoints, which cut a
  rerun from 364 s to 108 s.
- **Models:** Qwen 4B → `gpt-4o-mini` (self-judged) → `gpt-6.2-sol` + `gpt-6.2-astra` (separate
  judge) → **Claude Sonnet 5.5 + Opus 5.5** after OpenAI's spend limit (`429`) cut the `v6` pilot
  short. Earlier runs are in [`data/archive/`](data/archive).
- **Judge jitter:** re-judging untouched items after revision caused false regressions
  (`mIlw5j3WyVk`, 92.3% → 84.6%). We now carry forward scores for unchanged items and report a
  full re-score alongside.
- **Merge budget:** raising `synthesis_input_tokens` to 5200 skipped group merges and lowered
  coverage, so it was reverted to 2600 with at most 5 items per section.
- **Retrieval top-k 3 → 5:** `tattva-retrieval-eval` queries Chroma with each of the 150 gold
  ideas and claims and counts a hit when a returned passage overlaps the annotated span (no LLM
  calls). Recall was 71.3% at k=1, 90.7% at k=3, 94.7% at k=5 and 98.7% at k=10 (MRR 0.817;
  [results](data/benchmarks/results/retrieval_eval)), so the default moved to k=5. The weakest video was the 116-minute coding walkthrough
  (`kCc8FmEb1nY`, 66.7% at k=3). The 0.90 distance cut-off never triggered (closest matches
  ranged 0.22–0.75), so it is kept only as a safety net.
- **Unsupported-claim rate → assertion level:** the original metric counted only attributed
  claims whose whole-item verdict was unsupported or contradicted. The judge rarely gives a whole
  item that verdict, so it read 0% for every note and could not separate the arms (Uber Baseline A
  had 11 unsupported assertions and still scored 0%). The rate is now computed over every judged
  assertion; the old field is kept only so older files load.
- **Summary evidence → key-idea citations:** the summary cites nothing, so it was judged only
  against 15 retrieved passages: all of an 8-minute video but about 8% of the 94-minute Uber
  episode. Abstract summary sentences also retrieve poorly. On Uber, Baseline A's summary had
  3 assertions marked unsupported (dev pods, migration pipelines, human PR review) that its
  own key ideas cite, and revision "fixed" the summary by deleting them. The summary is now
  judged against the retrieved passages plus up to 25 passages its key ideas cite (transcript
  text only, in talk order).
- **Thinking headroom:** with an effort set, LiteLLM enables adaptive thinking, whose tokens
  count against `max_tokens`. The judge's 1800-token answer budget truncated a long summary at
  effort `medium`, so the client now adds 4k / 8k / 16k tokens for `low` / `medium` / `high`.
- **Citation repair after human labels:** the labellers accepted citations the judge failed in
  25 of 50 items, and every one was an accurate statement missing one neighbouring passage. We
  kept the judge's rubric (loosening it after seeing the results would tune it to the outcome)
  and changed what we report and what Pipeline B does. Reports add citations per assertion,
  and Pipeline B now repairs such items deterministically: when every assertion is supported
  and the citation is incomplete rather than wrong, it adds the passage the judge named instead
  of rewriting the statement, then re-judges it (`pipeline/citation_repair.py`, audit
  `repair_citations:`). Benchmark v1 ran without it; v2 uses it.
- **Rewrites after benchmark v1:** many of B's remaining accuracy failures in v1 were true facts
  the speaker never said (a model name, an optimizer, a corrected number), and on a pilot a
  rewrite fixed one detail of a summary but added new topics and was then judged contradicted.
  Generator prompt `2.3` forbids adding names, numbers or background the input does not state
  (keeping the rest of the item) and asks the final merge to fill its item budget with distinct
  points. The reviser now makes minimal edits, changing only what the judge flagged, and a
  no-regression guard puts back any revised item whose re-judged verdict is worse than its
  draft's (`pipeline/revision_guard.py`, audit `keep_original:`, no extra model calls). Both
  arms use the new prompt in v2, so the A → B comparison stays fair.
- **Guardrails before the benchmark:** transcript text goes straight into every prompt, so a
  video could try to instruct the judge; it is now fenced as data (generator prompt `2.2`,
  judge prompt `2.1`). Runs refuse videos over 120 minutes unless forced, and notes with
  unscored items are flagged, bannered and kept off Google Drive.
- **Prompt-injection hardening:** fencing alone trusted the model to obey the rule and did not
  stop an obeyed injection from reaching readers. Untrusted text is now Unicode-normalized,
  the scan also covers prompt-leak requests, text addressed to an AI, and plants that straddle
  two passages (still no hits on the 13 benchmark and pilot transcripts), affected items are
  tagged for review at publish time, published text is sanitized, and `tattva-injection-eval`
  measures whether the live models resist planted attacks (about 4 calls per case).
- **MCP server hardening:** the server hands transcripts to other agents that may hold file or
  email tools, so its output is their prompt. Results now say the video text is untrusted and
  carry scan warnings, `refresh` can no longer overwrite the frozen cache, response sizes and
  uncached downloads are bounded, and errors no longer leak local details. The pipeline does
  not use the server, so notes, citations and judge scores are unaffected.
- **Ragas dropped:** Ragas `Faithfulness` duplicates the assertion-level judge without its
  partial-support, hedging or citation checks, and expects question–answer pairs rather than note
  items, so it is not run (`ragas_faithfulness` stays `null`; the `[eval]` adapter remains
  optional). The judge's independence is tested instead with human-label agreement and a second
  judge model.
- **Pre-benchmark fixes:** LangGraph thread IDs are now unique per run. Before this, a re-run of
  the same video inherited `revision_count = 1` and skipped revision. Chroma passages are checked
  against the transcript SHA and chunking before reuse. The judge model must be explicit. Judge
  retries now back off before retrying on errors such as 429s.

## Tests

```bash
.venv/bin/pytest            # offline (fake LLM + embeddings)
.venv/bin/pytest -m live    # hits real YouTube
.venv/bin/ruff check src tests
```
