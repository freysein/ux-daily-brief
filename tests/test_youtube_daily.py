"""Offline regression tests for score-based YouTube Worth Exploring fallback."""
from ux_daily_brief.models import Article
from ux_daily_brief.youtube_daily import top_youtube_fallback
from ux_daily_brief.pilot_output import choose_shortlinks


def row(n, score, *, qualified=False, status="scored", title=None):
    item = Article(
        "fireship", title or f"Interesting AI technology update number {n}",
        f"https://www.youtube.com/watch?v={n:011d}", "", "youtube",
    )
    return {**item.to_dict(), "score": score, "status": status, "qualified": qualified}


def test_selects_two_highest_not_qualified_and_prefers_them_in_links():
    rows = [row(1, 23), row(2, 55), row(3, 10), row(4, 95, qualified=True)]
    videos = top_youtube_fallback(rows, blocked_ids=set(), blocked_urls=set())
    assert [a.url for a in videos] == [rows[1]["url"], rows[0]["url"]]
    links = choose_shortlinks([(a, "weak") for a in videos], [])
    assert [a.article_id for a in links] == [a.article_id for a in videos]


def test_blocks_published_and_qualified_videos():
    rows = [row(1, 80, qualified=True), row(2, 40), row(3, 20)]
    links = top_youtube_fallback(
        rows, blocked_ids={rows[1]["article_id"]},
        blocked_urls={rows[2]["url"]},
    )
    assert links == []


def test_rejects_unscored_errors_and_bad_article_identity():
    rows = [row(1, 30, status="error"), row(2, 80, status="deferred"), row(3, 45)]
    rows[2]["article_id"] = "wrong"
    assert top_youtube_fallback(rows, blocked_ids=set(), blocked_urls=set()) == []


def test_rejects_invalid_max_links():
    import pytest
    with pytest.raises(ValueError):
        top_youtube_fallback([], blocked_ids=set(), blocked_urls=set(), max_links=-1)
