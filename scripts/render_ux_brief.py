from __future__ import annotations

import json
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

INPUT = Path("data/reports/ux_brief_generation_test.json")
OUTPUT = Path("data/reports/ux_daily_brief_preview.html")


def e(value):
    return escape(str(value or ""), quote=True)


def render(entries):
    date = datetime.now().strftime("%B %d, %Y")

    sections = []

    for number, item in enumerate(entries, 1):
        video = urlsplit(item["url"]).hostname in {
            "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
        }
        link_label = "Watch video →" if video else "Read original article →"
        sections.append(f"""
        <tr>
          <td style="padding:26px 30px;border-bottom:1px solid #e5e7eb">
            <div style="font-size:12px;color:#64748b;font-weight:bold">
              {number:02d} · {e(item["category"])} · {e(item["source"]).upper()}
            </div>
            <h2 style="font-size:21px;line-height:1.3;color:#111827;
                       margin:12px 0">
              {e(item["title"])}
            </h2>
            <p style="font-size:15px;line-height:1.7;color:#374151">
              {e(item["summary"])}
            </p>
            <p style="font-size:14px;line-height:1.6;color:#334155">
              <strong>UX Impact:</strong> {e(item["ux_impact"])}
            </p>
            <a href="{e(item["url"])}"
               style="color:#2563eb;text-decoration:none;
                      font-size:14px;font-weight:bold">
              {link_label}
            </a>
          </td>
        </tr>
        """)

    articles_html = "\n".join(sections)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>UX Daily Brief</title>
</head>
<body style="margin:0;padding:25px 10px;background:#f1f5f9;
             font-family:Arial,Helvetica,sans-serif">
<table role="presentation" cellpadding="0" cellspacing="0"
       style="width:100%;max-width:680px;margin:auto;
              background:white;border-collapse:collapse">
<tr>
<td style="background:#14213d;padding:36px 30px;color:white">
  <div style="font-size:12px;letter-spacing:2px;color:#93c5fd">
    UX INTELLIGENCE
  </div>
  <h1 style="font-size:32px;margin:12px 0 8px">UX Daily Brief</h1>
  <div style="font-size:14px;color:#cbd5e1">
    {e(date)} · {len(entries)} curated stories
  </div>
</td>
</tr>
{articles_html}
<tr>
<td style="padding:25px 30px;font-size:12px;color:#64748b;
           text-align:center;background:#f8fafc">
  UX Daily Brief · Internal pilot edition
</td>
</tr>
</table>
</body>
</html>"""


def main():
    report = json.loads(INPUT.read_text(encoding="utf-8"))
    entries = report["entries"]

    if not entries:
        raise SystemExit("STOP: No generated articles")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(entries), encoding="utf-8")

    print("===== UX HTML PREVIEW =====")
    print("Articles:", len(entries))
    print("Output:", OUTPUT.resolve())
    print("NO EMAILS SENT")
    print("NO PUBLICATIONS RECORDED")


if __name__ == "__main__":
    main()
