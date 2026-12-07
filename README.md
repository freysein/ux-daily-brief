# UX Daily Brief

Automated UX intelligence newsletter for internal UX specialists.

## Editorial scope

- Language: English
- Schedule: Monday to Friday
- Target: 6–9 articles per edition
- Article format: 70–100 words including UX Impact
- Editorial approval: Automated quality checks
- Empty editions: Status email is sent even with zero relevant articles

## Sources

- RSS/Atom feeds
- Subscribed email newsletters
- YouTube channels (full transcripts required for analysis)

## Technology

- Python
- Ollama (local inference)
- DuckDB
- Jinja2
- n8n orchestration

## Development status

Python collectors, editorial selection, local Ollama scoring and brief generation
are implemented, with pilot orchestration scripts and automated tests.

## YouTube transcripts

Install dependencies with `python -m pip install -r requirements.txt`.
Direct YouTube video links in supported newsletters are detected automatically.
Configured `youtube_rss` channels are collected only when scoring is invoked with
`--include-youtube`; pending channels remain disabled. Normal RSS collection does
not enable YouTube feeds. Different URL forms are deduplicated by video ID.

YouTube scoring, editorial review and summaries require the complete available
caption track. The adapter uses
[youtube-transcript-api](https://github.com/jdepoix/youtube-transcript-api)
with English and German language preferences and accepts manual or automatic
captions. No translation, audio download, proxy rotation or description fallback
is used. Captions may be inaccurate or unavailable; blocked, disabled, empty or
very short transcripts fail closed. Provider exceptions expose only a safe code.

The entire caption text is submitted to local Ollama with a 32768-token context.
Transcripts exceeding a conservative 24000 UTF-8 byte budget are rejected rather
than truncated. This limit reserves room for prompts and output even with
byte-level tokenization. Long videos require a future chunking implementation.
Raw transcripts are not saved, and video scores bypass the description cache.

Run the deterministic offline integration preview with:

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q -s tests/test_youtube_dry_run.py
```

It uses synthetic captions and simulated Ollama responses, exercises discovery,
scoring, editorial review and brief generation, and verifies that publication
history and file writes are not called. It does not verify live YouTube access
or the quality of actual model output.

For a live, isolated preview of a specific video:

```sh
.venv/bin/python scripts/run_youtube_dry_run.py --url 'https://www.youtube.com/watch?v=VIDEO_ID' --title 'Video title'
```

This fetches captions and calls local Ollama, printing a JSON preview to stdout.
It never invokes email delivery, scoring caches, pilot state or publication
history. The preview does not invoke the production pilot runner or its send acknowledgment.

## Reviewed additions for the next edition

The pilot runner also reads `data/state/next_edition_additions.json` when present.
These are previously reviewed, validated entries reserved ahead of the automatic
selection, within the existing limit of eight featured entries. An optional
`not_before` date controls the first eligible edition. No additional scoring or
transcript retrieval is needed for this approved snapshot.

A prepared or sent manifest reserves/consumes the item permanently, including
after the seven-day history window. Existing URL/ID duplicate checks still apply.
The original send acknowledgment records these articles only after SMTP succeeds.
Preview mode renders the additions without preparing an edition or acknowledging
delivery. Reservations and HTML previews are local runtime data, excluded from
Git; they must be available alongside the runner used by the active n8n workflow.

## Data and copyright

No paywall bypassing. Source-specific processing restrictions apply.
Raw newsletter contents, credentials, transcripts, reports and local
databases must not be committed to Git.
