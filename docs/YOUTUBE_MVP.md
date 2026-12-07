# YouTube Transcript Intelligence – isolated MVP

Status: **not connected to daily 06:00 runner**. No production DB or n8n changes.

## What is implemented

- YouTube feed discovery from already configured `youtube_rss` sources, strict feed and channel ID checks, canonical video IDs, XML parsing, per-channel fetch status, deduplication, and an optional **read-only** seen-video list.
- Transcript provider abstraction, explicit complete/partial/unavailable/access_denied/error statuses, language/rights/evidence metadata, manual publisher-approved transcript JSON import, and official OAuth caption provider for tracks the account is entitled to download. An official captions track is conservatively marked **partial** until coverage can be independently established.
- Ollama chunked extraction/synthesis for **complete, approved** transcripts only; no claims about having watched video.
- Adapter to existing `Article(origin='youtube')` and previews showing prospective Featured/Worth Exploring eligibility. Publication is **not** enabled and no full content is used when rights or completeness are absent.
- Tests with synthetic fixtures. Read-only preview (no output file is written unless shell explicitly redirects stdout).

## IMPORTANT: full caption retrieval limits

YouTube Data API `captions.list` exposes tracks, not caption text. Official `captions.download` requires appropriate OAuth and rights; a normal viewer generally cannot bulk-download captions from unrelated creators via that API. The MVP intentionally DOES NOT scrape YouTube pages or use unauthorized third-party transcript-download tricks. Do not enable automated full analysis of unrelated creators without explicit documented rights and source-policy approval. For channels without access, metadata-only links are the supported fallback.

## Configuration

Existing `config/sources.yml`: `fireship`, `two_minute_papers`, `the_futur` are configured with approved YouTube RSS URLs. IAAP DACH has only a newsletter source; its YouTube channel ID has not been verified and MUST NOT be guessed.

## Local install without overwriting project files

Review `git status --short` before copying the package. All files here are **new paths** in the repo, but Codex may have added similarly named local files: verify existence first.

```bash
cd /Users/florianfrey/ux-daily-brief
# Extract the ZIP into a separate staging directory first
mkdir -p /tmp/ux-youtube-mvp
unzip -o ~/Downloads/ux_youtube_mvp.zip -d /tmp/ux-youtube-mvp
find /tmp/ux-youtube-mvp -type f
# Installs NEW files only; refuses overwriting any existing path:
sh /tmp/ux-youtube-mvp/install_youtube_mvp.sh
```

## Test, no network

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_youtube_intelligence.py -q
```

## Safe dry run on configured public feeds (network GET only)

```bash
PYTHONPATH=src .venv/bin/python scripts/youtube_mvp_preview.py --online --limit-per-channel 10
```

All videos without publisher-supplied, approved complete transcripts will appear as `worth_exploring` candidates. These are **not** automatically published and should still pass editorial selection, duplication and rights gates. To avoid confusing metadata links with complete transcript analysis, do not label these as transcribed.

## Manual transcript sample (not actual video data)

For a video with valid 11-character YouTube ID, create `data/inbox/youtube_transcripts/<video_id>.json` only when you have verified and recorded permission and full coverage:

```json
{
  "video_id": "AbCdEfGhI12",
  "status": "complete",
  "language": "de",
  "text": "FULL PUBLISHER-PROVIDED TRANSCRIPT GOES HERE",
  "rights_approved": true,
  "acquisition_source": "publisher_provided",
  "completeness_evidence": "Publisher verified full transcript against video duration",
  "retrieved_at": "2026-11-22T12:00:00+00:00"
}
```

Completeness flags are attestation, not mathematical verification. Store full transcripts locally only when licensed and handle retention appropriately.

## Production activation (not yet performed)

After real-world verification and review, integrate metadata discovery into `run_ux_scoring.py` while ensuring `youtube` origin is preserved; pass **only** verified complete/approved transcripts to Ollama; apply source-specific policies; use `Article` and publication history for duplicate protection; update runner/HTML separately; add monitoring. Deploy using a dedicated branch, test, review PR, then explicitly activate n8n/runner. Existing scoring cache uses title/content fingerprint and does not yet record video ID independently. Use the canonical URL/ID as a stable dedup key.

## Security

Never store OAuth tokens in repository, logs or JSON report. Do not reuse an Ollama API token or API key. Never print request authorization headers. No machine-generated content is treated as authorized solely because it is publicly viewable.
