"""Isolated YouTube preview. Writes JSON to stdout; never sends or records publication."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ux_daily_brief.brief_pipeline import generate_brief
from ux_daily_brief.editorial_review import review_article, editorial_eligible
from ux_daily_brief.models import Article
from ux_daily_brief.ollama_scoring import assess_article
from ux_daily_brief.youtube import TranscriptError, video_id


def preview(article: Article) -> dict:
    result = {"mode": "dry_run", "url": article.url, "status": "started"}
    try:
        assessment = assess_article(article)
        result["score"] = assessment.score.total if assessment.score else None
        if assessment.score is None or not assessment.score.qualified:
            return {**result, "status": "not_qualified"}
        review = review_article(article)
        result["classification"] = review["classification"]
        if not editorial_eligible(review):
            return {**result, "status": "editorial_rejected"}
        brief = generate_brief([(article, review["classification"])], min_articles=1, max_articles=1)
        result.update(status=brief.status, entries=[asdict(entry) for entry in brief.entries], rejected=brief.rejected)
    except TranscriptError as exc:
        result.update(status="transcript_unavailable", reason=str(exc))
    except Exception as exc:
        result.update(status="error", reason=type(exc).__name__)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="YouTube video URL; fetches captions and calls local Ollama")
    parser.add_argument("--title", default="YouTube video")
    args = parser.parse_args()
    identifier = video_id(args.url)
    if identifier is None:
        parser.error("A valid YouTube video URL is required")
    article = Article(source="youtube_preview", title=args.title, url=f"https://www.youtube.com/watch?v={identifier}", excerpt="", origin="youtube")
    report = preview(article)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["status"] in {"error", "transcript_unavailable", "empty"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
