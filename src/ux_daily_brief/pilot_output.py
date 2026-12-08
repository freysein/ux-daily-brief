"""Conservative link-only supplements for the UX Daily Brief pilot.

This module never fetches third-party article text and never claims to
summarise a source. Only previously selected, non-published candidates
may become supplemental links.
"""
from __future__ import annotations

from html import escape
import re
from urllib.parse import urlsplit

from ux_daily_brief.youtube import video_id

_BAD_TITLE = re.compile(
    r"^(?:teilnahmegebühr\s*:|user behavior|the big interview|"
    r"heute um \d{1,2} uhr\s*:|morgen geht.s los\s*:|"
    r"das online-seminar findet|donnerstag\s*:)\s*",
    re.IGNORECASE,
)
_EVENT = re.compile(r"\b(?:webinar|seminar|workshop|tickets?|last places|letzte plätze|"
                    r"heute|morgen|übermorgen|anmeldung|register now)\b", re.IGNORECASE)


def eligible_shortlink(article) -> bool:
    """Reject unusable headings, uncertain article status and event promotions."""
    title = article.title.strip()
    url = urlsplit(article.url.strip())
    return (
        article.review_status == "candidate"
        and 12 <= len(title) <= 210
        and len(title.split()) >= 3
        and not _BAD_TITLE.search(title)
        and not _EVENT.search(title)
        and url.scheme == "https"
        and bool(url.hostname)
        and url.username is None
        and url.password is None
    )


def choose_shortlinks(candidates, entries, *, max_links=7, max_total=15):
    """Take link-only recommendations from already selected candidates."""
    used = {entry.article_id for entry in entries}
    limit = max(0, min(max_links, max_total - len(entries)))
    links = []
    urls = set()
    for article, classification in candidates:
        if len(links) >= limit:
            break
        if article.article_id in used or article.url in urls:
            continue
        if classification not in {"core_ux", "adjacent", "weak"}:
            continue
        if not eligible_shortlink(article):
            continue
        links.append(article)
        used.add(article.article_id)
        urls.add(article.url)
    return links


def render_with_shortlinks(original_html: str, links, *, summaries=None) -> str:
    """Inject an email-safe section into an existing HTML report."""
    if not links:
        return original_html
    summaries = summaries or {}
    content = [
        '<section style="margin:32px 0 20px; padding:20px 0; border-top:2px solid #ddd;">',
        '<h2 style="font-size:22px; margin:0 0 8px;">Worth Exploring</h2>',
        '<p style="font-size:13px;color:#666;margin:0 0 16px;">',
        'Additional reading &amp; watching · Curated original sources.</p>',
        '<ol style="padding-left:24px;">',
    ]
    for a in links:
        video = video_id(a.url) is not None
        caption = summaries.get(a.article_id, "")
        caption = " ".join(caption.split()) if isinstance(caption, str) else ""
        if caption and not 150 <= len(caption) <= 200:
            caption = ""
        source_label = ("Video · " if video else "Article · ") + a.source
        summary_html = (
            f'<div style="font-size:13px;line-height:1.5;color:#374151;'
            f'margin-top:5px;">{escape(caption)}</div>' if caption else ''
        )
        content.append(
            '<li style="margin:0 0 16px;line-height:1.5;">'
            f'<a href="{escape(a.url, quote=True)}" '
            f'style="color:#145cc2;">{escape(a.title)}</a>'
            f'<div style="font-size:12px;color:#666;">{escape(source_label)}</div>'
            + summary_html +
            '</li>'
        )
    content.extend(['</ol>', '</section>'])
    section = '\n'.join(content)
    match = re.search(r'</body\s*>', original_html, flags=re.IGNORECASE)
    if match:
        return original_html[:match.start()] + section + '\n' + original_html[match.start():]
    return original_html + section
