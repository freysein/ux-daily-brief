"""YouTube recognition and complete caption retrieval; no description fallback."""
from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import parse_qs, urlsplit

import requests

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
# Conservative byte budget: even byte-level tokenization fits num_ctx=32768
# with space for the editorial prompt and response. Never silently truncate.
MAX_TRANSCRIPT_BYTES = 24000


def video_id(url: str) -> str | None:
    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme not in {"https", "http"} or parsed.username or parsed.password:
            return None
        host = (parsed.hostname or "").lower()
        if host in {"youtu.be", "www.youtu.be"}:
            candidate = parsed.path.removeprefix("/")
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "www.youtube-nocookie.com", "youtube-nocookie.com"}:
            parts = parsed.path.strip("/").split("/")
            if parsed.path == "/watch":
                values = parse_qs(parsed.query).get("v", [])
                candidate = values[0] if len(values) == 1 else ""
            elif len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
                candidate = parts[1]
            else:
                return None
        else:
            return None
        return candidate if VIDEO_ID.fullmatch(candidate) else None
    except (ValueError, TypeError):
        return None


def is_youtube(article) -> bool:
    # An invalid URL on an explicitly marked video must also fail closed.
    return article.origin == "youtube" or video_id(article.url) is not None


class TranscriptError(ValueError):
    """Safe diagnostic; never includes transcript or HTTP response contents."""


@dataclass(frozen=True)
class Transcript:
    video_id: str
    text: str
    language_code: str
    is_generated: bool


def validate_transcript(text: str) -> str:
    text = " ".join(text.split())
    if len(text.split()) < 25:
        raise TranscriptError("transcript_empty_or_too_short")
    if len(text.encode("utf-8")) > MAX_TRANSCRIPT_BYTES:
        raise TranscriptError("transcript_exceeds_context_limit")
    return text


def extract_video_links(body_html: str, body_text: str) -> list[dict]:
    """Discover direct links only; never follow newsletter redirects."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(body_html, "html.parser")
    links = [(a.get("href", ""), a.get_text(" ", strip=True)) for a in soup.find_all("a", href=True)]
    links.extend((url.rstrip(".,;!?)"), "") for url in re.findall(r"https?://[^\s<>\"']+", body_text))
    result, seen = [], set()
    for url, title in links:
        identifier = video_id(url)
        if identifier is None or identifier in seen:
            continue
        seen.add(identifier)
        result.append({"title": title or f"YouTube video {identifier}", "url": f"https://www.youtube.com/watch?v={identifier}", "excerpt": ""})
    return result


class _TimeoutSession(requests.Session):
    def request(self, *args, **kwargs):
        kwargs.setdefault("timeout", (10, 30))
        return super().request(*args, **kwargs)


def fetch_transcript(url: str, *, api=None) -> Transcript:
    identifier = video_id(url)
    if identifier is None:
        raise TranscriptError("invalid_youtube_url")

    session = None
    try:
        if api is None:
            try:
                from youtube_transcript_api import YouTubeTranscriptApi
            except ImportError as exc:
                raise TranscriptError("transcript_dependency_missing") from exc
            session = _TimeoutSession()
            api = YouTubeTranscriptApi(http_client=session)
        # Manual captions preferred by the provider; no translation or audio download.
        fetched = api.fetch(identifier, languages=["en", "en-US", "en-GB", "de", "de-DE"])
        text = validate_transcript(" ".join(snippet.text for snippet in fetched))
        return Transcript(identifier, text, fetched.language_code, fetched.is_generated)
    except TranscriptError:
        raise
    except Exception as exc:
        # Provider exceptions can contain URLs and raw response details.
        raise TranscriptError(f"transcript_unavailable:{type(exc).__name__}") from exc
    finally:
        if session is not None:
            session.close()
