#!/usr/bin/env python3
"""Prepare a fresh UX Daily Brief; acknowledge send only after n8n SMTP succeeds.

Install in scripts/ and invoke from repo root. Pilot mode: single recipient is
hardcoded in n8n; this script never sends mail by itself.
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

from ux_daily_brief.article_identity import normalize_url
from ux_daily_brief.article_pipeline import extract_from_inbox
from ux_daily_brief.pilot_output import choose_shortlinks, render_with_shortlinks
from ux_daily_brief.youtube_daily import top_youtube_fallback
from ux_daily_brief.brief_pipeline import BriefPipelineResult, generate_brief
from ux_daily_brief.edition_additions import load_additions
from ux_daily_brief.models import Article
from ux_daily_brief.publication_history import (
    DEFAULT_DB_PATH, record_publication, recently_published_ids,
    recently_published_urls,
)
from render_ux_brief import render

STATE = ROOT / 'data/state/ux_pilot_runs'
REPORT = ROOT / 'data/reports'
TZ = ZoneInfo('Europe/Berlin')


def path_for(day):
    return STATE / f'{day}.json'


def save_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, path)


def load_json(name):
    return json.loads((REPORT / name).read_text(encoding='utf-8'))


def generate(day, preview=False):
    stamp = path_for(day)
    # Refuse to regenerate once prepared: prevents accidental double sends.
    if stamp.exists() and not preview:
        status = json.loads(stamp.read_text(encoding='utf-8')).get('status')
        raise SystemExit(f'STOP: edition {day} already {status}; manual reconciliation required')

    if not preview:
        for script in ('run_ux_scoring.py', 'run_ux_editorial_review.py', 'run_ux_selection.py'):
            # stdout to stderr, so SSH stdout stays machine-readable JSON.
            result = subprocess.run(
                ([sys.executable, str(ROOT / 'scripts' / script), '--max-new', '25', '--include-youtube', '--max-youtube-new', '5']
                 if script == 'run_ux_scoring.py' else
                 [sys.executable, str(ROOT / 'scripts' / script), '--pilot-broad']),
                cwd=ROOT, stdout=sys.stderr, stderr=sys.stderr, check=False,
            )
            if result.returncode != 0:
                raise SystemExit(f'STOP: {script} failed ({result.returncode})')

    selection = load_json('ux_daily_selection_dry_run.json')
    scoring = load_json('ux_scoring_incremental.json')
    rows = {row['article_id']: row for row in scoring['results']}
    originals = {a.article_id: a for a in extract_from_inbox(ROOT / 'data/inbox/newsletters')}

    used_ids = recently_published_ids(db_path=ROOT / DEFAULT_DB_PATH)
    used_urls = recently_published_urls(db_path=ROOT / DEFAULT_DB_PATH)
    additions = load_additions(
        ROOT / 'data/state/next_edition_additions.json', STATE,
        day=day, used_ids=used_ids, used_urls=used_urls,
    )
    reserved_ids = {a.article_id for a, _ in additions}
    reserved_urls = {normalize_url(a.url) for a, _ in additions}
    candidates = []
    for chosen in selection['selected']:
        key = chosen['article_id']
        row = rows[key]
        if key in used_ids or normalize_url(row['url']) in used_urls:
            continue
        # Low-scoring videos are links only; never force them into full articles.
        if row.get('origin') == 'youtube' and not row.get('qualified', False):
            continue
        if key in reserved_ids or normalize_url(row['url']) in reserved_urls:
            continue
        orig = originals.get(key)
        article = Article(
            source=row['source'], title=row['title'], url=row['url'],
            excerpt=row.get('excerpt') or '', origin=row['origin'],
            review_status=orig.review_status if orig else row.get('review_status', 'candidate'),
        )
        if article.article_id != key:
            raise SystemExit(f'STOP: article identity mismatch: {key}')
        candidates.append((article, chosen.get('editorial_classification', 'weak')))

    slots = 8 - len(additions)
    output = (
        generate_brief(candidates, max_articles=slots, min_articles=1)
        if slots else BriefPipelineResult()
    )
    featured = [entry for _, entry in additions] + output.entries
    candidates = [(a, e.editorial_classification) for a, e in additions] + candidates
    # Even empty editions are valid during pilot, but record the actual result.
    entries = [asdict(entry) for entry in featured]
    # Reserve the two highest-scored non-qualified videos in Worth Exploring.
    # This never adds them as full articles and avoids publication duplicates.
    fallback_videos = top_youtube_fallback(
        scoring['results'],
        blocked_ids=used_ids | reserved_ids | {e.article_id for e in featured},
        blocked_urls=used_urls | reserved_urls | {normalize_url(e.url) for e in featured},
        max_links=2,
    )
    candidates = [(a, 'weak') for a in fallback_videos] + candidates
    shortlinks = choose_shortlinks(candidates, featured, max_links=7, max_total=15)
    # Short link summaries are generated during scoring from source evidence.
    # Legacy cached rows can use a sufficiently informative original excerpt.
    scored_by_id = {row['article_id']: row for row in scoring['results']}
    link_summaries = {}
    for article in shortlinks:
        row = scored_by_id.get(article.article_id, {})
        synopsis = ' '.join(str(row.get('link_summary') or '').split())
        if not 150 <= len(synopsis) <= 200:
            excerpt = ' '.join(str(row.get('excerpt') or article.excerpt or '').split())
            if len(excerpt) >= 150:
                synopsis = excerpt[:200].rsplit(' ', 1)[0].rstrip(' ,;:-')
            else:
                synopsis = ''
        if 150 <= len(synopsis) <= 200:
            link_summaries[article.article_id] = synopsis
    html = render_with_shortlinks(render(entries), shortlinks, summaries=link_summaries)
    html_path = REPORT / (f'UX_Daily_Brief_PREVIEW_{day}.html' if preview else f'UX_Daily_Brief_{day}.html')
    html_path.write_text(html, encoding='utf-8')
    published_ids = {e.article_id for e in featured} | {a.article_id for a in shortlinks}
    manifest = {
        'date': day, 'status': 'preview' if preview else 'prepared', 'html_report': str(html_path.resolve()),
        'article_count': len(entries) + len(shortlinks),
        'featured_count': len(entries), 'shortlink_count': len(shortlinks),
        'quality_status': ('complete' if len(entries) + len(shortlinks) >= 10 else 'partial' if entries or shortlinks else 'empty'),
        'featured_quality_status': 'complete' if entries else 'empty',
        'rejections': output.rejected,
        'articles': [
            {'article_id': a.article_id, 'source': a.source,
             'title': a.title, 'url': a.url, 'excerpt': a.excerpt}
            for a, _ in candidates if a.article_id in published_ids
        ],
    }
    if not preview:
        save_atomic(stamp, manifest)
    # Only JSON on stdout for n8n Parse Run Result.
    print(json.dumps({k: manifest[k] for k in (
        'date', 'status', 'html_report', 'article_count', 'quality_status',
        'featured_count', 'shortlink_count'
    )}, ensure_ascii=False))


def acknowledge(day):
    stamp = path_for(day)
    if not stamp.exists():
        raise SystemExit('STOP: no prepared edition')
    obj = json.loads(stamp.read_text(encoding='utf-8'))
    if obj.get('status') == 'sent':
        print(json.dumps({'status': 'already_acknowledged', 'date': day}))
        return
    if obj.get('status') != 'prepared':
        raise SystemExit('STOP: edition not prepared')
    for article in obj['articles']:
        record_publication(
            article_id=article['article_id'], source=article['source'],
            title=article['title'], url=article['url'], excerpt=article['excerpt'],
            edition_date=day, db_path=ROOT / DEFAULT_DB_PATH,
        )
    obj['status'] = 'sent'
    save_atomic(stamp, obj)
    print(json.dumps({'status': 'sent', 'date': day, 'recorded': len(obj['articles'])}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('action', choices=('generate', 'ack', 'preview'))
    ap.add_argument('--date', help='Europe/Berlin date YYYY-MM-DD; for n8n acknowledgment')
    args = ap.parse_args()
    day = args.date or datetime.now(TZ).date().isoformat()
    datetime.strptime(day, '%Y-%m-%d')
    os.chdir(ROOT)
    if args.action in ('generate', 'preview'):
        generate(day, preview=(args.action == 'preview'))
    else:
        acknowledge(day)


if __name__ == '__main__':
    main()
