import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from ux_daily_brief.brief_pipeline import BriefPipelineResult
from ux_daily_brief.edition_additions import load_additions
from ux_daily_brief.models import Article

DAY = "2026-11-09"


def queued_item():
    article = Article("nngroup", "5 Design Principles in Context: Stripe", "https://www.youtube.com/watch?v=qooOXNmdCH4", "", "youtube")
    return {
        "not_before": DAY,
        "article": {"source": article.source, "title": article.title, "url": article.url, "excerpt": "", "origin": "youtube"},
        "entry": {
            "article_id": article.article_id, "title": "Stripe's Visual Design Principles in Action",
            "summary": "The video analyzes Stripe Connect's website to demonstrate five core visual design principles: visual hierarchy, scale, contrast, balance, and gestalt principles. These principles guide user attention, emphasize importance, and organize content effectively. The design uses size, color, and spacing to create a structured, readable experience.",
            "ux_impact": "Practitioners should intentionally apply visual hierarchy, scale, contrast, balance, and gestalt principles to guide user attention, enhance readability, and improve information organization in their own designs.",
            "category": "UX & Research", "source": article.source, "url": article.url,
            "editorial_classification": "core_ux",
        },
    }


@pytest.fixture
def paths(tmp_path):
    queue = tmp_path / "data/state/next_edition_additions.json"
    queue.parent.mkdir(parents=True)
    queue.write_text(json.dumps({"entries": [queued_item()]}))
    manifests = queue.parent / "ux_pilot_runs"
    manifests.mkdir()
    return queue, manifests


def load(paths, **kwargs):
    return load_additions(*paths, day=kwargs.pop("day", DAY), used_ids=kwargs.pop("used_ids", set()), used_urls=kwargs.pop("used_urls", set()))


def test_reviewed_addition_loaded_once_without_writes(paths):
    before = paths[0].read_bytes()
    result = load(paths)
    assert len(result) == 1
    assert result[0][1].summary.startswith("The video")
    assert paths[0].read_bytes() == before
    assert list(paths[1].iterdir()) == []


def test_reservation_waits_until_next_edition(paths):
    assert load(paths, day="2026-11-08") == []


@pytest.mark.parametrize("status", ["prepared", "sent"])
def test_manifest_consumes_reservation_beyond_history_window(paths, status):
    item = queued_item()["entry"]
    (paths[1] / f"{DAY}.json").write_text(json.dumps({"status": status, "articles": [{"article_id": "different-id", "url": item["url"]}]}))
    assert load(paths, day="2026-12-01") == []


def test_history_url_prevents_duplicate(paths):
    assert load(paths, used_urls={queued_item()["entry"]["url"]}) == []


def test_mismatched_entry_rejected(paths):
    item = queued_item()
    item["entry"]["article_id"] = "wrong"
    paths[0].write_text(json.dumps({"entries": [item]}))
    with pytest.raises(ValueError, match="Invalid reviewed"):
        load(paths)


def test_runner_reserves_slot_renders_and_records_only_after_ack(paths, monkeypatch):
    spec = importlib.util.spec_from_file_location("pilot_additions_test", Path(__file__).resolve().parents[1] / "scripts/ux_daily_pilot_runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    root = paths[0].parents[2]
    report = root / "data/reports"
    report.mkdir()
    monkeypatch.setattr(runner, "ROOT", root)
    monkeypatch.setattr(runner, "STATE", paths[1])
    monkeypatch.setattr(runner, "REPORT", report)
    monkeypatch.setattr(runner, "extract_from_inbox", lambda _: [])
    monkeypatch.setattr(runner, "recently_published_ids", lambda **kw: set())
    monkeypatch.setattr(runner, "recently_published_urls", lambda **kw: set())
    row = {**queued_item()["article"], "article_id": queued_item()["entry"]["article_id"]}
    monkeypatch.setattr(runner, "load_json", lambda name: {"selected": [row]} if "selection" in name else {"results": [row]})
    generate = Mock(return_value=BriefPipelineResult())
    monkeypatch.setattr(runner, "generate_brief", generate)
    history = Mock()
    monkeypatch.setattr(runner, "record_publication", history)
    runner.generate(DAY, preview=True)
    assert not runner.path_for(DAY).exists()
    preview = report / f"UX_Daily_Brief_PREVIEW_{DAY}.html"
    assert "The video analyzes" in preview.read_text()
    assert "Watch video →" in preview.read_text()
    generate.assert_called_with([], max_articles=7, min_articles=1)
    history.assert_not_called()

    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **kw: Mock(returncode=0))
    runner.generate(DAY)
    manifest = json.loads(runner.path_for(DAY).read_text())
    assert manifest["status"] == "prepared"
    assert manifest["featured_count"] == 1
    assert manifest["articles"][0]["url"] == row["url"]
    history.assert_not_called()
    runner.acknowledge(DAY)
    history.assert_called_once()
    runner.acknowledge(DAY)
    history.assert_called_once()
    assert load(paths, day="2026-12-01") == []
