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
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

ROOT = Path(__file__).resolve().parent
PAGE_URL = "https://slashmantools.us/global-events-tracker/"
CONTINENT_ORDER = ["Africa", "Americas", "Asia", "Europe", "Middle East", "Oceania"]
LATEST = 10  # stories in the "Latest" section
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


def when(event: dict) -> datetime:
    """Publication time; events without a usable one sort last."""
    try:
        ts = datetime.fromisoformat(event["timestamp"])
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    except (KeyError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)


def slug(name: str) -> str:
    return "events-" + escape(name.lower().replace(" ", "-"))


def counts(counter: Counter) -> str:
    return ", ".join(f"{escape(name)} ({n})" for name, n in counter.most_common())


def group_by_region(events: list) -> dict:
    groups = defaultdict(list)
    for event in events:
        groups[event["continent"]].append(event)
    names = [c for c in CONTINENT_ORDER if c in groups] + sorted(set(groups) - set(CONTINENT_ORDER))
    return {n: sorted(groups[n], key=when, reverse=True) for n in names}


def build_faq(events: list, groups: dict, updated: datetime) -> list:
    """(question, plain-text answer) pairs. Every figure comes from events_data.json."""
    newest = max(events, key=when)
    recent = sum(when(e) >= updated - timedelta(hours=48) for e in events)
    sources = Counter(e["source"] for e in events)
    return [
        ("What is the Global Event Tracker?",
         "It is a free page that collects world news headlines from public RSS feeds once a day, places each one "
         f"on a 3D globe and lists it by region with a link to the publisher. The {fmt_date(updated)} update has "
         f"{len(events)} headlines from {len(sources)} feeds across {len(groups)} regions."),
        ("How often is the tracker updated?",
         f"Once a day, by a scheduled job. The last update ran on {fmt_date(updated)} at {updated:%H:%M} UTC. "
         f"The newest story in it was published on {fmt_date(when(newest))}, and {recent} of {len(events)} stories "
         "were published in the 48 hours before the update."),
        ("Is this a real-time or live event map?",
         "No. It is a daily snapshot of news headlines, so a story that breaks after the update appears the next "
         "day at the earliest. For breaking news, go to the publishers directly."),
        ("How are events chosen and placed on the map?",
         "A script reads each region's feeds, keeps stories that mention that region, and picks up to 10. Stories "
         "from the past 7 days come first, ordered by a severity label and then by date. The map position is a "
         "city named in the story, or a country if no city is named, looked up in OpenStreetMap. If neither is "
         "found, the marker sits near the centre of the region."),
        ("How reliable are the topic and severity labels?",
         "Treat them as rough. Simple keyword rules set both, with no human review, so a sports report that "
         "mentions an attack can be labelled high severity. Read the linked article before relying on a label."),
        ("Is the tracker free, and can I use the data?",
         "It is free and needs no account. The current list is available as a JSON file, events_data.json, on this "
         "site. The headlines and articles belong to their publishers."),
    ]


def render_events(events: list, updated: datetime) -> str:
    groups = group_by_region(events)
    since = updated - timedelta(hours=48)
    stamp = f'<time datetime="{updated:%Y-%m-%dT%H:%MZ}">{fmt_date(updated)}</time>'
    latest = sorted(events, key=when, reverse=True)[:LATEST]

    out = [
        f"  <h2>World events list, updated {stamp}</h2>",
        f"  <p>{len(events)} events from news feeds, grouped by region. Updated once a day.</p>",
        '  <ul class="ev-counts">',
        '    <li><a href="#latest">Latest</a></li>',
    ]
    out += [f'    <li><a href="#{slug(n)}">{escape(n)}: {len(g)}</a></li>' for n, g in groups.items()]
    out += [
        '    <li><a href="#sources">Sources</a></li>',
        '    <li><a href="#faq">FAQ</a></li>',
        "  </ul>",
        '  <section id="latest">',
        "    <h2>Latest world events</h2>",
        f"    <p>The {len(latest)} most recently published stories in this update, across all regions.</p>",
        "    <ul>",
    ]
    out += [render_event(e) for e in latest]
    out += [
        "    </ul>",
        "  </section>",
        '  <section id="summary">',
        f"    <h2>What the {fmt_date(updated)} update covers</h2>",
        '    <div class="ev-table-wrap"><table class="ev-table">',
        "      <thead><tr><th>Region</th><th>Stories</th><th>Published in the last 48 hours</th><th>Newest story</th></tr></thead>",
        "      <tbody>",
    ]
    for name, group in groups.items():
        out.append(
            f'      <tr><td><a href="#{slug(name)}">{escape(name)}</a></td><td>{len(group)}</td>'
            f"<td>{sum(when(e) >= since for e in group)}</td><td>{fmt_date(when(group[0]))}</td></tr>"
        )
    out += ["      </tbody>", "    </table></div>"]
    out.append(f'    <p>Topics, set by keyword rules: {counts(Counter(e["category"] for e in events))}.</p>')
    places = Counter(e["location"] for e in events if e.get("location") and e["location"] != e["continent"])
    top_places = Counter({p: n for p, n in places.items() if n > 1})
    if top_places:
        out.append(f"    <p>Places named in more than one story: {counts(top_places)}.</p>")
    out.append("  </section>")

    out += ['  <section id="regions">', "    <h2>World events by region</h2>"]
    for name, group in groups.items():
        out += [f'  <section id="{slug(name)}">', f"    <h3>{escape(name)} ({len(group)})</h3>", "    <ul>"]
        out += [render_event(e) for e in group]
        out += ["    </ul>", "  </section>"]
    out.append("  </section>")

    out += [
        '  <section id="sources">',
        "    <h2>Where the events come from</h2>",
        f'    <p>Feeds in this update, with the number of stories from each: {counts(Counter(e["source"] for e in events))}.</p>',
        "    <p>This page tracks news headlines. For researched or sensor-based event data, use a specialist source:</p>",
        '    <ul class="ev-notes">',
        '      <li><a href="https://acleddata.com/" target="_blank" rel="noopener">ACLED</a>: political violence and protest</li>',
        '      <li><a href="https://www.cfr.org/global-conflict-tracker" target="_blank" rel="noopener">CFR Global Conflict Tracker</a>: background on ongoing conflicts</li>',
        '      <li><a href="https://eonet.gsfc.nasa.gov/" target="_blank" rel="noopener">NASA EONET</a>: natural events</li>',
        '      <li><a href="https://rsoe-edis.org/eventMap" target="_blank" rel="noopener">RSOE EDIS</a>: emergencies and disasters</li>',
        '      <li><a href="https://gdeltproject.org/" target="_blank" rel="noopener">GDELT</a>: a large database of events found in world news</li>',
        "    </ul>",
        "  </section>",
        '  <section id="faq">',
        "    <h2>Questions about the tracker</h2>",
    ]
    for question, answer in build_faq(events, groups, updated):
        text = escape(answer).replace("events_data.json", '<a href="events_data.json">events_data.json</a>')
        out += [f'    <h3 class="ev-q">{escape(question)}</h3>', f"    <p>{text}</p>"]
    out.append("  </section>")
    return "\n" + "\n".join(out) + "\n"


def render_jsonld(events: list, updated: datetime) -> str:
    graph = [
        {
            "@type": "WebPage",
            "@id": PAGE_URL,
            "url": PAGE_URL,
            "name": "Global Event Tracker: World Events Today on a 3D Globe",
            "inLanguage": "en",
            "dateModified": updated.isoformat(timespec="seconds"),
        },
        {
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                for q, a in build_faq(events, group_by_region(events), updated)
            ],
        },
    ]
    # "<" is escaped so feed text can never close the script element
    body = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{body}</script>'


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
    html = replace_block(html, "jsonld", render_jsonld(events, updated))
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
