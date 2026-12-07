"""Previously reviewed entries reserved for the next generated edition."""
from __future__ import annotations

import json
from pathlib import Path

from ux_daily_brief.article_identity import normalize_url
from ux_daily_brief.brief_content import BriefEntry, validate_entry
from ux_daily_brief.models import Article


def load_additions(
    queue_path: Path,
    manifests_dir: Path,
    *,
    day: str,
    used_ids: set[str],
    used_urls: set[str],
) -> list[tuple[Article, BriefEntry]]:
    """Never write history; a prepared/sent manifest consumes the reservation.

    Inspect all manifests so an old reservation cannot reappear after the
    publication history's seven-day duplicate window expires. A prepared edition
    also holds its reservation until its send outcome is reconciled.
    """
    if not queue_path.exists():
        return []
    ids = set(used_ids)
    urls = {normalize_url(url) for url in used_urls}
    for path in manifests_dir.glob("*.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("status") not in {"prepared", "sent"}:
            continue
        for item in manifest.get("articles", []):
            ids.add(item["article_id"])
            urls.add(normalize_url(item["url"]))

    additions = []
    for item in json.loads(queue_path.read_text(encoding="utf-8"))["entries"]:
        if item.get("not_before", "") > day:
            continue
        article = Article(**item["article"])
        entry = BriefEntry(**item["entry"])
        if (
            validate_entry(entry)
            or entry.article_id != article.article_id
            or entry.source != article.source
            or entry.url != article.url
            or article.review_status != "candidate"
        ):
            raise ValueError("Invalid reviewed edition addition")
        url = normalize_url(article.url)
        if not url:
            raise ValueError("Invalid addition URL")
        if article.article_id in ids or url in urls:
            continue
        if len(additions) >= 8:
            raise ValueError("Too many reserved entries for one edition")
        additions.append((article, entry))
        ids.add(article.article_id)
        urls.add(url)
    return additions
