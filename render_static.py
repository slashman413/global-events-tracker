#!/usr/bin/env python3
"""
Render events_data.json into index.html as plain HTML, and refresh sitemap.xml.

The 3D globe needs JavaScript; this gives crawlers and no-JS visitors the same
events as linked headlines, places and per-continent counts. Runs after
fetch_events.py in the daily workflow. Standard library only.

Only the text between `<!-- ssr:NAME -->` and `<!-- /ssr:NAME -->` markers in
index.html is replaced; edit everything else in that file by hand.
"""

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

ROOT = Path(__file__).resolve().parent
PAGE_URL = "https://slashmantools.us/global-events-tracker/"
CONTINENT_ORDER = ["Africa", "Americas", "Asia", "Europe", "Middle East", "Oceania"]
MIN_EVENTS = 10  # below this the feeds are broken: keep yesterday's page


def fmt_date(dt: datetime) -> str:
    return f"{dt:%B} {dt.day}, {dt.year}"


def safe_url(event: dict) -> str:
    """Feed URLs are untrusted: allow http(s) article links, else search the title."""
    url = (event.get("url") or "").strip()
    try:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc:
            return url
    except ValueError:
        pass
    return "https://news.google.com/search?q=" + quote_plus(event["title"])


def render_event(event: dict) -> str:
    meta = [escape(event.get("location") or event["continent"]), escape(event.get("source") or "")]
    try:
        ts = datetime.fromisoformat(event["timestamp"])
        meta.append(f'<time datetime="{ts:%Y-%m-%d}">{fmt_date(ts)}</time>')
    except (KeyError, ValueError):
        pass
    return (
        f'      <li><a href="{escape(safe_url(event))}" target="_blank" rel="noopener">'
        f'{escape(event["title"])}</a>'
        f'<span class="ev-meta">{" · ".join(m for m in meta if m)}</span></li>'
    )


def render_events(events: list, updated: datetime) -> str:
    groups = defaultdict(list)
    for event in events:
        groups[event["continent"]].append(event)
    names = [c for c in CONTINENT_ORDER if c in groups] + sorted(set(groups) - set(CONTINENT_ORDER))

    def slug(name):
        return "events-" + escape(name.lower().replace(" ", "-"))

    out = [
        f'  <h2>World events list, updated <time datetime="{updated:%Y-%m-%d}">{fmt_date(updated)}</time></h2>',
        f'  <p>{len(events)} events from news feeds, grouped by region. Updated once a day.</p>',
        '  <ul class="ev-counts">',
    ]
    out += [f'    <li><a href="#{slug(n)}">{escape(n)}: {len(groups[n])}</a></li>' for n in names]
    out.append("  </ul>")
    for name in names:
        out += [f'  <section id="{slug(name)}">', f"    <h3>{escape(name)} ({len(groups[name])})</h3>", "    <ul>"]
        out += [render_event(e) for e in groups[name]]
        out += ["    </ul>", "  </section>"]
    return "\n" + "\n".join(out) + "\n"


def replace_block(html: str, name: str, content: str) -> str:
    start, end = f"<!-- ssr:{name} -->", f"<!-- /ssr:{name} -->"
    if html.count(start) != 1 or html.count(end) != 1:
        sys.exit(f"index.html must contain exactly one {start} ... {end} pair")
    head, rest = html.split(start)
    _, tail = rest.split(end)
    return head + start + content + end + tail


def main():
    data = json.loads((ROOT / "events_data.json").read_text(encoding="utf-8"))
    events = data["events"]
    if len(events) < MIN_EVENTS:
        sys.exit(f"Only {len(events)} events (minimum {MIN_EVENTS}); leaving index.html unchanged")
    updated = datetime.fromisoformat(data["updated"]).astimezone(timezone.utc)

    index = ROOT / "index.html"
    html = index.read_text(encoding="utf-8")
    html = replace_block(html, "updated", f"Updated: {fmt_date(updated)}")
    html = replace_block(html, "count", str(len(events)))
    html = replace_block(html, "events", render_events(events, updated))
    index.write_text(html, encoding="utf-8")

    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url>\n    <loc>{PAGE_URL}</loc>\n    <lastmod>{updated:%Y-%m-%d}</lastmod>\n  </url>\n"
        "</urlset>\n",
        encoding="utf-8",
    )
    print(f"Rendered {len(events)} events -> index.html, sitemap.xml")


if __name__ == "__main__":
    main()
