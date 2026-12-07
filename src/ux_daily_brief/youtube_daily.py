"""Rank pre-curated, non-qualified videos for Worth Exploring (links only).

Never force low-scoring videos into a generated newsletter article.
Only previously completed scoring rows are eligible, and publication/edition
duplicates are excluded by normalized URL and article ID.
"""
from __future__ import annotations

from math import isfinite

from ux_daily_brief.article_identity import normalize_url
from ux_daily_brief.models import Article
from ux_daily_brief.pilot_output import eligible_shortlink
from ux_daily_brief.youtube import video_id


def top_youtube_fallback(rows: list[dict], *, blocked_ids: set[str],
                         blocked_urls: set[str], max_links: int = 2) -> list[Article]:
    """Highest-scored eligible non-qualified videos, stable on ties."""
    if max_links < 0:
        raise ValueError("max_links must be nonnegative")
    ids = set(blocked_ids)
    urls = {normalize_url(url) for url in blocked_urls}
    candidates = []
    for row in rows:
        if row.get("origin") != "youtube" or row.get("status") != "scored":
            continue
        if row.get("qualified") is not False:
            continue
        score = row.get("score")
        if type(score) not in (int, float) or not isfinite(score):
            continue
        if not video_id(str(row.get("url", ""))):
            continue
        if row.get("review_status", "candidate") != "candidate":
            continue
        try:
            article = Article(
                source=row["source"], title=row["title"], url=row["url"],
                excerpt=row.get("excerpt") or "", origin="youtube",
                review_status=row.get("review_status", "candidate"),
            )
        except (KeyError, TypeError, ValueError):
            continue
        key = normalize_url(article.url)
        if (row.get("article_id") != article.article_id or
                article.article_id in ids or not key or key in urls or
                not eligible_shortlink(article)):
            continue
        candidates.append((float(score), article))
    candidates.sort(key=lambda pair: (-pair[0], pair[1].source, pair[1].title.casefold()))
    result = []
    for score, article in candidates:
        key = normalize_url(article.url)
        if article.article_id in ids or key in urls:
            continue
        result.append(article)
        ids.add(article.article_id)
        urls.add(key)
        if len(result) >= max_links:
            break
    return result[:max_links]
