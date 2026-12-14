"""Offline tests for ``tattva-fetch-transcripts`` (no network: fetch is a fake)."""

from __future__ import annotations

import json
from pathlib import Path

from tattva.gateway.errors import ErrorCode, GatewayError
from tattva.gateway.models import CaptionTrack, Transcript, TranscriptSegment, VideoMetadata
from tattva.gateway.restore import load_manifest, restore


def _transcript(video_id: str, text: str) -> Transcript:
    return Transcript(
        video_id=video_id,
        source_url=f"https://youtu.be/{video_id}",
        metadata=VideoMetadata(video_id=video_id, title=f"Video {video_id}"),
        track=CaptionTrack(language_code="en", language="English", is_generated=False),
        segments=[TranscriptSegment(index=0, start=0.0, duration=5.0, text=text)],
    )


def _entry(t: Transcript, path: str) -> dict:
    return {"video_id": t.video_id, "path": path, "content_sha256": t.content_sha256}


def test_restore_writes_missing_skips_present_and_flags_changed_and_failed(tmp_path: Path):
    present = _transcript("aaaaaaaaaaa", "already here")
    (tmp_path / "t").mkdir()
    (tmp_path / "t/present.json").write_text(present.model_dump_json(), encoding="utf-8")
    missing = _transcript("bbbbbbbbbbb", "fetch me")
    changed_old = _transcript("ccccccccccc", "old captions")
    entries = [
        _entry(present, "t/present.json"),
        _entry(missing, "t/missing.json"),
        _entry(changed_old, "t/changed.json"),
        {"video_id": "ddddddddddd", "path": "t/gone.json", "content_sha256": "x"},
    ]
    served = {
        "bbbbbbbbbbb": missing,
        "ccccccccccc": _transcript("ccccccccccc", "new captions"),
    }
    calls: list[str] = []

    def fetch(vid: str) -> Transcript:
        calls.append(vid)
        if vid not in served:
            raise GatewayError(ErrorCode.VIDEO_UNAVAILABLE, "gone", video_id=vid)
        return served[vid]

    result = restore(entries, fetch, root=tmp_path, log=lambda _: None)

    assert result == {
        "ok": ["aaaaaaaaaaa", "bbbbbbbbbbb"],
        "changed": ["ccccccccccc"],
        "failed": ["ddddddddddd"],
    }
    assert "aaaaaaaaaaa" not in calls
    restored = Transcript.model_validate_json((tmp_path / "t/missing.json").read_text("utf-8"))
    assert restored.content_sha256 == missing.content_sha256
    assert (tmp_path / "t/changed.json").exists()
    assert not (tmp_path / "t/gone.json").exists()


def test_manifest_lists_the_ten_benchmark_videos_and_three_pilots():
    entries = load_manifest(Path("data/transcripts.manifest.json"))
    sets = [e["set"] for e in entries]
    assert sets.count("benchmark") == 10 and sets.count("pilot") == 3
    for e in entries:
        assert len(e["content_sha256"]) == 64 and e["path"].endswith(".json")
    annotated = {p.stem for p in Path("data/benchmarks/annotations").glob("*.json")}
    assert {e["video_id"] for e in entries if e["set"] == "benchmark"} == annotated
    json.dumps(entries)  # stays plain JSON
