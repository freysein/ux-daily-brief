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
