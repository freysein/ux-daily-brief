"""Read-only YouTube discovery/transcript-eligibility preview.

Use --feed-fixture for offline tests or --online to fetch channel feeds.
No transcript/content database, publication history or email state writes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ux_daily_brief.youtube_intelligence import (  # noqa: E402
    ManualTranscriptProvider, approved_channels, discover, inspect_videos,
    parse_feed, apply_incremental_filter,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/sources.yml")
    parser.add_argument("--transcripts", type=Path, default=ROOT / "data/inbox/youtube_transcripts")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--online", action="store_true", help="Fetch public YouTube RSS feeds")
    source.add_argument("--feed-fixture", type=Path, help="Offline Atom XML fixture for --source")
    parser.add_argument("--source", help="Configured source ID for --feed-fixture")
    parser.add_argument("--seen-video-ids", type=Path, help="Optional JSON array, read only")
    parser.add_argument("--limit-per-channel", type=int, default=15)
    args = parser.parse_args()
    channels = approved_channels(args.config)
    if args.online:
        videos, feed_status = discover(args.config, limit_per_channel=args.limit_per_channel)
    else:
        if args.source not in channels:
            parser.error("--source must match an approved configured YouTube source")
        xml = args.feed_fixture.read_bytes()
        videos = parse_feed(args.source, channels[args.source]["channel_id"], xml)
        feed_status = {args.source: {"status": "fixture", "discovered": len(videos)}}
    if args.seen_video_ids:
        seen = json.loads(args.seen_video_ids.read_text(encoding="utf-8"))
        if not isinstance(seen, list) or not all(isinstance(x, str) for x in seen):
            parser.error("--seen-video-ids needs JSON array of strings")
        videos = apply_incremental_filter(videos, set(seen))
    report = inspect_videos(videos, ManualTranscriptProvider(args.transcripts))
    report["feed_status"] = feed_status
    report["mode"] = "read_only_preview"
    report["production_integration"] = "disabled_pending_approval"
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
