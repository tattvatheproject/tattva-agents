# Tattva Project Specification

## Objective

Turn one YouTube video with an accessible English transcript into concise, structured notes whose
factual statements can be traced to timestamped transcript evidence. Evaluate the notes against
the transcript before publication, and flag uncertain or unsupported statements rather than
silently presenting them as facts.

## MVP scope

### In scope

- Process one video and one English transcript at a time.
- Prefer manually created English captions; allow auto-generated English captions by configuration.
- Normalize captions and index timestamped transcript passages in a local Chroma vector store.
- Generate a summary, key ideas, and claims attributed to the speaker.
- Require timestamp-linked passage citations for note items.
- Compare a baseline note with a retrieval-grounded evaluation and allow at most one targeted revision.
- Publish a Markdown note and an evaluation score report.

### Out of scope

- Podcasts, RSS feeds, and audio transcription.
- Videos without accessible English captions and non-English or translated transcripts.
- Cross-video comparisons and independent web fact-checking.
- Unbounded agent tool use or repeated revision loops.

## End-to-end workflow

```text
Video URL or saved caption JSON
  -> 1 Transcript gateway
  -> 2 Passage indexer and Chroma store
  -> 3 Notes generator
  -> 4 Evidence retriever
  -> 5 Notes evaluator
  -> 6 Quality gate and at most one revision
  -> 7 Markdown note and score report
```

The evaluator must assess transcript evidence independently of the original drafting prompt.
If a note fails the quality gate, the revision should target the failed items and use retrieved
evidence. Items still uncertain after the single retry must remain explicitly flagged.

## Component requirements and status

| Component | Requirements | Status |
|---|---|---|
| 1. Transcript gateway | Validate video identity and English captions; prefer manual tracks; return a frozen transcript with stable segment indices, timestamps, and a content hash. Support cache-first local caption capture and saved caption JSON for reproducible or offline ingestion. | Implemented and tested |
| 2. Passage indexer | Normalize caption text, remove common non-speech cues, create deterministic overlapping passages, preserve source segment ranges and timestamp links, and persist searchable embeddings in Chroma. | Implemented and tested |
| 3. Notes generator | Produce a schema-validated draft containing a summary, key ideas, attributed claims, speaker-hedging indicators, and source citations. Long transcripts may be sectioned and checkpointed. | Implemented and tested |
| 4. Evidence retriever | Retrieve the most relevant timestamped transcript passages for note items. | Planned |
| 5. Notes evaluator | Score grounding, key-idea coverage, and attribution against transcript evidence. | Planned |
| 6. Quality gate and revision | Pass, flag, or revise once; preserve uncertainty when evidence remains insufficient. | Planned |
| 7. Markdown publisher | Publish the final note and score report with provenance. | Planned |

The YouTube MCP server supports interactive transcript checks and retrieval but is not a substitute
for the bounded pipeline above.

## Transcript gateway input behavior

The gateway accepts a YouTube URL/video ID or saved caption JSON:

- **URL:** Resolve the URL to the existing video-ID cache key first. On a valid cache hit,
  re-validate the cached transcript with the shared parser without launching a browser or
  contacting YouTube. On a cache miss, `--capture` (or
  `TATTVA_CAPTURE_MODE=playwright`) uses a visible local Playwright browser by default, opens
  the video, selects English captions, prefers a manual track when identifiable, and captures
  transcript text and timestamps in order. Validate the captured payload before writing it with
  the existing cache writer. Failed capture or validation must not replace an existing cache
  entry. The standalone `tattva-capture-captions` command uses this same cache-first saver.
- **Saved JSON:** Validate the supplied file with the same parser and do not contact YouTube or
  launch a browser. If the file contains neither a video ID nor source URL, pass `--url` separately.

The parser accepts numeric timestamps in seconds or display strings in `MM:SS` /
`HH:MM:SS` form. If a cue omits duration, it infers the duration from the next cue's start; all
validated `TranscriptSegment.start` and `duration` values are seconds.

```bash
# Capture on a cache miss; the default browser is visible.
tattva-gateway "https://youtu.be/i1tZN41VKcE" --capture --format json \
  --out outputs/i1tZN41VKcE.transcript.json

# Offline input; --url is required only when the JSON has no video identity.
tattva-gateway --from-json captions.json --url "https://youtu.be/i1tZN41VKcE" \
  --format json --out outputs/i1tZN41VKcE.transcript.json
```

A validated Playwright capture for video `i1tZN41VKcE` is included at
`outputs/i1tZN41VKcE.transcript.json`. It contains 289 auto-generated English caption segments
spanning 2,245 seconds and passes the shared transcript parser. The `tattva-indexer` command
creates or refreshes its local Chroma passages under `data/chroma`; that runtime database is not
part of the checked-in transcript fixture.

Capture gates, missing transcripts, and invalid caption data must report the reason and point to
the saved-JSON command as the offline continuation path.

## Data and provenance requirements

- A transcript contains one video ID, source URL, English caption track, metadata, ordered caption
  segments, and a content SHA-256 identifying the frozen segment values.
- A passage retains its video ID, normalized text, source segment range, start/end seconds,
  transcript hash, original source URL, and timestamp deep link.
- Passage IDs are deterministic for the same transcript and chunking settings. The current default
  is 120 words with 20 overlapping words.
- Chroma persists locally in `data/chroma`. The default embedding function is local; its model may
  need to be downloaded on first use.
- A structured note records the transcript hash, model and prompt versions, pipeline mode,
  revision count, and citations. Each key idea and attributed claim must have at least one citation.
- Citation timestamps and URLs must be resolved from indexed passages rather than invented by the
  language model.

## Create the local Chroma database

1. Install the project dependencies with `.venv/bin/pip install -e ".[dev]"`; `chromadb` is a
   project dependency.
2. Obtain a validated transcript JSON from the gateway or provide a saved transcript file.
3. From the repository root, run:

   ```bash
   .venv/bin/tattva-indexer outputs/i1tZN41VKcE.transcript.json --persist-dir data/chroma
   ```

This creates or refreshes the `tattva_passages` collection under `data/chroma`. Chroma downloads
its default embedding model on first use when it is not cached. The database is local runtime data
and is not committed; rerun the indexer command to recreate it from the transcript.

## Evaluation plan and targets

Compare two modes on the same frozen transcripts, model, prompt intent, and human-reviewed
annotations:

- **A - Baseline:** Generate the note without retrieval-grounded evaluation and revision.
- **B - Grounded:** Retrieve transcript evidence, score the draft, and perform at most one targeted
  revision.

| Measure | Definition | Target |
|---|---|---:|
| Groundedness | Supported factual note statements / reviewed factual statements | >=95% |
| Key-idea coverage | Correctly captured annotated ideas / all annotated ideas | >=85% |
| Attribution accuracy | Supported transcript citations / reviewed citations | >=95% |
| Unsupported-claim rate | Unsupported factual statements / reviewed factual statements | <=5% |
| Operational reliability | Valid notes completed / eligible input videos | >=95% |
| Improvement over baseline | Change in grounding and coverage after correction | Positive, with error counts reported |

These are proposed acceptance targets, not measured results. The benchmark should contain 10
diverse English-captioned technical videos, with 10 important ideas and 5 factual claims annotated
per video, including source spans. Include negative cases for unavailable captions and invalid
timestamps. Human labels, not LLM-judge outputs, are the evaluation ground truth.

Two reviewers should also assess readability, usefulness, faithful representation of speaker
uncertainty, and whether flagged statements are actionable.

## Failure analysis

Record ingestion failures, missed concepts, invented timestamps, unsupported claims, retrieval
misses, and revisions that make a valid note worse. Report both successful corrections and
regressions, along with attempted fixes and design pivots.
