"""Opt-in collection of the YouTube feeds already approved in sources.yml."""
from dataclasses import replace
from pathlib import Path

import requests
import yaml

from ux_daily_brief.collectors.rss import fetch_feed, SOURCES_FILE
from ux_daily_brief.youtube import video_id


def collect_youtube(limit_per_feed: int = 10, *, sources_file: Path = SOURCES_FILE):
    if limit_per_feed < 1:
        raise ValueError("limit_per_feed must be positive")
    config = yaml.safe_load(sources_file.read_text(encoding="utf-8"))
    articles, statuses, seen = [], {}, set()
    for source, settings in config["sources"].items():
        if settings.get("access") != "youtube_rss":
            continue
        try:
            url = settings.get("feed_url", "")
            from urllib.parse import urlsplit
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc != "www.youtube.com" or parsed.path != "/feeds/videos.xml":
                raise ValueError("invalid_youtube_feed_url")
            count = 0
            for article in fetch_feed(source, url, limit=limit_per_feed):
                identifier = video_id(article.url)
                if identifier is None or identifier in seen:
                    continue
                seen.add(identifier)
                articles.append(replace(article, url=f"https://www.youtube.com/watch?v={identifier}", origin="youtube"))
                count += 1
            statuses[source] = {"status": "ok", "articles": count}
        except (requests.RequestException, ValueError) as exc:
            statuses[source] = {"status": "error", "error": type(exc).__name__}
    return articles, statuses
