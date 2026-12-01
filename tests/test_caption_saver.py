"""Fixture-based tests for the local caption saver and saved-JSON gateway paths."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import EXAMPLE_ID, EXAMPLE_URL
from tattva.gateway.cache import TranscriptCache
from tattva.gateway.caption_saver import (
    main as capture_cli_main,
)
from tattva.gateway.caption_saver import (
    save_captions,
    select_english_label,
)
from tattva.gateway.cli import main as gateway_cli_main
from tattva.gateway.errors import ErrorCode, UnsupportedInputError, UpstreamError
from tattva.gateway.gateway import TranscriptGateway
from tattva.gateway.metadata import NullMetadataClient
from tattva.gateway.models import Transcript
from tattva.gateway.parser import parse_timestamp_seconds, parse_transcript
from tattva.indexing.passages import PassageIndexer


def _captured_payload(video_id: str = EXAMPLE_ID, *, manual: bool = True) -> dict[str, Any]:
    return {
        "video_id": video_id,
        "source_url": f"https://www.youtube.com/watch?v={video_id}",
        "metadata": {
            "video_id": video_id,
            "title": "Agentic Engineering Talk",
            "channel": "Pragmatic Engineer",
        },
        "track": {
            "language_code": "en",
            "language": "English" if manual else "English (auto-generated)",
            "is_generated": not manual,
            "is_translatable": False,
        },
        "segments": [
            {"start": "0:04", "text": "Welcome to the talk &amp; thanks"},
            {"start": "0:09", "text": "Grounded generation keeps notes honest"},
            {"start": "1:01", "text": "Always cite exact timestamps"},
        ],
    }


# ----------------------------------------------------------------- timestamp & label helpers


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (4.4, 4.4),
        (0, 0.0),
        ("0:04", 4.0),
        ("05:32", 332.0),
        ("1:02:03", 3723.0),
        ("00:10.5", 10.5),
    ],
)
def test_parse_timestamp_seconds(raw, expected):
    assert parse_timestamp_seconds(raw) == pytest.approx(expected)


def test_select_english_label_prefers_manual():
    labels = ["Spanish", "English (auto-generated)", "English", "French"]
    assert select_english_label(labels) == ("English", False)


def test_select_english_label_falls_back_to_generated():
    labels = ["German", "English (auto-generated)"]
    assert select_english_label(labels, allow_generated=True) == (
        "English (auto-generated)",
        True,
    )
    assert select_english_label(labels, allow_generated=False) is None


# ---------------------------------------------------------- cache hit never invokes Playwright


def test_cache_hit_never_invokes_playwright(tmp_path):
    cache = TranscriptCache(tmp_path)
    seeded = parse_transcript(_captured_payload(), source_url_or_id=EXAMPLE_URL)
    cache.put(seeded)

    browser_calls = 0
    parser_calls = 0

    def exploding_browser(*args, **kwargs):
        nonlocal browser_calls
        browser_calls += 1
        raise AssertionError("Playwright must not be invoked on a cache hit")

    def spy_parser(payload, **kwargs):
        nonlocal parser_calls
        parser_calls += 1
        return parse_transcript(payload, **kwargs)

    gw = TranscriptGateway(
        cache=cache,
        metadata_client=NullMetadataClient(),
        caption_saver=lambda url_or_id, **kw: save_captions(
            url_or_id, browser_capture=exploding_browser, **kw
        ),
        parser=spy_parser,
    )

    result = gw.fetch(EXAMPLE_URL)
    assert browser_calls == 0
    assert parser_calls == 1
    assert result.video_id == EXAMPLE_ID
    assert result.content_sha256 == seeded.content_sha256


# ----------------------------------------------------------------- cache miss -> save -> reuse


def test_cache_miss_captures_saves_and_reuses_next_run(tmp_path):
    cache = TranscriptCache(tmp_path)
    browser_calls = 0

    def fake_browser(video_id, *, allow_generated=True, headless=False, timeout_ms=30_000):
        nonlocal browser_calls
        browser_calls += 1
        assert headless is False  # visible local browser by default
        return _captured_payload(video_id, manual=True)

    gw = TranscriptGateway(
        cache=cache,
        metadata_client=NullMetadataClient(),
        caption_saver=lambda url_or_id, **kw: save_captions(
            url_or_id, browser_capture=fake_browser, **kw
        ),
    )

    first = gw.fetch(EXAMPLE_URL)
    assert browser_calls == 1
    assert cache.has(EXAMPLE_ID)
    assert first.segments[0].start == 4.0
    assert first.segments[0].duration == 5.0  # inferred from 0:09 - 0:04
    assert first.segment_url(first.segments[2]) == f"https://www.youtube.com/watch?v={EXAMPLE_ID}&t=61s"

    # Second run via a different URL form reuses the cached transcript without invoking Playwright
    second = gw.fetch(f"https://www.youtube.com/watch?v={EXAMPLE_ID}")
    assert browser_calls == 1
    assert second.content_sha256 == first.content_sha256

    # Downstream workflow (PassageIndexer) consumes the parsed transcript seamlessly
    passages = PassageIndexer().build(second)
    assert len(passages) >= 1
    assert passages[0].timestamp_url == f"https://www.youtube.com/watch?v={EXAMPLE_ID}&t=4s"


# ---------------------------------------------------------- failed capture leaves cache intact


@pytest.mark.parametrize(
    ("failure", "expected_exc", "expected_code"),
    [
        (
            UpstreamError(
                ErrorCode.CAPTURE_BLOCKED,
                "Automated browser capture was blocked: CAPTCHA. --from-json",
                video_id=EXAMPLE_ID,
            ),
            UpstreamError,
            ErrorCode.CAPTURE_BLOCKED,
        ),
        (
            UnsupportedInputError(
                ErrorCode.CAPTIONS_DISABLED,
                "Transcript missing. --from-json",
                video_id=EXAMPLE_ID,
            ),
            UnsupportedInputError,
            ErrorCode.CAPTIONS_DISABLED,
        ),
    ],
)
def test_failed_capture_leaves_existing_cache_intact(
    tmp_path, failure, expected_exc, expected_code
):
    cache = TranscriptCache(tmp_path)
    original = parse_transcript(_captured_payload(), source_url_or_id=EXAMPLE_URL)
    cache.put(original)
    before_bytes = cache.path_for(EXAMPLE_ID).read_text(encoding="utf-8")

    def failing_browser(*args, **kwargs):
        raise failure

    with pytest.raises(expected_exc) as exc_info:
        save_captions(
            EXAMPLE_URL,
            cache=cache,
            refresh=True,
            browser_capture=failing_browser,
        )

    assert exc_info.value.code is expected_code
    assert "--from-json" in exc_info.value.message
    assert cache.path_for(EXAMPLE_ID).read_text(encoding="utf-8") == before_bytes


def test_invalid_extracted_json_fails_validation_and_preserves_cache(tmp_path):
    cache = TranscriptCache(tmp_path)
    original = parse_transcript(_captured_payload(), source_url_or_id=EXAMPLE_URL)
    cache.put(original)
    before_bytes = cache.path_for(EXAMPLE_ID).read_text(encoding="utf-8")

    def bad_browser(*args, **kwargs):
        return {"video_id": EXAMPLE_ID, "segments": [{"start": "not-a-time", "text": "oops"}]}

    with pytest.raises(UnsupportedInputError) as exc_info:
        save_captions(
            EXAMPLE_URL,
            cache=cache,
            refresh=True,
            browser_capture=bad_browser,
        )

    assert exc_info.value.code is ErrorCode.INVALID_CAPTION_DATA
    assert "--from-json" in exc_info.value.message
    assert cache.path_for(EXAMPLE_ID).read_text(encoding="utf-8") == before_bytes


# ---------------------------------------------------------- supplied saved JSON (no network)


def test_supplied_json_reaches_same_parser_without_network_or_browser(tmp_path):
    cache = TranscriptCache(tmp_path / "cache")
    saved_file = tmp_path / "manual_captions.json"
    # Minimal saved JSON without video_id -> supplied separately via source_url_or_id
    saved_file.write_text(
        json.dumps(
            [
                {"start": "0:04", "text": "Intro from saved JSON"},
                {"start": 12.5, "duration": 3.0, "text": "Key architecture claim"},
            ]
        ),
        encoding="utf-8",
    )

    parser_calls = 0

    def spy_parser(payload, **kwargs):
        nonlocal parser_calls
        parser_calls += 1
        return parse_transcript(payload, **kwargs)

    def forbidden_browser(*args, **kwargs):
        raise AssertionError("Browser must never be launched for saved JSON")

    class ForbiddenNetworkBackend:
        def list_tracks(self, video_id):
            pytest.fail("YouTube must not be contacted for saved JSON")

        def fetch_track(self, video_id, track):
            pytest.fail("YouTube must not be contacted for saved JSON")

    gw = TranscriptGateway(
        cache=cache,
        backend=ForbiddenNetworkBackend(),
        metadata_client=NullMetadataClient(),
        caption_saver=forbidden_browser,
        parser=spy_parser,
    )

    transcript = gw.ingest(saved_file, source_url_or_id=EXAMPLE_URL)
    assert parser_calls == 1
    assert isinstance(transcript, Transcript)
    assert transcript.video_id == EXAMPLE_ID
    assert transcript.source_url == EXAMPLE_URL
    assert transcript.segment_url(transcript.segments[1]) == (
        f"https://www.youtube.com/watch?v={EXAMPLE_ID}&t=12s"
    )
    assert cache.has(EXAMPLE_ID)

    # Downstream PassageIndexer consumes the exact same Transcript contract
    passages = PassageIndexer().build(transcript)
    assert len(passages) == 1
    assert "Key architecture claim" in passages[0].text


def test_supplied_json_missing_video_id_reports_how_to_pass_url(tmp_path):
    saved_file = tmp_path / "no_id.json"
    saved_file.write_text(json.dumps([{"start": 0, "text": "Hello"}]), encoding="utf-8")

    gw = TranscriptGateway(
        cache=TranscriptCache(tmp_path / "cache"),
        metadata_client=NullMetadataClient(),
        caption_saver=lambda *a, **kw: pytest.fail("Should not launch browser"),
    )
    with pytest.raises(UnsupportedInputError) as exc_info:
        gw.load_json(saved_file)
    assert exc_info.value.code is ErrorCode.INVALID_URL
    assert "--url" in exc_info.value.message


def test_supplied_json_conflicting_url_raises_invalid_caption_data(tmp_path):
    saved_file = tmp_path / "mismatched.json"
    saved_file.write_text(json.dumps(_captured_payload(EXAMPLE_ID)), encoding="utf-8")

    gw = TranscriptGateway(
        cache=TranscriptCache(tmp_path / "cache"),
        metadata_client=NullMetadataClient(),
        caption_saver=lambda *a, **kw: pytest.fail("Should not launch browser"),
    )
    with pytest.raises(UnsupportedInputError) as exc_info:
        gw.load_json(saved_file, source_url_or_id="https://youtu.be/OYvlznJ4IZQ")
    assert exc_info.value.code is ErrorCode.INVALID_CAPTION_DATA
    assert "does not match" in exc_info.value.message


# ----------------------------------------------------------------- CLI integration


def test_gateway_cli_from_json_path(tmp_path, monkeypatch, capsys):
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("TATTVA_CACHE_DIR", str(cache_dir))

    saved_file = tmp_path / "captions.json"
    saved_file.write_text(json.dumps(_captured_payload()), encoding="utf-8")
    out_file = tmp_path / "parsed.json"

    rc = gateway_cli_main(
        ["--from-json", str(saved_file), "--format", "json", "--out", str(out_file)]
    )
    assert rc == 0
    assert out_file.exists()
    parsed = Transcript.model_validate_json(out_file.read_text(encoding="utf-8"))
    assert parsed.video_id == EXAMPLE_ID
    assert (cache_dir / f"{EXAMPLE_ID}.json").exists()
    assert "wrote" in capsys.readouterr().out


def test_capture_cli_routes_through_cache_first(tmp_path, capsys):
    cache = TranscriptCache(tmp_path)
    seeded = parse_transcript(_captured_payload(), source_url_or_id=EXAMPLE_URL)
    cache.put(seeded)

    # Cache hit: succeeds even though Playwright is not installed
    rc = capture_cli_main([EXAMPLE_URL, "--cache-dir", str(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert EXAMPLE_ID in out
    assert str(Path(tmp_path) / f"{EXAMPLE_ID}.json") in out
