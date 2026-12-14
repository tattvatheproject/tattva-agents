"""CLI: ``tattva-fetch-transcripts`` restores the benchmark and pilot transcripts locally.

Transcripts belong to the video creators, so they are not stored in the repository. The
manifest (``data/transcripts.manifest.json``) records each video's ID, where its transcript goes
and the ``content_sha256`` of the version the saved results were produced from. This command
fetches every missing transcript through the gateway and reports whether its hash matches: a
mismatch means YouTube's captions changed, so results on that video may not reproduce exactly.
Exit codes: 0 = all present and matching, 1 = some differ, 3 = some could not be fetched.
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tattva.gateway.caption_saver import save_captions
from tattva.gateway.errors import GatewayError
from tattva.gateway.gateway import TranscriptGateway
from tattva.gateway.models import Transcript

DEFAULT_MANIFEST = Path("data/transcripts.manifest.json")


def load_manifest(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["videos"]


def _saved_sha(path: Path) -> str | None:
    try:
        return Transcript.model_validate_json(path.read_text(encoding="utf-8")).content_sha256
    except (OSError, ValueError):
        return None


def restore(
    entries: list[dict[str, Any]],
    fetch: Callable[[str], Transcript],
    *,
    root: Path = Path("."),
    log: Callable[[str], None] = print,
) -> dict[str, list[str]]:
    """Fetch each missing transcript; return video IDs grouped as ok / changed / failed."""
    result: dict[str, list[str]] = {"ok": [], "changed": [], "failed": []}
    for entry in entries:
        vid, expected = entry["video_id"], entry["content_sha256"]
        out = root / entry["path"]
        if _saved_sha(out) == expected:
            result["ok"].append(vid)
            log(f"{vid}: already present")
            continue
        try:
            transcript = fetch(vid)
        except GatewayError as err:
            result["failed"].append(vid)
            log(f"{vid}: could not fetch ({err})")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(transcript.model_dump_json(indent=2), encoding="utf-8")
        if transcript.content_sha256 == expected:
            result["ok"].append(vid)
            log(f"{vid}: wrote {out}")
        else:
            result["changed"].append(vid)
            log(f"{vid}: wrote {out}, but captions changed since the benchmark (sha differs)")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tattva-fetch-transcripts", description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--capture",
        action="store_true",
        help="on cache miss, capture captions in a visible local Playwright browser",
    )
    parser.add_argument("--headless", action="store_true", help="headless Playwright capture")
    args = parser.parse_args(argv)

    gateway = TranscriptGateway.from_env(use_caption_saver=args.capture or None)
    if args.capture and args.headless:
        gateway.caption_saver = functools.partial(save_captions, headless=True)

    result = restore(load_manifest(args.manifest), gateway.ingest)
    print(
        f"{len(result['ok'])} ok, {len(result['changed'])} changed, "
        f"{len(result['failed'])} failed",
        file=sys.stderr,
    )
    if result["failed"]:
        return 3
    return 1 if result["changed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
