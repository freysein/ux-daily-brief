from datetime import datetime, timezone
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from ux_daily_brief.youtube_intelligence import (
    Video, Transcript, ManualTranscriptProvider, AuthorizedYouTubeCaptionsProvider,
    approved_channels, apply_incremental_filter, classify_video, discover,
    inspect_videos, ollama_synthesis, parse_feed, parse_srt, transcript_chunks,
)

CHANNEL = "UCsBjURrPoezykLs9EqgamOA"
VIDEO = Video("AbCdEfGhI12", CHANNEL, "fireship", "How to design a UI", "An actual walkthrough", datetime(2026, 11, 20, tzinfo=timezone.utc))
WORDS = " ".join(f"sentence{i}" for i in range(200))


def yaml_config(tmp_path):
    path = tmp_path / "sources.yml"
    path.write_text(f'''sources:\n  fireship:\n    name: Fireship\n    access: youtube_rss\n    processing: transcript_required\n    feed_url: https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL}\n  iaap_dach:\n    name: IAAP DACH\n    access: newsletter\n''')
    return path


def atom(video_id="AbCdEfGhI12", channel=CHANNEL):
    return f'''<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><yt:channelId>{channel}</yt:channelId><entry><yt:videoId>{video_id}</yt:videoId><yt:channelId>{channel}</yt:channelId><title>Design tutorial</title><published>2026-11-20T09:00:00+00:00</published><link href="https://www.youtube.com/watch?v={video_id}"/><summary>Visual UX</summary></entry></feed>'''.encode()


def transcript(status="complete", rights=True, lang="en", text=WORDS, evidence="Owner verified complete closed-caption coverage"):
    return Transcript(VIDEO.video_id, status, lang, text, "approved_manual", rights, evidence)


def test_configured_sources_only(tmp_path):
    conf = approved_channels(yaml_config(tmp_path))
    assert list(conf) == ["fireship"]


def test_xml_discovery_valid_and_owner_verified():
    rows = parse_feed("fireship", CHANNEL, atom())
    assert len(rows) == 1 and rows[0].url.endswith("AbCdEfGhI12")
    assert rows[0].article().origin == "youtube"
    with pytest.raises(ValueError, match="unexpected channel"):
        parse_feed("fireship", CHANNEL, atom(channel="UC0000000000000000000000"))


def test_invalid_video_ignored():
    assert not parse_feed("fireship", CHANNEL, atom(video_id="wrong"))


def test_discovery_http_errors_do_not_crash(tmp_path):
    class Failure:
        def __call__(self, *a, **k):
            import requests
            raise requests.Timeout()
    rows, status = discover(yaml_config(tmp_path), fetcher=Failure())
    assert rows == [] and status["fireship"]["status"] == "error"


def test_dedupe_by_video_id():
    report = inspect_videos([VIDEO, VIDEO], ManualTranscriptProvider(Path("/does/not/exist")))
    assert report["video_count"] == 1
    assert len(apply_incremental_filter([VIDEO], {VIDEO.video_id})) == 0


@pytest.mark.parametrize("status", ["partial", "unavailable", "access_denied", "error"])
def test_unusable_transcript_link_only(status):
    result, reason = classify_video(VIDEO, transcript(status=status))
    assert result == "worth_exploring" and reason


def test_complete_unapproved_rejected_for_analysis():
    assert not transcript(rights=False).usable
    assert classify_video(VIDEO, transcript(rights=False))[0] == "worth_exploring"


def test_complete_requires_evidence():
    assert not transcript(evidence="").usable


def test_languages_and_long_transcripts():
    assert transcript(lang="de").usable
    assert not transcript(lang="fr").usable
    long = transcript(text=" ".join("word" for _ in range(2800)))
    assert len(transcript_chunks(long)) == 3


def test_malformed_manual_json_and_id_mismatch(tmp_path):
    path = tmp_path / f"{VIDEO.video_id}.json"
    path.write_text("{not-json")
    assert ManualTranscriptProvider(tmp_path).get(VIDEO).status == "error"
    path.write_text(json.dumps({"video_id": "different", "status": "complete", "text": WORDS}))
    assert ManualTranscriptProvider(tmp_path).get(VIDEO).status == "error"


def test_valid_manual_transcript(tmp_path):
    p = tmp_path / f"{VIDEO.video_id}.json"
    p.write_text(json.dumps({"video_id": VIDEO.video_id, "status": "complete", "language": "de", "text": WORDS, "rights_approved": True, "completeness_evidence": "Publisher supplied full captions", "acquisition_source": "publisher"}))
    assert ManualTranscriptProvider(tmp_path).get(VIDEO).usable


def test_srt_parser():
    assert parse_srt("1\n00:00:01,000 --> 00:00:02,000\nHello world\n") == "Hello world"


def test_official_api_denied_does_not_fallback():
    provider = AuthorizedYouTubeCaptionsProvider("placeholder", {VIDEO.video_id})
    class Denied:
        status_code = 403
    class Session:
        def get(self, *args, **kwargs): return Denied()
    provider.session = Session()
    assert provider.get(VIDEO).status == "access_denied"
    assert AuthorizedYouTubeCaptionsProvider("placeholder", set()).get(VIDEO).status == "access_denied"


def test_expired_promotion_rejected():
    video = Video(VIDEO.video_id, CHANNEL, "fireship", "Webinar on 2026-01-01", "register now", VIDEO.published_at)
    assert classify_video(video, transcript(), now=datetime(2026, 11, 22, tzinfo=timezone.utc))[0] == "rejected"


def test_ollama_requires_approved_transcript():
    with pytest.raises(ValueError):
        ollama_synthesis(VIDEO, transcript(status="partial"))


def test_ollama_chunking_and_output_with_fake_http():
    class Fake:
        def __init__(self): self.calls = []
        def post(self, url, json, timeout):
            self.calls.append(json)
            response = {"response": "one fact"} if "format" not in json else {"response": __import__("json").dumps({"summary": " ".join(["factual"]*80), "ux_impact": "Check accessibility", "evidence": "Transcript excerpt"})}
            obj = Mock()
            obj.json.return_value = response
            return obj
    fake = Fake()
    result = ollama_synthesis(VIDEO, transcript(), session=fake)
    assert len(fake.calls) == 2 and result["ux_impact"]


def test_real_youtube_atom_header_omits_uc_prefix():
    from xml.etree import ElementTree as ET
    payload = atom()
    root = ET.fromstring(payload)
    yt = "{http://www.youtube.com/xml/schemas/2015}"
    root.find(yt + "channelId").text = CHANNEL[2:]
    result = parse_feed("fireship", CHANNEL, ET.tostring(root))
    assert len(result) == 1
    assert result[0].channel_id == CHANNEL


def test_unrelated_channel_header_rejected_even_without_uc_prefix():
    from xml.etree import ElementTree as ET
    root = ET.fromstring(atom())
    yt = "{http://www.youtube.com/xml/schemas/2015}"
    root.find(yt + "channelId").text = "0" * 22
    with pytest.raises(ValueError, match="unexpected channel"):
        parse_feed("fireship", CHANNEL, ET.tostring(root))
