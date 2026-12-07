from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from ux_daily_brief.models import Article
from ux_daily_brief.youtube import (
    MAX_TRANSCRIPT_BYTES, TranscriptError, fetch_transcript,
    extract_video_links, video_id,
)

ID = "abcdefghij1"
URL = f"https://www.youtube.com/watch?v={ID}"
TEXT = (
    "The usability session compared two navigation patterns with participants completing "
    "the same task. Participants explained their expectations before selecting a menu item. "
    "The presenter recommends documenting these expectations and testing menu labels with "
    "users before changing navigation. This is a synthetic test transcript."
)


def article(**kwargs):
    return Article(**{"source": "fireship", "title": "Testing navigation", "url": URL,
                     "excerpt": "DESCRIPTION MUST NOT BE EVIDENCE", "origin": "youtube", **kwargs})


@pytest.mark.parametrize("url", [URL, f"https://youtu.be/{ID}?t=3", f"https://m.youtube.com/watch?v={ID}&list=x", f"https://youtube.com/shorts/{ID}", f"https://youtube.com/live/{ID}", f"https://www.youtube-nocookie.com/embed/{ID}"])
def test_recognizes_supported_video_urls(url):
    assert video_id(url) == ID


@pytest.mark.parametrize("url", ["", "https://youtube.com/@channel", "https://youtube.com/playlist?list=x", f"https://youtube.com.evil.test/watch?v={ID}", f"https://youtube.com@evil.test/watch?v={ID}", f"ftp://youtu.be/{ID}", "https://youtu.be/short", URL + "&v=xxxxxxxxxxx"])
def test_rejects_non_video_and_deceptive_urls(url):
    assert video_id(url) is None


class Captions(list):
    language_code = "en"
    is_generated = False


def test_fetches_complete_transcript_and_metadata():
    captions = Captions([SimpleNamespace(text=TEXT), SimpleNamespace(text="The final recommendation is to test again.")])
    api = Mock()
    api.fetch.return_value = captions
    result = fetch_transcript(URL, api=api)
    assert result.text.endswith("test again.")
    assert result.video_id == ID
    assert result.language_code == "en"
    assert result.is_generated is False
    api.fetch.assert_called_once_with(ID, languages=["en", "en-US", "en-GB", "de", "de-DE"])


@pytest.mark.parametrize("text,reason", [("", "too_short"), ("[Music]", "too_short"), ("word " * MAX_TRANSCRIPT_BYTES, "context_limit"), ("測試 " * 5000, "context_limit")])
def test_empty_and_oversized_transcripts_rejected(text, reason):
    api = Mock()
    api.fetch.return_value = Captions([SimpleNamespace(text=text)])
    with pytest.raises(TranscriptError, match=reason):
        fetch_transcript(URL, api=api)


def test_provider_failure_does_not_expose_raw_response():
    api = Mock()
    api.fetch.side_effect = RuntimeError("SECRET RAW TRANSCRIPT")
    with pytest.raises(TranscriptError, match="transcript_unavailable:RuntimeError") as exc:
        fetch_transcript(URL, api=api)
    assert "SECRET" not in str(exc.value)


def test_real_library_adapter_without_network(monkeypatch):
    # Exercise the installed dependency's public constructor and fetch method.
    import youtube_transcript_api
    monkeypatch.setattr(youtube_transcript_api.YouTubeTranscriptApi, "fetch", lambda self, *a, **kw: Captions([SimpleNamespace(text=TEXT)]))
    assert fetch_transcript(URL).text == TEXT


def test_direct_newsletter_links_discovered_once():
    links = extract_video_links(f'<a href="{URL}">Navigation study</a>', f'https://youtu.be/{ID}.')
    assert links == [{"title": "Navigation study", "url": URL, "excerpt": ""}]


def test_newsletter_pipeline_discovers_video(monkeypatch):
    from ux_daily_brief import article_pipeline
    monkeypatch.setitem(article_pipeline.EXTRACTORS, "techcrunch", lambda html: [])
    items = article_pipeline.extract_from_newsletter({"source": "techcrunch", "body_html": f'<a href="{URL}">Navigation study</a>', "received_at": "2026-11-08T10:00:00+00:00"})
    assert len(items) == 1
    assert items[0].origin == "youtube"
    assert items[0].received_at is not None
    assert article_pipeline.extract_from_newsletter({"source": "unknown", "body_text": URL}) == []


def test_video_without_newsletter_excerpt_uses_transcript_gate(monkeypatch):
    from ux_daily_brief import article_pipeline
    monkeypatch.setitem(article_pipeline.EXTRACTORS, "wired", lambda text: [])
    items = article_pipeline.extract_from_newsletter({"source": "wired", "body_html": f'<a href="{URL}">Navigation</a>'})
    assert len(items) == 1
    assert items[0].review_status == "candidate"


def test_same_video_deduplicated_across_sources():
    from ux_daily_brief.deduplication import deduplicate_articles
    assert len(deduplicate_articles([article(), article(source="nngroup", title="Other heading", url=f"https://youtu.be/{ID}", origin="newsletter")])) == 1


def test_collector_uses_configured_feeds_only(tmp_path, monkeypatch):
    from ux_daily_brief.collectors import youtube
    config = tmp_path / "sources.yml"
    config.write_text("sources:\n  fireship:\n    access: youtube_rss\n    feed_url: https://www.youtube.com/feeds/videos.xml?channel_id=approved\n  pending:\n    access: pending\n  normal:\n    access: rss\n")
    fetch = Mock(return_value=[article(origin="rss"), article(url=f"https://youtu.be/{ID}"), article(url="https://example.com")])
    monkeypatch.setattr(youtube, "fetch_feed", fetch)
    items, statuses = youtube.collect_youtube(sources_file=config)
    assert len(items) == 1
    assert items[0].url == URL and items[0].origin == "youtube"
    assert list(statuses) == ["fireship"]
    assert fetch.call_count == 1


def test_unavailable_video_never_calls_ollama(monkeypatch):
    from ux_daily_brief import ollama_scoring, editorial_review, brief_generation
    post = Mock(side_effect=AssertionError("Ollama must not be called"))
    monkeypatch.setattr(requests, "post", post)
    for module, call in [(ollama_scoring, lambda: ollama_scoring.assess_article(article())), (editorial_review, lambda: editorial_review.review_article(article())), (brief_generation, lambda: brief_generation.generate_brief_entry(article(), "core_ux"))]:
        monkeypatch.setattr(module, "fetch_transcript", Mock(side_effect=TranscriptError("disabled")))
        with pytest.raises(TranscriptError):
            call()
    post.assert_not_called()


def test_brief_pipeline_rejects_missing_transcript():
    from ux_daily_brief.brief_pipeline import generate_brief
    from ux_daily_brief.source_enrichment import EnrichmentResult
    generate = Mock()
    result = generate_brief([(article(), "core_ux")], min_articles=1, max_articles=1, enrich=lambda _: EnrichmentResult(None, "fetch_failed", "disabled"), generate=generate)
    assert result.status == "empty"
    assert result.rejected[0]["reason"] == "disabled"
    generate.assert_not_called()


def test_youtube_never_uses_description_cache(monkeypatch, tmp_path):
    from ux_daily_brief import scoring_cache
    monkeypatch.setattr(scoring_cache, "CACHE_DIR", tmp_path)
    assert scoring_cache.load_cached(article()) is None
    with pytest.raises(ValueError, match="excerpt cache"):
        scoring_cache.save_cached(article(), {"status": "scored", "score": 90})
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("timestamp_field", ["published_at", "received_at"])
def test_youtube_survives_daily_selection_fallback(monkeypatch, tmp_path, timestamp_field):
    from datetime import datetime, timedelta, timezone
    from ux_daily_brief import daily_selection
    now = datetime(2026, 11, 8, 12, tzinfo=timezone.utc)
    item = article(**{timestamp_field: now - timedelta(hours=24)}, score=85)
    monkeypatch.setattr(daily_selection, "check_duplicate", lambda *a, **kw: SimpleNamespace(status="unique"))
    monkeypatch.setattr(daily_selection, "check_edition_duplicate", lambda *a, **kw: SimpleNamespace(status="unique"))
    result = daily_selection.build_daily_selection([item], now=now, db_path=tmp_path / "isolated.duckdb", editorial_results={item.article_id: {"classification": "core_ux"}}, fallback_max_age_hours=168)
    assert result.selected == [item]
