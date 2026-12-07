"""Offline integration dry run through real scoring, review and brief code."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from ux_daily_brief.article_pipeline import extract_from_newsletter
from ux_daily_brief.models import Article

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("youtube_dry_run", ROOT / "scripts/run_youtube_dry_run.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

TRANSCRIPT = (
    "In this synthetic usability session, participants compared two navigation menus "
    "while completing the same task. They described their expectations before choosing "
    "a menu item. The presenter recommends recording these expectations and testing "
    "labels with users before changing the navigation. The session provides qualitative "
    "observations and does not report conversion measurements."
)


def test_offline_full_pipeline_dry_run(monkeypatch):
    import youtube_transcript_api
    from ux_daily_brief import article_pipeline, publication_history

    class Captions(list):
        language_code = "en"
        is_generated = True

    monkeypatch.setattr(youtube_transcript_api.YouTubeTranscriptApi, "fetch", lambda self, *a, **kw: Captions([SimpleNamespace(text=TRANSCRIPT)]))
    forbidden = Mock(side_effect=AssertionError("Dry run must not write state or make external requests"))
    monkeypatch.setattr(Path, "write_text", forbidden)
    monkeypatch.setattr(requests.Session, "request", forbidden)
    monkeypatch.setattr(publication_history, "record_publication", forbidden)

    prompts = []

    def model_post(url, *, json: dict, **kwargs):
        assert url == "http://localhost:11434/api/generate"
        prompts.append(json["prompt"])
        assert TRANSCRIPT in json["prompt"]
        assert "DESCRIPTION MUST NOT BE EVIDENCE" not in json["prompt"]
        assert json["options"]["num_ctx"] == 32768
        fields = json["format"]["properties"]
        if "ux_relevance" in fields:
            payload = {name: 85 for name in ("ux_relevance", "practical_usefulness", "novelty", "credibility", "business_impact")}
            payload.update(reason="A synthetic qualitative navigation study.", ux_impact="Potential implication: Test navigation labels before changing menus.", insufficient_context=False)
        elif "classification" in fields:
            payload = {"classification": "core_ux", "evidence": "Participants compared navigation menus.", "reason": "Usability research is directly relevant."}
        else:
            payload = {"title": "Testing navigation expectations", "summary": "A synthetic usability session compared two navigation menus while participants completed the same task. Participants described their expectations before choosing menu items. The presenter recommends recording expectations and testing labels with users before changing navigation. The study provides qualitative observations rather than conversion measurements, so the findings cannot establish improvements to completion rates or business outcomes. The session focuses on menu labels and users' expectations.", "ux_impact": "Potential implication: Test navigation labels before changing menus.", "category": "UX & Research", "insufficient_context": False}
        response = Mock()
        # Local alias avoids shadowing the json module with the payload argument.
        import json as json_module
        response.json.return_value = {"response": json_module.dumps(payload)}
        return response

    monkeypatch.setattr(requests, "post", model_post)
    monkeypatch.setitem(article_pipeline.EXTRACTORS, "techcrunch", lambda _: [])
    videos = extract_from_newsletter({"source": "techcrunch", "body_html": '<a href="https://youtu.be/abcdefghij1">Testing navigation</a>'})
    videos[0].excerpt = "DESCRIPTION MUST NOT BE EVIDENCE"
    report = runner.preview(videos[0])
    assert report["status"] == "complete"
    assert report["score"] == 85
    assert report["classification"] == "core_ux"
    assert len(report["entries"]) == 1
    assert len(prompts) == 3
    assert report["entries"][0]["url"] == "https://www.youtube.com/watch?v=abcdefghij1"
    forbidden.assert_not_called()
    print(json.dumps({"verification": "offline; synthetic transcript and simulated Ollama responses", **report}, indent=2))


@pytest.mark.parametrize("failure", ["TranscriptsDisabled", "RequestBlocked", "NoTranscriptFound", "VideoUnavailable"])
def test_dry_run_stops_on_provider_failure(monkeypatch, failure):
    import youtube_transcript_api
    error = type(failure, (Exception,), {})
    monkeypatch.setattr(youtube_transcript_api.YouTubeTranscriptApi, "fetch", Mock(side_effect=error("provider details")))
    post = Mock(side_effect=AssertionError("No Ollama without transcript"))
    monkeypatch.setattr(requests, "post", post)
    report = runner.preview(Article("fireship", "Video", "https://youtu.be/abcdefghij1", "description", "youtube"))
    assert report["status"] == "transcript_unavailable"
    assert failure in report["reason"]
    assert "provider details" not in report["reason"]
    post.assert_not_called()
