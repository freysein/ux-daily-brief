from types import SimpleNamespace
from ux_daily_brief.pilot_output import (
    choose_shortlinks, eligible_shortlink, render_with_shortlinks
)


def candidate(i, title="Useful principles for better user experience", status="candidate"):
    return SimpleNamespace(article_id=str(i), title=title,
        url=f"https://example.com/{i}", source="page", review_status=status)


def test_shortlinks_are_capped_and_do_not_repeat_featured():
    candidates = [(candidate(i), "adjacent") for i in range(20)]
    entries = [SimpleNamespace(article_id=str(i)) for i in range(8)]
    out = choose_shortlinks(candidates, entries)
    assert len(out) == 7
    assert all(x.article_id not in {e.article_id for e in entries} for x in out)


def test_reject_bad_titles_and_review_status():
    assert not eligible_shortlink(candidate(1, "Teilnahmegebühr:"))
    assert not eligible_shortlink(candidate(2, "Donnerstag: Webinar für Designer"))
    assert not eligible_shortlink(candidate(3, status="review"))


def test_escapes_html_and_inserts_before_body_close():
    link = candidate(1, "Design & creativity for <everyone>")
    html = render_with_shortlinks("<html><body><h1>Brief</h1></body></html>", [link])
    assert "Design &amp; creativity for &lt;everyone&gt;" in html
    assert html.index("Worth Exploring") < html.index("</body>")


def test_worth_exploring_labels_videos_and_shows_short_summary():
    from ux_daily_brief.models import Article
    movie = Article("fireship", "This is an interesting AI research video",
                    "https://www.youtube.com/watch?v=abcdefghij1", "", "youtube")
    summary = ("The video discusses how a recent software change affects users, "
               "focusing on the technical background and practical implications. "
               "It presents the speaker's interpretation, not a verified result.")
    assert 150 <= len(summary) <= 200
    html = render_with_shortlinks("<html><body></body></html>", [movie],
                                  summaries={movie.article_id: summary})
    assert "Additional reading &amp; watching" in html
    assert "Video · fireship" in html
    from html import escape
    assert escape(summary) in html
    assert "UX Impact:" not in html


def test_worth_exploring_article_label_and_escaped_summary():
    story = candidate(1)
    summary = ("An article explains how different design decisions affect users "
               "and describes practical examples that teams can consider. "
               "The overview remains descriptive and does not invent study outcomes.")
    assert 150 <= len(summary) <= 200
    html = render_with_shortlinks("<body></body>", [story],
                                  summaries={story.article_id: summary})
    assert "Article · page" in html
    assert summary in html
