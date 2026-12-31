"""Site checks for beachmonkey.ai (the repo has no test suite).

Usage:  python tools/check_site.py [--no-browser]

Static checks
  * every internal href/src/srcset (and CSS url()) resolves to a file in the repo,
    including #fragments (must match an id on the target page; an old /field-notes/#<slug>
    link is redirected to /field-notes/<slug>/ and must match a slider data-entry)
  * Field Notes slider (on /field-notes/ and every /field-notes/<slug>/) is the About career
    component: ol.timeline > li > a.tl-btn (a real link to the note page) with a <b> label and a
    .tl-pop preview, the career CSS rules verbatim and the career interaction script; the page's own
    entry is the active one (/field-notes/ = newest); no scrollIntoView / window.scrollTo
  * /field-notes/ carries the #slug redirect; no page links to /field-notes/#<slug> any more
  * /explore/ is allowed without a local file: the live Explore app is served from its
    own repository at that path
  * no demo traces ("Demo", demo-tag/toast, mockup, placeholder, noindex outside 404.html)
  * no "BeachMonkey.AI", no .ttf references
  * required metadata on every page
  * home: no offer line under the hero tagline, no quote, no About line/pill; three even pillar cards
    (one paragraph, exactly one proof link each); the Field Notes sidebar lists five written notes, Starship Fleet
    Tracker first; the What I do narrative is first person
  * feed.xml and sitemap.xml parse and contain only absolute https://beachmonkey.ai URLs
  * every slider entry has its article page, OG image, feed item and sitemap entry; feed and sitemap follow the
    slider order
  * two groups: the dated timeline (newest first, /field-notes/ opens on Starship Fleet Tracker), then the heading
    "More stories coming soon" and the undated entries; Newer/Older only within the dated timeline, Previous/Next
    only within the undated group
  * content review round 1: the Field Notes intro (and index/RSS descriptions); coming-soon pages show one
    first-person teaser and a single Coming soon marker at the top; seven rewritten journey subtitles everywhere;
    the two Durable Resilience health articles (Strong, Period and Progress, Not Peaks) are absent: no pages,
    share images, photo, links, feed or sitemap items, and their URLs return the 404 page
  * content review round 2: exact SEO title/description (and og:title/og:description) on home, /field-notes/ and
    every note page, titles ending in "· Beach Monkey" within 60 characters, descriptions within 160; RSS items keep
    the notes' own descriptions; switching notes in place applies the same metadata; Ruin is marked as rebuilt
Browser checks (headless Microsoft Edge via Playwright, served over a local HTTP server)
  * console errors, failed requests (excluding /explore/), horizontal overflow at 1280 and 390
  * Field Notes: click (1280), tap (390, touch) and Enter switch notes in place: three selections swap the
    article, slider state and metadata without a reload (one history entry each, none for the current
    note), the slider box keeps its scroll, the page settles with the Field Notes header at the top; the
    article's Older link does the same and moves the slider box only if the note is outside it; Back and
    Forward (to the index too) swap in place; rapid clicks: the latest wins; modified/middle/target/external
    clicks are left alone; an unexpected response falls back to a normal load; without JS the links are
    plain links; deep links and the /field-notes/#<slug> redirect (Back skips it) land with the header at
    the top, other #anchors are respected, /field-notes/ (direct or from the main nav) stays at the top;
    hover and keyboard focus open the preview as a fixed card floating right of the entry (outside the
    rail's clip), inside the viewport for the first and last entries, without moving the slider items;
    Escape/mouseleave close it; no pop-up on phone; vertical timeline on phone
  * Field Notes on phone/tablet (accordion, up to 900px): the timeline flows with the page (no inner scrolling); a
    tap, Enter, the Older link, Back/Forward and deep links open the note inline under its own entry (one #fn-main,
    no duplicate ids, aria-expanded on that entry only) with the entry near the top; tapping the open entry closes
    and reopens it; focus inside the article or the pointer leaving keep it open; resizing to two columns and back
    keeps the current note
  * preview cards: the subtitle and a short description from the note's own summary (no title repeat, no placeholder)
  * one hero size: the hero box, padding and eyebrow/title positions are identical on every hero page and width
  * contact footer: 44px top/bottom padding (30px phone), tight inner gaps, copyright last
  * demo copy (/demo/: every link relative with explicit index.html): after switching notes, Older,
    Back and Forward every link and asset resolves as on a fresh load of the new URL; no asset is requested
    outside /demo/assets/ and no image source resolves outside it at the moment the address changes (Edge,
    plus WebKit when Playwright's WebKit is installed)
  * every custom scroll area (overflow auto/scroll) has the thin teal scrollbar with the purple track
    line (webkit gradient + Firefox purple track); the painted slider scrollbar shows both
  * page-start spacing from 320 to 1440px: 28px (desktop) / 20px (<=600px) from the hero, or the nav
    on article pages and 404, to the first content; home content left edge matches the other pages;
    desktop home sidebar card starts level with the main column; home pillar cards are equal height
    in a row with the proof link at the bottom
  * hero pages (home, Field Notes, a note page, About): last hero text line to the first content is 48-64px
    desktop / 36-48px phone (home, without the offer line in the same hero box: up to 80px more), and the hero
    text starts below the navigation
"""
import functools
import html
import http.server
import posixpath
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://beachmonkey.ai"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
DEEPR_POP = ("Ask one AI model a hard question and you get one confident answer. I built DeepR to compare models and "
             "test ways of combining several AI models' answers.")
EXTERNAL_PATHS = ("/explore/",)  # served by another repo on the same domain

# the undated entries sit below the dated timeline under this heading (a list item that is not an entry)
GROUP_LABEL = "More stories coming soon"
GROUP_LI = f'<li class="fn-group"><h3 class="fn-group-label" id="fn-more">{GROUP_LABEL}</h3></li>'
# the journey subtitles rewritten in the first content review: slug -> (title, old subtitle, new subtitle)
NEW_SUBTITLES = {
    "deepseek-moment": ("The Reasoning Spark", "The DeepSeek moment", "The Reasoning Model That Got Me Building Again"),
    "dramatic-pause": ("What My 12-Year-Old Self Knew", "The dramatic pause", "Back to Science, Math and Technology"),
    "first-flock": ("My First Flock", "Back from treatment: the first flock", "Starting a Flock of AI Agents"),
    "personal-context-repo": ("The Day My Agents' Memory Became Mine", "The sentinel event: personal context repo",
                              "Putting What My Agents Knew in One Place"),
    "grok-bot-switch": ("Firing Myself as Sysadmin", "The switch to Grok Bot", "Moving My Agents to Grok Bot"),
    "human-in-the-loop": ("Meet Me Where I'm At", "Human in the loop: agents meet him where he's at",
                          "Bringing Agent Work Into the Tools I Already Use"),
    "private-network": ("A Private Core and a Dumb Edge", "Private network architecture",
                        "Keeping My Agents on a Private Network"),
}
# the two Durable Resilience health articles, removed in the first content review (health, not tech)
REMOVED_SLUGS = ("strong-period", "progress-not-peaks")
REMOVED_PATHS = ("field-notes/strong-period", "field-notes/progress-not-peaks", "assets/og/strong-period.jpg",
                 "assets/og/progress-not-peaks.jpg", "assets/strong.jpg")
REMOVED_PATTERNS = ("strong-period", "progress-not-peaks", "Strong, Period", "Progress, Not Peaks", "strong.jpg",
                    "Durable Resilience", "durableresilience", "Starting Strength Training")
# content review round 2: search/share metadata (<title> = og:title, meta description = og:description) for home,
# /field-notes/ and every note page; titles end in "· Beach Monkey" (no "· Field Notes"), at most 60 characters;
# descriptions at most 160. Visible titles, subtitles, preview cards and RSS items keep their own copy.
SEO = {
    "/": ("Practical AI for Small Businesses — Odin · Beach Monkey",
          "I test new AI tools, explain what works, and build AI agents for small businesses. Read what I've learned "
          "from my own builds."),
    "/field-notes/": ("Field Notes by Odin Anderson · Beach Monkey",
                      "A timeline of what I've built, what it taught me, and how those lessons apply to a small "
                      "business."),
    "starship-fleet-tracker": ("Starship Fleet Tracker · Beach Monkey",
                               "I built a tracker that shows where every Starship and booster stands. Here's how its "
                               "agents check new events before plotting them."),
    "wodin": ("WODin: A Workout App With No Server · Beach Monkey",
              "WODin sends a workout inside a link, works offline on a phone, and sends logged results back to my AI "
              "coach."),
    "galactic-colonization-simulator": ("Galactic Colonization Simulator · Beach Monkey",
                                        "A dashboard that began as an AI chat about extraterrestrial life. Test "
                                        "whether self-copying probes could fill the galaxy."),
    "flock-to-your-business": ("From My Flock to Your Business · Beach Monkey",
                               "How the agent patterns I built for myself became individual training and work with "
                               "small businesses. Coming soon."),
    "spreading-the-bug": ("Spreading the Bug · Beach Monkey",
                          "How I got friends started with AI agents on OpenClaw, then moved them to Grok Bot, and what "
                          "it changed for them. Coming soon."),
    "teaching-agents-to-talk": ("Connecting AI Agents to Other Systems · Beach Monkey",
                                "Why I built my own servers to connect AI agents to other services and to each other. "
                                "Coming soon."),
    "builders-build-directors-direct": ("Builders Build, Directors Direct · Beach Monkey",
                                        "How my development director agent, Forge, plans and coordinates work and "
                                        "hands the coding to other agents. Coming soon."),
    "ai-coaching-team": ("My AI Coaching Team · Beach Monkey",
                         "How one AI agent writes and reviews my daily training while another helps with nutrition, "
                         "and both update my dashboards."),
    "private-network": ("A Private Core and a Dumb Edge · Beach Monkey",
                        "How I keep my agents on a private network and put only published code on the public server. "
                        "Coming soon."),
    "human-in-the-loop": ("Meet Me Where I'm At · Beach Monkey",
                          "How I keep a person involved by bringing my AI agents' work into the tools I already use. "
                          "Coming soon."),
    "grok-bot-switch": ("Firing Myself as Sysadmin · Beach Monkey",
                        "How moving my AI agents to Grok Bot in 2026 kept the same flock running with far less time "
                        "spent maintaining it."),
    "personal-context-repo": ("The Day My Agents' Memory Became Mine · Beach Monkey",
                              "How moving servers led me to put everything my agents knew about me into one record I "
                              "own. Coming soon."),
    "vrp-offer-modeler": ("VRP Offer Modeler · Beach Monkey",
                          "A browser tool for comparing retirement offers, staying in your job, or being laid off. I "
                          "built it for my own retirement decision."),
    "spacecraft-flight-simulator": ("Spacecraft Flight Simulator · Beach Monkey",
                                    "Project Hail Mary inspired this spacecraft simulator, built from an AI chat. Pick "
                                    "a destination and an engine to see how the trip goes."),
    "ruin": ("Ruin: The Dark Chronicler · Beach Monkey",
             "Ruin is a chatbot I started during Dry January. Give it a story and it retells that story as a dark, "
             "dramatic tale."),
    "deepr": ("DeepR: Make the Models Argue · Beach Monkey",
              "DeepR asks several AI models the same question and compares their answers through a council, a "
              "sequence of roles, or a debate."),
    "first-flock": ("My First Flock of AI Agents · Beach Monkey",
                    "How I started with ClawdBot, now OpenClaw, in January 2026 and built the flock of AI agents I "
                    "still run. Coming soon."),
    "kitchen-dashboard": ("Kitchen Dashboard · Beach Monkey",
                          "The AI-powered family calendar dashboard I set up on a Kindle Fire tablet in the kitchen. "
                          "Coming soon."),
    "deepseek-moment": ("The Reasoning Spark · Beach Monkey",
                        "How DeepSeek R1's arrival in January 2025 got me building again, starting with my own "
                        "chatbot. Coming soon."),
    "dramatic-pause": ("What My 12-Year-Old Self Knew · Beach Monkey",
                       "How I returned to science, math and technology during cancer treatment in 2024 and recovery "
                       "in 2025. Coming soon."),
}
THIRD_PERSON =r"(?i)\b(?:he|his|him|himself)\b|\bOdin\b"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


def when_key(when):
    """The last date a label names ("May 5, 2026", "Late June – July 2026"), as (year, month, day); 0 if missing."""
    last = re.split(r"\s+[–-]\s+", when or "")[-1].lower()
    year = re.search(r"\b(\d{4})\b", last)
    month = next((i + 1 for i, m in enumerate(MONTHS) if m in last), 0)
    day = re.search(r"\b(\d{1,2}),", last)
    return (int(year.group(1)) if year else 0, month, int(day.group(1)) if day else 0)

results = []  # (group, name, ok, detail)


def check(group, name, ok, detail=""):
    results.append((group, name, bool(ok), detail))


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.refs, self.meta, self.links = set(), [], {}, []
        self.title, self._in_title, self.main_id, self.skip = "", False, None, False
        self.entries = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "li" and "data-entry" in a:
            self.entries.add(a["data-entry"])
        for k in ("href", "src"):
            if k in a and a[k] is not None:
                self.refs.append((tag, a[k]))
        if "srcset" in a:
            for part in a["srcset"].split(","):
                self.refs.append((tag, part.strip().split()[0]))
        if tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
        if tag == "link":
            self.links.append(a)
        if tag == "title":
            self._in_title = True
        if tag == "main":
            self.main_id = a.get("id")
        if tag == "a" and a.get("class") == "skip" and a.get("href") == "#main":
            self.skip = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def url_for(path):
    rel = path.relative_to(ROOT).as_posix()
    if rel == "index.html":
        return "/"
    if rel.endswith("/index.html"):
        return "/" + rel[: -len("index.html")]
    return "/" + rel


def resolve(base_url, ref):
    """Return (local Path or None, fragment, normalized url path) for an internal ref."""
    if re.match(r"^(mailto:|tel:|data:|javascript:)", ref):
        return None
    sp = urlsplit(ref)
    if sp.scheme in ("http", "https"):
        if sp.netloc != "beachmonkey.ai":
            return None
        path = sp.path or "/"
    elif ref.startswith("#"):
        path = base_url
    elif ref.startswith("/"):
        path = sp.path
    else:  # relative
        base_dir = base_url if base_url.endswith("/") else base_url.rsplit("/", 1)[0] + "/"
        path = str(Path(base_dir + sp.path).as_posix())
    path = unquote(path)
    local = ROOT / path.lstrip("/")
    if path.endswith("/"):
        local = local / "index.html"
    return local, sp.fragment, path


def main():
    html_files = sorted(p for p in ROOT.rglob("*.html") if ".git" not in p.parts and "tools" not in p.parts)
    pages = {}
    for f in html_files:
        p = Page()
        p.feed(f.read_text(encoding="utf-8"))
        pages[f] = p

    fn_entries = pages[ROOT / "field-notes" / "index.html"].entries

    # ---------------- links and assets
    bad, n_refs = [], 0
    for f, p in pages.items():
        base = url_for(f)
        refs = list(p.refs)
        text = f.read_text(encoding="utf-8")
        refs += [("css", u) for u in re.findall(r'url\("?([^")]+)"?\)', text)]
        for tag, ref in refs:
            r = resolve(base, ref)
            if r is None:
                continue
            local, frag, path = r
            if any(path.startswith(x) for x in EXTERNAL_PATHS):
                continue
            # absolute beachmonkey.ai URLs to other repos (/deepr/, /ruin/) are external
            if ref.startswith("http") and not local.exists() and path.split("/")[1] in ("deepr", "ruin"):
                continue
            n_refs += 1
            if not local.exists():
                bad.append(f"{base}: {ref} -> missing {local.relative_to(ROOT)}")
                continue
            if frag:
                target = pages.get(local)
                ok = target is not None and frag in target.ids
                if not ok and local == ROOT / "field-notes" / "index.html" and frag in fn_entries:
                    ok = True  # JS deep link on the slider
                if not ok:
                    bad.append(f"{base}: {ref} -> no #{frag}")
    check("links", f"internal links/assets resolve ({n_refs} refs in {len(pages)} pages)", not bad, "\n".join(bad))

    # ---------------- traces
    for f in html_files:
        rel = f.relative_to(ROOT).as_posix()
        t = f.read_text(encoding="utf-8")
        probs = []
        for pat in (r"\bDemo\b", r"demo-tag", r"demo-toast", r"Demo A3", r"(?i)mockup", r"(?i)mockbar|mocktag",
                    r"(?i)placeholder", r"BeachMonkey\.AI", r"(?i)\.ttf\b", r"(?i)lorem"):
            if re.search(pat, t):
                probs.append(pat)
        if rel != "404.html" and re.search(r"(?i)noindex", t):
            probs.append("noindex")
        if rel == "404.html" and not re.search(r'<meta name="robots" content="noindex">', t):
            probs.append("404 missing noindex")
        bad_mail = [m for m in re.findall(r"[\w.]+@[\w.]+", t) if m.lower() == "odin@beachmonkey.ai" and m != "Odin@BeachMonkey.ai"]
        if bad_mail:
            probs.append(f"email spelling {set(bad_mail)}")
        check("traces", rel, not probs, ", ".join(probs))

    # ---------------- metadata
    for f, p in pages.items():
        rel = f.relative_to(ROOT).as_posix()
        url = SITE + url_for(f)
        miss = []
        if not p.title.strip():
            miss.append("title")
        for k in ("description", "theme-color", "og:type", "og:url", "og:title", "og:description",
                  "og:image", "og:image:alt", "twitter:card", "twitter:image"):
            if not p.meta.get(k):
                miss.append(k)
        if p.meta.get("twitter:card") != "summary_large_image":
            miss.append("twitter:card=summary_large_image")
        canon = [l.get("href") for l in p.links if l.get("rel") == "canonical"]
        if canon != [url]:
            miss.append(f"canonical {canon} != {url}")
        if p.meta.get("og:url") != url:
            miss.append("og:url mismatch")
        for k in ("og:image", "twitter:image"):
            v = p.meta.get(k, "")
            if not v.startswith(SITE + "/") or not (ROOT / urlsplit(v).path.lstrip("/")).exists():
                miss.append(f"{k} not an existing absolute URL")
        hrefs = {(l.get("rel"), l.get("href")) for l in p.links}
        for need in (("icon", "/assets/favicon.svg"), ("icon", "/assets/favicon-32.png"),
                     ("apple-touch-icon", "/assets/apple-touch-icon.png")):
            if need not in hrefs:
                miss.append(f"icon {need[1]}")
        if not any(l.get("rel") == "alternate" and l.get("type") == "application/rss+xml"
                   and l.get("href") in ("/feed.xml", SITE + "/feed.xml") for l in p.links):
            miss.append("RSS alternate")
        if not p.skip:
            miss.append("skip link")
        if p.main_id != "main":
            miss.append('<main id="main">')
        text = f.read_text(encoding="utf-8")
        if ":focus-visible{outline:2px solid var(--teal);outline-offset:3px;border-radius:4px}" not in text:
            miss.append("teal focus outline")
        if not re.search(r"(?m)^\.skip\{", text):
            miss.append("skip CSS")
        check("metadata", rel, not miss, ", ".join(miss))

    # ---------------- SEO metadata (content review round 2): home, /field-notes/ and every note page
    seo_bad = []
    for key, (want_t, want_d) in SEO.items():
        f = ROOT / ("index.html" if key == "/" else "field-notes/index.html" if key == "/field-notes/"
                    else f"field-notes/{key}/index.html")
        if not f.exists():
            seo_bad.append(f"{key}: no page"); continue
        p = pages[f]
        if len(want_t) > 60 or not want_t.endswith(" · Beach Monkey") or "· Field Notes" in want_t:
            seo_bad.append(f"{key}: expected title {want_t!r} breaks the rules ({len(want_t)} characters)")
        if len(want_d) > 160:
            seo_bad.append(f"{key}: expected description is {len(want_d)} characters")
        got = (p.title, p.meta.get("description"), p.meta.get("og:title"), p.meta.get("og:description"))
        if got != (want_t, want_d, want_t, want_d):
            seo_bad.append(f"{key}: title/description/og:title/og:description {got}")
        if len(p.title) > 60 or len(p.meta.get("description", "")) > 160:
            seo_bad.append(f"{key}: title {len(p.title)} / description {len(p.meta.get('description', ''))} characters")
        for k in ("twitter:title", "twitter:description"):
            if k in p.meta and p.meta[k] != (want_t if k.endswith("title") else want_d):
                seo_bad.append(f"{key}: {k} {p.meta[k]!r}")
    fn_slugs = {d.parent.name for d in (ROOT / "field-notes").glob("*/index.html")}
    if fn_slugs != set(SEO) - {"/", "/field-notes/"}:
        seo_bad.append(f"note pages {sorted(fn_slugs ^ (set(SEO) - {'/', '/field-notes/'}))} without/with extra SEO entries")
    check("metadata", f"SEO metadata on {len(SEO)} pages (home, /field-notes/, {len(SEO) - 2} notes): exact title, "
          "description, og:title, og:description; titles end in \"· Beach Monkey\" (<=60), descriptions <=160",
          not seo_bad, "\n".join(seo_bad))
    # the visible copy stays: RSS item descriptions are the notes' own summaries, not the SEO descriptions
    try:
        rss_desc = {i.findtext("link"): i.findtext("description")
                    for i in ET.parse(ROOT / "feed.xml").getroot().find("channel").findall("item")}
    except ET.ParseError:
        rss_desc = {}
    rss_bad = [s for s, (_, d) in SEO.items() if rss_desc.get(f"{SITE}/field-notes/{s}/") == d]
    check("metadata", "RSS items keep the notes' own descriptions (not the SEO ones)", rss_desc and not rss_bad,
          ", ".join(rss_bad))

    # ---------------- content review round 2: Ruin is rebuilt
    ruin = (ROOT / "field-notes" / "ruin" / "index.html").read_text(encoding="utf-8")
    check("content", "Ruin note: \"I've rebuilt Ruin as a simple web chatbot.\"",
          "<p>I've rebuilt Ruin as a simple web chatbot.</p>" in ruin and "I'm rebuilding Ruin" not in ruin)

    # ---------------- home content (tidy): no offer line, quote or About line; even pillars; written notes only
    home_html = (ROOT / "index.html").read_text(encoding="utf-8")
    home_body = home_html.split("<body>", 1)[1]
    hero = re.search(r'<section class="hero" id="top">(.*?)</section>', home_body, re.S)
    hero_t = hero.group(1) if hero else ""
    check("home", "hero keeps the tagline and has no offer line",
          '<p class="tagline">Designing agentic systems to enhance and amplify your business.</p>' in hero_t
          and "offer-line" not in home_body and "Practical AI for small businesses." not in hero_t)
    check("home", "no blockquote on home", "<blockquote" not in home_body and 'class="quote"' not in home_body)
    check("home", "no About line or pill on home (the About nav link stays)",
          "about-line" not in home_html and "About Odin and Beach Monkey" not in home_body
          and "Always building on the boundaries" not in home_body
          and re.findall(r'href="/about/"', home_body) == ['href="/about/"']
          and '<a href="/about/">About</a>' in home_body)
    want_pillars = [("AI explorer", "Hands-on with the newest models and agent tools.", "/explore/", "Explore the builds →"),
                    ("AI evangelist", "Plain-language guidance on what AI can and can’t do.", "/field-notes/", "Field Notes →"),
                    ("Practical agentic systems", "Agents sized for a small business, carrying a real workflow.",
                     "/field-notes/wodin/", "WODin →")]
    pillars = re.findall(r'<article class="card pillar">(.*?)</article>', home_body, re.S)
    got = []
    for p in pillars:
        h3 = re.findall(r"<h3>([^<]+)</h3>", p)
        ps = re.findall(r"<p>([^<]+)</p>", p)
        links = re.findall(r'<a class="proof-link" href="([^"]+)">([^<]+)</a>', p)
        n_a = len(re.findall(r"<a\b", p))
        got.append((h3, ps, links, n_a))
    exp = [([h], [t], [(u, l)], 1) for h, t, u, l in want_pillars]
    check("home", "three even pillar cards: one paragraph and exactly one proof link each", got == exp,
          f"got {got}")
    side = re.search(r'<aside aria-label="Latest Field Notes"[^>]*>(.*?)</aside>', home_body, re.S)
    side_t = side.group(1) if side else ""
    want_notes = [("starship-fleet-tracker", "December 5, 2026", "Starship Fleet Tracker", "A Starship View You Can Trust"),
                  ("wodin", "September 14, 2026", "WODin", "A Workout App With No Server"),
                  ("galactic-colonization-simulator", "September 3, 2026", "Galactic Colonization Simulator",
                   "So Where Is Everybody?"),
                  ("vrp-offer-modeler", "May 5, 2026", "VRP Offer Modeler", "Is the Package Enough?"),
                  ("spacecraft-flight-simulator", "April 17, 2026", "Spacecraft Flight Simulator",
                   "From a Chat to a Flight Plan")]
    notes = re.findall(r'<a class="sb-item uniform" href="/field-notes/([a-z0-9-]+)/"><span class="sb-text">'
                       r'<span class="sb-when">([^<]+)</span><span class="sb-title">([^<]+)</span>'
                       r'<span class="sb-teaser">([^<]+)</span></span></a>', side_t)
    check("home", "Field Notes sidebar lists five written notes, Starship Fleet Tracker first (date, title, subtitle), "
          "no tags", notes == want_notes and side_t.count('class="sb-item') == 5 and 'class="tag' not in side_t
          and "Coming soon" not in side_t and "progress-not-peaks" not in side_t and "strong-period" not in side_t
          and '<a class="rail-more" href="/field-notes/">All Field Notes →</a>' in side_t,
          f"got {notes}")
    # first person throughout: the narrative under "What I do" (the brand name, email and copyright stay)
    what = re.search(r'<section class="hc-what" id="what">\s*<div class="sec-head">.*?<p class="lead">(.*?)</p>',
                     home_body, re.S)
    check("home", "the What I do narrative is first person",
          bool(what) and what.group(1) == "AI is the newest wave, and like the waves before it, it rewards the people "
          "who learn to put it to work. I explore what’s new, explain what’s real, and build what helps, so small "
          "businesses can get the value without the hype."
          and "Odin explores" not in home_body, what.group(1) if what else "no lead")

    # ---------------- feed / sitemap
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    ch, items = None, []
    try:
        feed = ET.parse(ROOT / "feed.xml").getroot()
        ch = feed.find("channel")
        items = ch.findall("item")
        links = [i.findtext("link") for i in items]
        ok = feed.tag == "rss" and feed.get("version") == "2.0" and ch.findtext("title") and ch.findtext("link") \
            and ch.findtext("description") and all(i.findtext("title") and i.findtext("description") for i in items)
        abs_ok = all(l and l.startswith(SITE + "/") for l in links + [ch.findtext("link")])
        check("xml", f"feed.xml parses as RSS 2.0 ({len(items)} items)", ok)
        check("xml", "feed.xml URLs absolute https://beachmonkey.ai", abs_ok)
    except ET.ParseError as e:
        check("xml", "feed.xml parses", False, str(e)); links = []
    try:
        sm = ET.parse(ROOT / "sitemap.xml").getroot()
        locs = [l.text for l in sm.findall("sm:url/sm:loc", ns)]
        check("xml", f"sitemap.xml parses ({len(locs)} URLs)", sm.tag.endswith("urlset") and locs)
        check("xml", "sitemap.xml URLs absolute https://beachmonkey.ai", all(l.startswith(SITE + "/") for l in locs))
        missing_pages = [l for l in locs if not (ROOT / urlsplit(l).path.lstrip("/") / "index.html").exists()]
        check("xml", "every sitemap URL has a page", not missing_pages, ", ".join(missing_pages))
        indexable = [SITE + url_for(f) for f in pages if f.name != "404.html"]
        check("xml", "every indexable page is in the sitemap", set(indexable) <= set(locs),
              ", ".join(sorted(set(indexable) - set(locs))))
    except ET.ParseError as e:
        check("xml", "sitemap.xml parses", False, str(e)); locs = []

    # ---------------- article pages
    fn_html = (ROOT / "field-notes" / "index.html").read_text(encoding="utf-8")
    order = re.findall(r'<li data-entry="([a-z0-9-]+)"', fn_html)
    # the two groups: the dated timeline, then the undated entries after the group heading
    split = fn_html.split(GROUP_LI, 1)
    dated = re.findall(r'<li data-entry="([a-z0-9-]+)"', split[0])
    undated = re.findall(r'<li data-entry="([a-z0-9-]+)"', split[1]) if len(split) == 2 else []
    group_of = {s: (dated if s in dated else undated) for s in order}
    prob = []
    for slug in order:
        url = f"{SITE}/field-notes/{slug}/"
        page = ROOT / "field-notes" / slug / "index.html"
        if not page.exists():
            prob.append(f"{slug}: no page"); continue
        p = pages[page]
        if p.meta.get("og:image") != f"{SITE}/assets/og/{slug}.jpg":
            prob.append(f"{slug}: og:image")
        if not (ROOT / "assets" / "og" / f"{slug}.jpg").exists():
            prob.append(f"{slug}: og jpg missing")
        if f'href="/field-notes/{slug}/"' not in fn_html:
            prob.append(f"{slug}: no permalink on slider")
        if url not in locs:
            prob.append(f"{slug}: not in sitemap")
        refs = [r for _, r in p.refs]
        if not any(r.startswith("/field-notes/#") or r == "/field-notes/" for r in refs):
            prob.append(f"{slug}: no link back to Field Notes")
        # Newer/Older within the dated timeline, Previous/Next within the undated group, never across the groups
        grp = group_of[slug]
        j = grp.index(slug)
        t = page.read_text(encoding="utf-8")
        pn = re.search(r'<nav aria-label="More Field Notes" class="fn-pn">(.*?)</nav>', t, re.S)
        got = re.findall(r'<a class="(pn-[a-z]+)" href="/field-notes/([a-z0-9-]+)/" rel="(prev|next)"><span>([^<]+)</span>',
                         pn.group(1) if pn else "")
        back, fwd = (("pn-newer", "← Newer"), ("pn-older", "Older →")) if grp is dated else \
            (("pn-prev", "← Previous"), ("pn-next", "Next →"))
        want = ([(back[0], grp[j - 1], "prev", back[1])] if j > 0 else []) \
            + ([(fwd[0], grp[j + 1], "next", fwd[1])] if j < len(grp) - 1 else [])
        if not pn or got != want or len(re.findall(r"<a\b", pn.group(1))) != len(want):
            prob.append(f"{slug}: prev/next {got}, expected {want}")
    check("articles", f"{len(order)} slider entries have article pages, OG images, permalinks; Newer/Older only within "
          f"the dated timeline ({len(dated)}), Previous/Next only within the undated group ({len(undated)})",
          not prob and dated and undated, "\n".join(prob))
    check("articles", "feed.xml order == slider order", links == [f"{SITE}/field-notes/{s}/" for s in order])
    check("articles", "sitemap.xml order == slider order",
          [l for l in locs if "/field-notes/" in l and l != f"{SITE}/field-notes/"]
          == [f"{SITE}/field-notes/{s}/" for s in order])

    # ---------------- the two groups: dated timeline newest first, then "More stories coming soon"
    grp_bad = []
    whens = {}
    for slug in order:
        m = re.search(rf'<li data-entry="{slug}"[^>]*>\s*<a [^>]*class="tl-btn"[^>]*><b>([^<]+)</b>', fn_html)
        whens[slug] = html.unescape(m.group(1)) if m else None
    if order[:1] != ["starship-fleet-tracker"]:
        grp_bad.append(f"/field-notes/ opens on {order[:1]}, expected starship-fleet-tracker")
    if any(whens[s] == "Coming soon" for s in dated) or any(whens[s] != "Coming soon" for s in undated):
        grp_bad.append(f"dated entries {dated} / undated entries {undated} in the wrong group")
    keys = [when_key(whens[s]) for s in dated]
    if keys != sorted(keys, reverse=True):
        grp_bad.append(f"dated timeline not newest first: {list(zip(dated, keys))}")
    src_order = re.findall(r'<li data-entry="([a-z0-9-]+)">', (ROOT / "tools" / "field-notes-source.html").read_text(encoding="utf-8"))
    if undated != [s for s in src_order if s in undated]:
        grp_bad.append(f"undated group {undated} not in the source order")
    for u, f, _ in [("/field-notes/", ROOT / "field-notes" / "index.html", None)] + \
            [(f"/field-notes/{s}/", ROOT / "field-notes" / s / "index.html", None) for s in order]:
        if not f.exists():
            continue
        t = f.read_text(encoding="utf-8")
        ol = re.search(r'<ol aria-label="[^"]*" class="timeline fn-slider" id="fn-slider">(.*?)</ol>', t, re.S)
        body = ol.group(1) if ol else ""
        if body.count(GROUP_LI) != 1 or body.count('class="fn-group"') != 1 or "fn-group-label" not in body:
            grp_bad.append(f"{u}: the group heading is not in the slider exactly once")
            continue
        before, after = body.split(GROUP_LI)
        if re.findall(r'<li data-entry="([a-z0-9-]+)"', before) != dated or \
                re.findall(r'<li data-entry="([a-z0-9-]+)"', after) != undated:
            grp_bad.append(f"{u}: group heading not between the dated timeline and the undated entries")
    css = re.search(r"<style>(.*?)</style>", fn_html, re.S).group(1)
    for need in (".fn-slider.timeline>li.fn-group::before{content:none;display:none}", ".fn-group-label{",
                 ".fn-pn .pn-older,.fn-pn .pn-next{grid-column:2;text-align:right}"):
        if need not in css:
            grp_bad.append(f"CSS lacks {need}")
    check("groups", f"/field-notes/ opens on Starship Fleet Tracker; {len(dated)} dated entries newest first, then the "
          f"heading \"{GROUP_LABEL}\" and {len(undated)} undated entries in the source order, on every Field Notes page",
          not grp_bad, "\n".join(grp_bad))

    # ---------------- the Field Notes intro, the index meta description and the RSS description
    intro = "A timeline of what I've built, what it taught me, and how those lessons apply to a small business."
    fn_idx = pages[ROOT / "field-notes" / "index.html"]
    lead = re.search(r'<div class="sec-head" id="fn-head">.*?<p class="lead">(.*?)</p>', fn_html, re.S)
    feed_desc = ch.findtext("description") if ch is not None else None
    check("content", "Field Notes intro, index meta description and RSS description are the new intro",
          bool(lead) and html.unescape(lead.group(1)) == intro and fn_idx.meta.get("description") == intro
          and feed_desc == intro, f"{lead.group(1) if lead else None} | {fn_idx.meta.get('description')} | {feed_desc}")

    # ---------------- coming-soon pages: one first-person teaser, one "Coming soon" marker at the top
    soon_bad, n_soon = [], 0
    for slug in order:
        f = ROOT / "field-notes" / slug / "index.html"
        if not f.exists():
            continue
        t = f.read_text(encoding="utf-8")
        art = re.search(r'<article class="fn-read"[^>]*>(.*?)</article>', t, re.S)
        a = art.group(1) if art else ""
        if "tag-soon" not in a:
            continue
        n_soon += 1
        words = re.sub(r"<[^>]+>", " ", a)
        probs = []
        if not a.lstrip().startswith('<p class="fn-meta">') or '<span class="tag tag-soon">Coming soon</span>' not in \
                a.split("</p>", 1)[0]:
            probs.append("no Coming soon marker at the top")
        if len(re.findall(r"(?i)coming soon", words)) != 1:
            probs.append(f"{len(re.findall(r'(?i)coming soon', words))} coming-soon markers")
        n_lead = a.count('class="fn-lead"')
        if n_lead != 1:
            probs.append(f"{n_lead} teasers")
        if "fn-points" in a or "<ul" in a or "<li" in a:
            probs.append("outline bullets")
        if "fn-soon-note" in a:
            probs.append("bottom coming-soon note")
        third = re.findall(THIRD_PERSON, words)
        if third:
            probs.append(f"third person: {third[:3]}")
        if probs:
            soon_bad.append(f"{slug}: {'; '.join(probs)}")
    site_text = "".join(f.read_text(encoding="utf-8") for f in html_files) + (ROOT / "feed.xml").read_text(encoding="utf-8")
    if "Full article coming soon" in site_text:
        soon_bad.append("\"Full article coming soon.\" is still on the site")
    check("content", f"{n_soon} coming-soon pages: one teaser (no third person), no outline bullets, a single Coming "
          "soon marker at the top; no \"Full article coming soon.\"", n_soon and not soon_bad, "\n".join(soon_bad))

    # ---------------- the seven rewritten journey subtitles: pop-ups, page headers, titles, OG/Twitter, RSS
    sub_bad = []
    feed_titles = {i.findtext("link"): i.findtext("title") for i in items}
    for slug, (title, old, new) in NEW_SUBTITLES.items():
        f = ROOT / "field-notes" / slug / "index.html"
        if not f.exists():
            sub_bad.append(f"{slug}: no page"); continue
        t = f.read_text(encoding="utf-8")
        p = pages[f]
        full = f"{title} — {new}"
        if f'<p class="fn-sub">{html.escape(new, quote=True)}</p>' not in t and f'<p class="fn-sub">{new}</p>' not in t:
            sub_bad.append(f"{slug}: page header")
        if p.title != SEO[slug][0] or p.meta.get("og:title") != SEO[slug][0]:
            sub_bad.append(f"{slug}: title/og:title {p.title!r} {p.meta.get('og:title')!r}")
        if p.meta.get("og:image:alt") != f"Field Notes by Odin Anderson: {title}: {new}" \
                or p.meta.get("twitter:image:alt") != p.meta.get("og:image:alt"):
            sub_bad.append(f"{slug}: og/twitter image alt")
        pop = re.search(rf'<li data-entry="{slug}"[^>]*>.*?<div [^>]*class="tl-pop"[^>]*><div><h4>([^<]+)</h4>', fn_html, re.S)
        if not pop or html.unescape(pop.group(1)) != new:
            sub_bad.append(f"{slug}: pop-up heading {pop.group(1) if pop else None!r}")
        ft = feed_titles.get(f"{SITE}/field-notes/{slug}/", "")
        if not ft.startswith(f"{title}: {new}"):
            sub_bad.append(f"{slug}: RSS title {ft!r}")
        if old in site_text or html.escape(old, quote=True) in site_text:
            sub_bad.append(f"{slug}: old subtitle {old!r} still on the site")
        if not (ROOT / "assets" / "og" / f"{slug}.jpg").exists():
            sub_bad.append(f"{slug}: share image missing")
    check("content", f"{len(NEW_SUBTITLES)} rewritten journey subtitles in pop-ups, page headers, titles, OG/Twitter "
          "and RSS; the old subtitles are gone", not sub_bad, "\n".join(sub_bad))

    # ---------------- the two Durable Resilience health articles are gone (pages, links, images, feed, sitemap)
    gone_bad = []
    for rel in REMOVED_PATHS:
        if (ROOT / rel).exists():
            gone_bad.append(f"{rel} still exists")
    every = [f for f in ROOT.rglob("*") if f.is_file() and ".git" not in f.parts and "tools" not in f.parts
             and f.suffix in (".html", ".xml", ".txt", ".css", ".js", ".json")]
    src_files = [ROOT / "tools" / "field-notes-source.html", ROOT / "tools" / "build_site.py"]
    for f in every + src_files:
        t = f.read_text(encoding="utf-8")
        for pat in REMOVED_PATTERNS:
            if pat.lower() in t.lower():
                gone_bad.append(f"{f.relative_to(ROOT).as_posix()}: mentions {pat!r}")
    gone_refs = [f"{url_for(f)}: {r}" for f, p in pages.items() for _, r in p.refs
                 if any(s in r for s in ("strong-period", "progress-not-peaks", "strong.jpg"))]
    gone_bad += gone_refs
    if any(any(s in l for s in ("strong-period", "progress-not-peaks")) for l in links + locs):
        gone_bad.append("feed.xml or sitemap.xml lists a removed note")
    check("removed", "Strong, Period and Progress, Not Peaks are gone: no pages, share images, photo, slider entries, "
          "links, feed or sitemap items (My AI Coaching Team stays)",
          not gone_bad and "ai-coaching-team" in order, "\n".join(gone_bad))
    check("articles", "every Explore link is /explore/",
          all(r in ("/explore/",) for p in pages.values() for _, r in p.refs if "explore" in r.lower() and "snapshot" not in r))

    # ---------------- Field Notes slider = the About career component
    about_html = (ROOT / "about" / "index.html").read_text(encoding="utf-8")
    career_css = about_html.split("/* Ported from the live beachmonkey.ai home page: career timeline */", 1)[1]
    career_css = career_css.split("</style>", 1)[0]
    # every career rule, except the wide-screen left-floating card (Field Notes floats its own card to the
    # RIGHT of the entry, position:fixed, overriding these rules) and the media-query wrappers
    career_rules, skip = [], False
    for ln in career_css.splitlines():
        s = ln.strip()
        if s.startswith("@media (min-width:981px)"):
            skip = True; continue
        if skip:
            if s == "}": skip = False
            continue
        if not s or s.startswith("/*") or s.startswith("@media (max-width:980px)") or s == "}":
            continue
        if s.startswith(".about-slider"):
            break
        career_rules.append(s)
    li_re = re.compile(r'<li data-entry="([a-z0-9-]+)"( class="now active")?>\s*'
                       r'<a aria-controls="fnp-\1" aria-expanded="false"(?: aria-current="(page|true)")? '
                       r'class="tl-btn" href="/field-notes/\1/"><b>([^<]+)</b>([^<]+)</a>\s*'
                       r'<div aria-label="[^"]*" class="tl-pop" id="fnp-\1" role="region"><div>(?:<h4>[^<]+</h4>)?(?:<p>[^<]+</p>)?</div></div>\s*</li>')
    js_need = ("getElementById('fn-slider')", "addEventListener('mousemove'", "Date.now()-lastScroll>150",
               "addEventListener('pointerdown'", "addEventListener('focus'", "addEventListener('mouseleave'",
               "addEventListener('focusout'", "e.key==='Escape'", "(hover:hover) and (pointer:fine)",
               "classList.toggle('open',on&&open)", "setAttribute('aria-expanded'")
    # keep the page in place: fetch + swap #fn-main, pushState/popstate, metadata, relative links made root-relative,
    # latest request wins, fallback to a normal load, instant window.scrollTo to the header
    fn_nav_need = ("history.pushState(", "addEventListener('popstate'", "new DOMParser()", "getElementById('fn-main')",
                   "getElementById('fn-head')", "location.assign(url)", "ctl.abort()", "my===seq",
                   "rootify(document.documentElement,", "rootify(doc.documentElement,r.url)", "link[rel=\"canonical\"]", "meta[property^=\"og:\"]",
                   "meta[name^=\"twitter:\"]", "application/ld+json", "meta[name=\"robots\"]",
                   "behavior:'instant'", "e.metaKey||e.ctrlKey||e.shiftKey||e.altKey", "tg!=='_self'",
                   "url.origin!==location.origin", "decoded(doc).then(", ".fn-preview img", ".decode()")
    fn_pages = [("/field-notes/", ROOT / "field-notes" / "index.html", order[0] if order else None)]
    fn_pages += [(f"/field-notes/{s}/", ROOT / "field-notes" / s / "index.html", s) for s in order]
    markup_bad, css_bad, js_bad, act_bad = [], [], [], []
    for u, f, want in fn_pages:
        if not f.exists():
            markup_bad.append(f"{u}: missing"); continue
        t = f.read_text(encoding="utf-8")
        ol = re.search(r'<ol aria-label="[^"]*" class="timeline fn-slider" id="fn-slider">(.*?)</ol>', t, re.S)
        if not ol:
            markup_bad.append(f"{u}: no ol.timeline#fn-slider"); continue
        lis = li_re.findall(ol.group(1))
        # every entry, plus the undated group's heading
        if [x[0] for x in lis] != order or len(re.findall(r"<li\b", ol.group(1))) != len(order) + 1:
            markup_bad.append(f"{u}: {len(lis)} career-pattern items, expected {len(order)} in slider order")
        active = [x[0] for x in lis if x[1]]
        cur = [(x[0], x[2]) for x in lis if x[2]]
        own = "page" if u != "/field-notes/" else "true"
        if active != [want] or cur != [(want, own)]:
            act_bad.append(f"{u}: active {active} aria-current {cur}, expected {want}")
        if f'<article class="fn-read" data-entry="{want}" id="article-{want}">' not in t or t.count('class="fn-read"') != 1:
            act_bad.append(f"{u}: article on the right is not {want}")
        style = re.search(r"<style>(.*?)</style>", t, re.S).group(1)
        lines = {ln.strip() for ln in style.splitlines()}
        miss = [r for r in career_rules if r not in lines]
        if miss or not career_rules:
            css_bad.append(f"{u}: missing career rules {miss[:3]}")
        if "right:calc(100% + 2.8rem)" in style:
            css_bad.append(f"{u}: floating card to the left of the line")
        if not re.search(r"@media \(min-width:901px\)\{\s*\.fn-slider\.timeline \.tl-pop\{display:block;position:fixed;", style):
            css_bad.append(f"{u}: preview is not a fixed floating card on wide screens")
        if "@media (max-width:900px){.fn-slider.timeline .tl-pop{display:none}}" not in style:
            css_bad.append(f"{u}: preview not hidden on phone/tablet")
        sb_need = (".fn-rail::-webkit-scrollbar{width:6px",
                   ".fn-rail::-webkit-scrollbar-track{background:linear-gradient(90deg,transparent calc(50% - 1px),"
                   "rgba(155,132,255,.7) calc(50% - 1px),rgba(155,132,255,.7) calc(50% + 1px),transparent calc(50% + 1px))}",
                   ".fn-rail::-webkit-scrollbar-thumb{background:rgba(94,234,212,.45);border-radius:999px}",
                   "@supports not selector(::-webkit-scrollbar){.fn-rail{scrollbar-width:thin;"
                   "scrollbar-color:rgba(94,234,212,.55) rgba(155,132,255,.16)}}")
        sb_miss = [k for k in sb_need if k not in style]
        if sb_miss:
            css_bad.append(f"{u}: themed scrollbar rules (teal thumb, centred purple track line) missing {sb_miss}")
        if '<div class="sec-head" id="fn-head">' not in t or "#fn-head{scroll-margin-top:" not in style:
            css_bad.append(f"{u}: Field Notes header has no #fn-head anchor with scroll-margin-top")
        scripts = re.findall(r"<script>(.*?)</script>", t, re.S)
        js = "".join(scripts)
        js_miss = [k for k in js_need + fn_nav_need if k not in js]
        if js_miss:
            js_bad.append(f"{u}: script lacks {js_miss}")
        if "scrollIntoView" in t:
            js_bad.append(f"{u}: scrollIntoView in the page")
        slider_js = scripts[-1] if scripts else ""
        if re.search(r"""['"]/[\w-]""", slider_js):
            js_bad.append(f"{u}: root-absolute path in the slider script: "
                          f"{re.findall(r'''['\"]/[\w-][^'\"]*''', slider_js)[:3]}")
    check("slider", f"slider markup is the career component on {len(fn_pages)} Field Notes pages "
          "(ol.timeline > li > a.tl-btn link with <b> label + .tl-pop)", not markup_bad, "\n".join(markup_bad))
    check("slider", f"career timeline CSS rules present verbatim ({len(career_rules)} rules, no left-floating card); "
          "fixed right-floating preview card, hidden on phone; thin teal scrollbar on the slider box",
          not css_bad, "\n".join(css_bad))
    check("slider", "career interaction script (hover+scroll guard, focus, tap, mouseleave/focusout/Escape) plus in-place "
          "note switching (fetch/swap, pushState/popstate, metadata, root-relative links, fallback); no scrollIntoView, "
          "no root-absolute paths in the slider script",
          not js_bad, "\n".join(js_bad))
    sa_bad, n_sa = [], 0
    for f in html_files:
        st = "".join(re.findall(r"<style>(.*?)</style>", f.read_text(encoding="utf-8"), re.S))
        for sel in re.findall(r"(?:^|[}\s])([.#][\w-]+)\{[^}]*overflow(?:-[xy])?:(?:auto|scroll)", st):
            n_sa += 1
            if (f"{sel}::-webkit-scrollbar-thumb{{" not in st or f"{sel}{{scrollbar-width:thin;" not in st
                    or not re.search(re.escape(sel) + r"::-webkit-scrollbar-track\{background:linear-gradient\(90deg,[^}]*rgba\(155,132,255", st)
                    or not re.search(re.escape(sel) + r"\{scrollbar-width:thin;scrollbar-color:\S+ rgba\(155,132,255,", st)):
                sa_bad.append(f"{f.relative_to(ROOT).as_posix()}: {sel}")
    check("slider", f"every custom scroll area has the thin themed scrollbar with the purple track line "
          f"(webkit gradient, Firefox purple track) ({n_sa} in {len(html_files)} pages)",
          not sa_bad, "\n".join(sa_bad))
    check("slider", "each page's own entry is active (/field-notes/ = newest) with its article on the right",
          not act_bad, "\n".join(act_bad))
    src =(ROOT / "tools" / "field-notes-source.html").read_text(encoding="utf-8")
    lab_bad = []
    for slug, _, _, label, title in li_re.findall(fn_html):
        art = re.search(rf'<article class="fn-read" data-entry="{slug}"[^>]*>(.*?)</article>', src, re.S)
        when = re.search(r'<span class="fn-when">(.*?)</span>', art.group(1)) if art else None
        expect = html.unescape(when.group(1)) if when else "Coming soon"
        if html.unescape(label) != expect:
            lab_bad.append(f"{slug}: label {label!r} != {expect!r}")
    check("slider", "labels are the entry date, or Coming soon without one", not lab_bad, "\n".join(lab_bad))
    # preview card: the subtitle as the heading, then a short description from the note's own summary (its lead, or
    # the first paragraph of the article), about 140 characters, never the title or the subtitle again and never the
    # "coming soon" placeholder; with no subtitle the description alone; with neither, the title
    def plain(s):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()
    pop_bad, pop_examples = [], []
    for m in re.finditer(r'<li data-entry="([a-z0-9-]+)"[^>]*>\s*<a [^>]*class="tl-btn"[^>]*><b>[^<]*</b>([^<]+)</a>\s*'
                         r'<div [^>]*class="tl-pop"[^>]*><div>(.*?)</div></div>', fn_html, re.S):
        slug, title, inner = m.group(1), html.unescape(m.group(2)), m.group(3)
        h4 = re.findall(r"<h4>([^<]+)</h4>", inner)
        p = re.findall(r"<p>([^<]+)</p>", inner)
        h4 = html.unescape(h4[0]) if h4 else None
        p = html.unescape(p[0]) if p else None
        art = re.search(rf'<article class="fn-read" data-entry="{slug}"[^>]*>(.*?)</article>', src, re.S)
        body = art.group(1) if art else ""
        sub = re.search(r'<p class="fn-sub">(.*?)</p>', body, re.S)
        sub = plain(sub.group(1)) if sub else None
        lead = re.search(r'<p class="fn-lead">(.*?)</p>', body, re.S) or re.search(r'<div class="fn-body"><p>(.*?)</p>', body, re.S)
        lead = plain(lead.group(1)) if lead else None
        probs = []
        if sub and h4 != sub:
            probs.append(f"heading {h4!r} is not the subtitle {sub!r}")
        if not sub and h4 not in (None, title) or (not sub and h4 == title and lead):
            probs.append(f"heading {h4!r} without a subtitle")
        if h4 is None and p is None:
            probs.append("empty card")
        if p is not None:
            if not lead or not (p == lead or (p.endswith("…") and lead.startswith(p[:-1])) or lead.startswith(p)):
                probs.append(f"description {p!r} is not taken from the summary {lead!r}")
            # DeepR's pop-up is set by hand to the approved two sentences (DESC_OVERRIDES in build_site.py), 153
            # characters; every other card keeps the 151 limit
            if len(p) > 151 and not (slug == "deepr" and p == DEEPR_POP):
                probs.append(f"description {len(p)} characters")
            if p.rstrip("…").lower() in ((sub or "").lower(), title.lower()) or "coming soon" in p.lower():
                probs.append(f"description repeats the title/subtitle or is a placeholder: {p!r}")
        elif lead and not (sub and lead.lower() == sub.lower()):
            probs.append(f"no description although the note has a summary {lead!r}")
        if probs:
            pop_bad.append(f"{slug}: " + "; ".join(probs))
        if slug in ("wodin", "starship-fleet-tracker", "human-in-the-loop"):
            pop_examples.append(f"{slug}: [{h4}] {p}")
    print("preview examples:\n  " + "\n  ".join(pop_examples))
    check("slider", "preview cards show the subtitle and a short description from the note (no title repeat, no "
          "placeholder, about 140 characters)", not pop_bad and pop_examples, "\n".join(pop_bad))
    redirect = re.search(r"<script>\(function\(\)\{var s=\[([^\]]*)\]", fn_html)
    red_ok = bool(redirect) and re.findall(r"'([a-z0-9-]+)'", redirect.group(1)) == order \
        and "location.replace('/field-notes/'+h+'/')" in fn_html
    check("slider", "/field-notes/ redirects #<slug> to /field-notes/<slug>/ with location.replace", red_ok)
    old_links = [f"{url_for(f)}: {r}" for f, p in pages.items() for _, r in p.refs if r.startswith("/field-notes/#")]
    check("slider", "no internal links to /field-notes/#<slug> (use /field-notes/<slug>/)", not old_links, "\n".join(old_links))

    # ---------------- footer: copyright is the last line of the contact section, no bottom strip
    copy_bad = []
    for f in html_files:
        rel = f.relative_to(ROOT).as_posix()
        t = f.read_text(encoding="utf-8")
        if "footer-bottom" in t:
            copy_bad.append(f"{rel}: still has .footer-bottom")
        contact = re.search(r'<section class="contact" id="contact">(.*?)</section>', t, re.S)
        if not contact or not contact.group(1).endswith(
                '<p class="contact-copy">© 2026 Odin Anderson · Beach Monkey</p></div>'):
            copy_bad.append(f"{rel}: copyright line is not the last line of section#contact")
    check("footer", f"no .footer-bottom; copyright is inside the contact section ({len(html_files)} pages)",
          not copy_bad, "\n".join(copy_bad))

    # ---------------- OG image sizes (JPEG SOF)
    def jpeg_size(path):
        b = path.read_bytes(); i = 2
        while i < len(b):
            if b[i] != 0xFF: return None
            m = b[i + 1]; ln = int.from_bytes(b[i + 2:i + 4], "big")
            if m in (0xC0, 0xC1, 0xC2):
                return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
            i += 2 + ln
    sizes = {p.name: jpeg_size(p) for p in (ROOT / "assets" / "og").glob("*.jpg")}
    check("articles", f"OG images are 1200x630 ({len(sizes)})", all(s == (1200, 630) for s in sizes.values()),
          ", ".join(k for k, v in sizes.items() if v != (1200, 630)))

    if "--no-browser" not in sys.argv:
        browser_checks([url_for(f) for f in html_files])

    # ---------------- report
    passed = sum(ok for *_, ok, _ in results)
    for g, name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {g}: {name}")
        if not ok and detail:
            for line in detail.splitlines():
                print("        " + line)
    print(f"\n{passed}/{len(results)} checks passed, {len(results) - passed} failed")
    return 0 if passed == len(results) else 1


DELAY_PATHS = {}  # url path -> seconds the test server waits before answering (rapid-click check)


def demo_html(text, page_path):
    """Rewrite root-absolute href/src/srcset/url() to relative ones for a page served at page_path under /demo/."""
    base_dir = page_path if page_path.endswith("/") else page_path.rsplit("/", 1)[0] + "/"

    def rel(u):
        if not u.startswith("/") or u.startswith("//"):
            return u
        p, _, frag = u.partition("#")
        target = "/demo" + p + ("index.html" if p.endswith("/") else "")
        r = posixpath.relpath(target, base_dir)
        return r + ("#" + frag if frag else "")

    def attr(m):
        k, v = m.group(1), m.group(2)
        if k == "srcset":
            v = ", ".join(" ".join([rel(c.strip().split()[0])] + c.strip().split()[1:]) for c in v.split(","))
        else:
            v = rel(v)
        return f'{k}="{v}"'
    text = re.sub(r'\b(href|src|srcset)="([^"]*)"', attr, text)
    return re.sub(r'url\("(/[^"]+)"\)', lambda m: f'url("{rel(m.group(1))}")', text)


def browser_checks(urls):
    from playwright.sync_api import sync_playwright

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in DELAY_PATHS:
                time.sleep(DELAY_PATHS[path])
            if path.startswith("/demo/"):
                # the demo copy: the same files, every root-absolute link made relative (with explicit index.html)
                f = ROOT / unquote(path[len("/demo/"):])
                if f.is_dir():
                    f = f / "index.html"
                if f.suffix == ".html" and f.exists():
                    body = demo_html(f.read_text(encoding="utf-8"), path).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.path = self.path[len("/demo"):]
            try:
                return super().do_GET()
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass  # the page aborted the request (rapid-click check)

        def send_error(self, code, message=None, explain=None):
            # mimic GitHub Pages: serve /404.html for missing paths
            if code == 404 and (ROOT / "404.html").exists():
                body = (ROOT / "404.html").read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().send_error(code, message, explain)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=EDGE, headless=True)
        for width in (1280, 390):
            ctx = br.new_context(viewport={"width": width, "height": 900})
            errs, fails, over = [], [], []
            for u in urls:
                page = ctx.new_page()
                page.on("console", lambda m, u=u: m.type == "error" and errs.append(f"{u}: {m.text}"))
                page.on("pageerror", lambda e, u=u: errs.append(f"{u}: {e}"))
                page.on("requestfailed", lambda r, u=u: fails.append(f"{u}: {r.url} ({r.failure})"))
                page.on("response", lambda r, u=u: (r.status >= 400 and not (u == "/404.html" and r.url.endswith("/404.html"))
                                                    and fails.append(f"{u}: {r.url} HTTP {r.status}")))
                page.goto(base + u, wait_until="networkidle")
                page.evaluate("document.fonts.ready.then(() => true)")
                sw = page.evaluate("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)")
                cw = page.evaluate("document.documentElement.clientWidth")
                if sw > cw + 1:
                    wide = page.evaluate("""(cw) => [...document.querySelectorAll('body *')]
                        .filter(e => e.getBoundingClientRect().right > cw + 1 && getComputedStyle(e).position !== 'fixed')
                        .slice(0, 3).map(e => e.tagName.toLowerCase() + '.' + e.className)""", cw)
                    over.append(f"{u}: scrollWidth {sw} > {cw} {wide}")
                page.close()
            ctx.close()
            fn_browser_checks(br, base, width)
            fn_image_checks(br, base, width)
            ctx = br.new_context(viewport={"width": width, "height": 900})
            # unknown URL is served the branded 404
            page = ctx.new_page()
            resp = page.goto(base + "/no/such/page/", wait_until="networkidle")
            nf = resp.status == 404 and "out of orbit" in page.content() and page.evaluate(
                "getComputedStyle(document.querySelector('.lost h1')).fontFamily").lstrip('"').startswith("Orbitron")
            # the removed health articles' URLs are gone: the branded 404
            gone = []
            for s in REMOVED_SLUGS:
                r = page.goto(base + f"/field-notes/{s}/", wait_until="networkidle")
                if r.status != 404 or "out of orbit" not in page.content():
                    gone.append(f"/field-notes/{s}/: HTTP {r.status}")
            page.close()
            ctx.close()
            check("browser", f"{width}px: the removed notes' URLs return the 404 page", not gone, "\n".join(gone))
            check("browser", f"{width}px: console errors ({len(urls)} pages)", not errs, "\n".join(errs))
            check("browser", f"{width}px: failed requests", not fails, "\n".join(fails))
            check("browser", f"{width}px: horizontal overflow", not over, "\n".join(over))
            check("browser", f"{width}px: unknown nested URL gets styled 404", nf)
        layout_checks(br, base)
        demo_checks(br, base)
        demo_asset_checks(p, br, base)
        br.close()
        # scrollbars are hidden by Playwright's default headless flags: a second browser shows them
        br = p.chromium.launch(executable_path=EDGE, headless=True, ignore_default_args=["--hide-scrollbars"])
        scrollbar_checks(br, base)
        br.close()
    srv.shutdown()


FN_STATE_JS = """() => {
  const tl = document.getElementById('fn-slider');
  if (!tl) return {path: location.pathname, hash: location.hash};
  const act = tl.querySelector('li.active'), now = tl.querySelector('li.now'), open = tl.querySelector('li.open');
  const art = document.querySelectorAll('.fn-read');
  const rail = tl.parentElement, rr = rail.getBoundingClientRect();
  const nr = now ? now.querySelector('.tl-btn').getBoundingClientRect() : null;
  return {path: location.pathname, hash: location.hash, active: act && act.dataset.entry, now: now && now.dataset.entry,
          open: open && open.dataset.entry, article: art.length === 1 && !art[0].hidden ? art[0].dataset.entry : null,
          scrollY: window.scrollY, nowVisible: !!nr && nr.top >= rr.top - 1 && nr.bottom <= rr.bottom + 1};
}"""
FN_POP_JS = """(slug) => {
  const li = document.querySelector('#fn-slider > li[data-entry="' + slug + '"]');
  const pop = li.querySelector('.tl-pop'), cs = getComputedStyle(pop);
  const p = pop.getBoundingClientRect(), b = li.querySelector('.tl-btn').getBoundingClientRect();
  const r = document.querySelector('.fn-rail').getBoundingClientRect();
  return {open: li.classList.contains('open'), position: cs.position, visible: cs.visibility === 'visible' && +cs.opacity > 0.9,
          h: p.height, w: p.width, left: p.left, right: p.right, top: p.top, bottom: p.bottom,
          btnRight: b.right, btnTop: b.top, btnBottom: b.bottom, railRight: r.right,
          vw: document.documentElement.clientWidth, vh: window.innerHeight};
}"""
# every slider item's box (page coordinates + the rail's scroll), to prove previews never move the list
FN_ITEMS_JS = """() => {
  const rail = document.querySelector('.fn-rail');
  return [rail.scrollHeight, ...[...document.querySelectorAll('#fn-slider > li')].map(li => {
    const r = li.getBoundingClientRect();
    return [Math.round(r.left + scrollX), Math.round(r.top + scrollY + rail.scrollTop), Math.round(r.width), Math.round(r.height)];
  })];
}"""
FN_ANY_POP_VISIBLE_JS = """() => [...document.querySelectorAll('#fn-slider .tl-pop')].some(p => {
  const cs = getComputedStyle(p), r = p.getBoundingClientRect();
  return cs.display !== 'none' && cs.visibility === 'visible' && +cs.opacity > 0 && r.height > 0;
})"""


# where the Field Notes header's first text line should sit after a selection or deep link (px from the viewport top)
HEAD_TOP_RANGE = (6, 24)
HEAD_TOP_RANGE_PHONE = (4, 20)
FN_SWAP_JS = """() => {
  const q = s => [...document.querySelectorAll(s)];
  const e = document.querySelector('#fn-head .eyebrow'), r = document.createRange();
  r.selectNodeContents(e.firstChild);
  const meta = {};
  q('head meta[name], head meta[property]').forEach(m => {
    const k = m.getAttribute('name') || m.getAttribute('property');
    meta[k] = k in meta ? meta[k] + ' |DUPLICATE| ' + m.content : m.content;
  });
  const tl = document.getElementById('fn-slider'), rail = tl.parentElement, rr = rail.getBoundingClientRect();
  const now = tl.querySelector('li.now'), nb = now && now.querySelector('.tl-btn').getBoundingClientRect();
  const art = q('#fn-main .fn-read'), main = q('#fn-main');
  // phone/tablet accordion: where the article sits, and the open entry's header (its button) position
  const ids = q('[id]').map(e => e.id), dup = ids.filter((x, i) => ids.indexOf(x) !== i);
  const inline = main.length === 1 && !!now && main[0].parentElement === now && !main[0].hidden
    && main[0].previousElementSibling && main[0].previousElementSibling.matches('.tl-btn, .tl-pop');
  return {path: location.pathname, marker: !!window.__fnMarker, headTop: r.getClientRects()[0].top,
          entryTop: nb ? nb.top : null, inline, mains: main.length, dupIds: dup,
          expandedLis: q('#fn-slider > li.expanded').map(l => l.dataset.entry),
          expandedBtns: q('#fn-slider .tl-btn[aria-expanded="true"]').map(b => b.closest('li').dataset.entry),
          besideRail: main.length === 1 && main[0].previousElementSibling === rail && !main[0].hidden,
          article: art[0] && art[0].dataset.entry, articles: art.length,
          now: q('#fn-slider > li.now').map(l => l.dataset.entry), active: q('#fn-slider > li.active').map(l => l.dataset.entry),
          open: q('#fn-slider > li.open').length, expanded: q('#fn-slider .tl-btn[aria-expanded="true"]').length,
          current: q('#fn-slider .tl-btn[aria-current]').map(b => [b.closest('li').dataset.entry, b.getAttribute('aria-current')]),
          title: document.title, titles: q('title').length, meta,
          canonical: q('link[rel="canonical"]').map(l => l.getAttribute('href')),
          heroH1: !!document.querySelector('.hero h1'), h1s: q('h1').length,
          rail: rail.scrollTop, nowVisible: !!nb && nb.top >= rr.top - 1 && nb.bottom <= rr.bottom + 1};
}"""
# slider entries (not the current one) fully inside both the slider box and the viewport: [slug, x, y]
FN_VISIBLE_JS = """() => {
  const rail = document.querySelector('.fn-rail'), rr = rail.getBoundingClientRect(), vh = innerHeight;
  return [...document.querySelectorAll('#fn-slider > li[data-entry]:not(.now)')].map(li => {
    const b = li.querySelector('.tl-btn').getBoundingClientRect();
    return [li.dataset.entry, b, Math.round(b.left + 40), Math.round(b.top + Math.min(b.height / 2, 18))];
  }).filter(([s, b]) => b.top >= Math.max(rr.top, 0) + 2 && b.bottom <= Math.min(rr.bottom, vh) - 2)
    .map(([s, b, x, y]) => [s, x, y]);
}"""
FN_IN_RAIL_JS = """(slug) => {
  const rr = document.querySelector('.fn-rail').getBoundingClientRect();
  const b = document.querySelector('#fn-slider > li[data-entry="' + slug + '"] .tl-btn').getBoundingClientRect();
  return b.top >= rr.top - 1 && b.bottom <= rr.bottom + 1;
}"""
# dispatch clicks the script must leave alone; a window listener records whether the script took them over,
# then cancels them so nothing navigates
FN_MODIFIED_JS = """() => {
  const a = document.querySelector('#fn-slider > li:not(.now) > a.tl-btn');
  let took = null;
  const spy = e => { took = e.defaultPrevented; e.preventDefault(); };
  window.addEventListener('click', spy);
  const fire = (init, setup, undo) => {
    if (setup) setup(); took = null;
    a.dispatchEvent(new MouseEvent('click', Object.assign({bubbles: true, cancelable: true, view: window}, init)));
    if (undo) undo(); return took;
  };
  const href = a.getAttribute('href');
  const out = {
    ctrl: fire({ctrlKey: true}), meta: fire({metaKey: true}), shift: fire({shiftKey: true}), alt: fire({altKey: true}),
    middle: fire({button: 1}),
    blank: fire({}, () => a.setAttribute('target', '_blank'), () => a.removeAttribute('target')),
    external: fire({}, () => a.setAttribute('href', 'https://example.com/'), () => a.setAttribute('href', href)),
    download: fire({}, () => a.setAttribute('download', ''), () => a.removeAttribute('download')),
  };
  window.removeEventListener('click', spy);
  return out;
}"""
# every href/src/srcset in the document, resolved, sorted: a swapped page must match a fresh load of its URL
FN_URLS_JS = """() => {
  const out = [];
  document.querySelectorAll('[href],[src],[srcset]').forEach(e => {
    for (const k of ['href', 'src']) if (e.hasAttribute(k)) out.push(e.tagName + ' ' + k + ' ' + new URL(e.getAttribute(k), document.baseURI).href);
    if (e.hasAttribute('srcset')) e.getAttribute('srcset').split(',').forEach(c =>
      out.push(e.tagName + ' srcset ' + new URL(c.trim().split(/\\s+/)[0], document.baseURI).href));
  });
  return out.sort();
}"""


def demo_checks(br, base):
    """The demo copy (every link relative, index and notes at different depths, explicit index.html): switching
    notes, the Older link, Back and Forward keep every link and asset resolving as on a fresh load of that URL."""
    for width in (1280, 390):
        touch = width <= 600
        ctx = br.new_context(viewport={"width": width, "height": 900}, has_touch=touch, is_mobile=touch)
        page = ctx.new_page()
        fails, errs, bad = [], [], []
        page.on("response", lambda r: r.status >= 400 and fails.append(f"{r.url} HTTP {r.status}"))
        page.on("requestfailed", lambda r: "/explore/" not in r.url and fails.append(f"{r.url} ({r.failure})"))
        page.on("pageerror", lambda e: errs.append(str(e)))
        idx = "/demo/field-notes/index.html"
        page.goto(base + idx, wait_until="networkidle")
        page.evaluate("window.__fnMarker = 1")

        def compare(label, path, slug):
            page.wait_for_function("([p, s]) => location.pathname === p && document.querySelector('#fn-main .fn-read')"
                                   " && document.querySelector('#fn-main .fn-read').dataset.entry === s", arg=[path, slug])
            page.wait_for_timeout(300)
            got = page.evaluate(FN_URLS_JS)
            marker = page.evaluate("!!window.__fnMarker")
            fresh = ctx.new_page()
            fresh.goto(base + path, wait_until="networkidle")
            want = fresh.evaluate(FN_URLS_JS)
            fresh.close()
            if not marker:
                bad.append(f"{label}: full page reload")
            if got != want:
                diff = sorted(set(got) ^ set(want))[:6]
                bad.append(f"{label} ({path}): {len(set(got) ^ set(want))} resolved URLs differ from a fresh load: {diff}")

        steps = [("wodin", "click"), ("ruin", "click")]
        for slug, _ in steps:
            page.locator(f'#fn-slider > li[data-entry="{slug}"] > a.tl-btn').dispatch_event("click")
            compare(f"select {slug}", f"/demo/field-notes/{slug}/index.html", slug)
        page.locator("#fn-main .fn-pn a.pn-older").dispatch_event("click")
        compare("Older link", "/demo/field-notes/deepr/index.html", "deepr")
        page.go_back(); compare("Back", "/demo/field-notes/ruin/index.html", "ruin")
        page.go_back(); compare("Back", "/demo/field-notes/wodin/index.html", "wodin")
        page.go_back(); compare("Back to the index", idx, "starship-fleet-tracker")
        page.go_forward(); compare("Forward", "/demo/field-notes/wodin/index.html", "wodin")
        hero = page.evaluate("document.querySelector('.hero-img').currentSrc")
        if not hero.endswith("/demo/assets/hero-1920.webp") and not hero.endswith("/demo/assets/hero-mobile.webp"):
            bad.append(f"hero image resolves to {hero}")
        ctx.close()
        check("demo", f"{width}px: relative-link demo copy: switching notes, Older, Back/Forward keep every link and "
              "asset resolving as a fresh load (no reloads, no failed requests)", not bad and not fails and not errs,
              "\n".join(bad + fails + errs))


# Installed before the page's scripts: the moment the address changes (pushState, or Back/Forward before the
# page's own popstate listener runs), record what every image/source/link attribute resolves to against the new
# address. WebKit re-resolves image sources right then, so any asset outside the assets directory here is a
# request WebKit would make; other engines don't, so this catches it in any browser.
FN_ASSET_SPY_JS = """(() => {
  const seen = window.__fnResolved = [];
  const snap = (why) => document.querySelectorAll('[src],[srcset],[href],[poster]').forEach(e => {
    const vals = [];
    for (const k of ['src', 'href', 'poster']) if (e.hasAttribute(k)) vals.push(e.getAttribute(k));
    if (e.hasAttribute('srcset')) e.getAttribute('srcset').split(',').forEach(c => vals.push(c.trim().split(/\\s+/)[0]));
    vals.forEach(v => { try { seen.push(why + ' ' + e.tagName + ' ' + new URL(v, location.href).pathname); } catch (x) {} });
  });
  const push = history.pushState;
  history.pushState = function () { const r = push.apply(this, arguments); snap('pushState'); return r; };
  window.addEventListener('popstate', () => snap('popstate'));
})();"""


def demo_asset_checks(p, br, base):
    """Relative-link demo copy: switching notes, the Older link, Back and Forward request no asset outside
    /demo/assets/, and no image or source points outside it at the moment the address changes."""
    engines = [("Edge", br)]
    try:
        engines.append(("WebKit", p.webkit.launch(headless=True)))
    except Exception:
        pass  # WebKit not installed: the spy below still catches what WebKit would request
    for name, b in engines:
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script(FN_ASSET_SPY_JS)
        page = ctx.new_page()
        reqs, bad = [], []
        page.on("request", lambda r: reqs.append(urlsplit(r.url).path))
        idx = "/demo/field-notes/index.html"
        page.goto(base + idx, wait_until="networkidle")

        def wait(path, slug):
            page.wait_for_function("([p, s]) => location.pathname === p && document.querySelector('#fn-main .fn-read')"
                                   " && document.querySelector('#fn-main .fn-read').dataset.entry === s", arg=[path, slug])
            page.wait_for_load_state("networkidle")

        for slug in ("wodin", "ruin"):
            page.locator(f'#fn-slider > li[data-entry="{slug}"] > a.tl-btn').click()
            wait(f"/demo/field-notes/{slug}/index.html", slug)
        page.locator("#fn-main .fn-pn a.pn-older").click()
        wait("/demo/field-notes/deepr/index.html", "deepr")
        page.go_back(); wait("/demo/field-notes/ruin/index.html", "ruin")
        page.go_back(); wait("/demo/field-notes/wodin/index.html", "wodin")
        page.go_back(); wait(idx, "starship-fleet-tracker")
        page.go_forward(); wait("/demo/field-notes/wodin/index.html", "wodin")
        page.go_forward(); wait("/demo/field-notes/ruin/index.html", "ruin")
        resolved = page.evaluate("window.__fnResolved")
        hero = urlsplit(page.evaluate("document.querySelector('.hero-img').currentSrc")).path
        ctx.close()
        if name != "Edge":
            b.close()
        stray = sorted({u for u in reqs if "/assets/" in u and not u.startswith("/demo/assets/")})
        if stray:
            bad.append(f"requested outside /demo/assets/: {stray[:6]}")
        moments = sorted({r for r in resolved if "/assets/" in r.split(" ", 2)[2]
                          and not r.split(" ", 2)[2].startswith("/demo/assets/")})
        if moments:
            bad.append(f"resolved outside /demo/assets/ as the address changed: {moments[:6]}")
        if not resolved:
            bad.append("no address changes were recorded")
        if hero not in ("/demo/assets/hero-1920.webp", "/demo/assets/hero-mobile.webp"):
            bad.append(f"hero image is {hero}")
        check("demo", f"1280px {name}: relative-link demo copy: switching notes, Older, Back/Forward request no asset "
              "outside /demo/assets/ and no source points elsewhere as the address changes", not bad, "\n".join(bad))


def scrollbar_checks(br, base):
    """The slider box's scrollbar, as painted: teal thumb, thin purple line centred in the track below it."""
    import base64
    ctx = br.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
    page = ctx.new_page()
    page.goto(base + "/field-notes/wodin/", wait_until="networkidle")
    page.evaluate("document.querySelector('.fn-rail').scrollTop = 0")
    page.wait_for_timeout(200)
    g = page.evaluate("""() => { const r = document.querySelector('.fn-rail'), b = r.getBoundingClientRect();
      const sb = r.offsetWidth - r.clientLeft * 2 - r.clientWidth;
      const thumb = r.clientHeight * r.clientHeight / r.scrollHeight;
      return {x: Math.round(b.right - sb), w: sb, top: Math.round(b.top), bottom: Math.round(Math.min(b.bottom, innerHeight)),
              thumb: Math.round(thumb)}; }""")
    res = {"bar": g}
    ok = g["w"] == 6 and g["bottom"] - g["top"] > g["thumb"] + 40
    if ok:
        shot = page.screenshot(clip={"x": g["x"], "y": g["top"], "width": g["w"], "height": g["bottom"] - g["top"]})
        rows = page.evaluate("""async ([src, ys]) => {
          const img = new Image(); img.src = src; await img.decode();
          const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
          const x = c.getContext('2d'); x.drawImage(img, 0, 0);
          return ys.map(y => [...Array(img.width).keys()].map(i => [...x.getImageData(i, y, 1, 1).data.slice(0, 3)]));
        }""", ["data:image/png;base64," + base64.b64encode(shot).decode(), [g["thumb"] // 2, g["bottom"] - g["top"] - 20]])
        thumb_row, track_row = rows
        res.update(thumb=thumb_row, track=track_row)
        purple = lambda p: p[2] > 120 and p[0] > 70 and p[2] > p[1] + 40 and p[0] > p[1]
        dark = lambda p: max(p) < 70
        teal = lambda p: p[1] > p[0] + 40 and p[2] > p[0] + 30
        ok = (purple(track_row[2]) and purple(track_row[3]) and dark(track_row[0]) and dark(track_row[5])
              and all(teal(p) for p in thumb_row[1:5]))
    ctx.close()
    check("scrollbar", "slider box scrollbar as painted: 6px, teal thumb, thin purple line centred in the track", ok, str(res))


# Installed before the page's scripts: every image decode() that settles (resolved URL, ok, time), and every time a
# new Field Notes article appears (time, and its preview image as inserted: URL, complete, natural size)
FN_IMG_SPY_JS = """(() => {
  const decodes = window.__fnDecodes = [], reveals = window.__fnReveals = [];
  const dec = HTMLImageElement.prototype.decode;
  HTMLImageElement.prototype.decode = function () {
    const img = this, p = dec.apply(this, arguments);
    p.then(() => decodes.push([img.currentSrc || img.src, true, performance.now()]),
           () => decodes.push([img.currentSrc || img.src, false, performance.now()]));
    return p;
  };
  let last = null;
  new MutationObserver(() => {
    const art = document.querySelector('#fn-main .fn-read');
    if (!art || art === last) return;
    last = art;
    const img = art.querySelector('.fn-preview img');
    reveals.push({entry: art.dataset.entry, t: performance.now(), src: img ? img.src : null,
                  complete: img ? img.complete : null, w: img ? img.naturalWidth : null, h: img ? img.naturalHeight : null});
  }).observe(document, {childList: true, subtree: true});
})();"""
FN_IMG_JS = """() => { const i = document.querySelector('#fn-main .fn-preview img');
  return i ? [i.currentSrc, i.naturalWidth, i.naturalHeight, i.complete] : null; }"""


def fn_image_checks(br, base, width):
    """In-place switching shows an article only once its preview image is loaded and decoded (the image response is
    held back here), with the same image URL and natural size as a direct load; an image slower than the limit, or
    a missing one, does not hold the article back. Both the site and the relative-link demo copy."""
    touch = width <= 600
    for label, idx, pre in (("site", "/field-notes/", "/field-notes/"),
                            ("demo copy", "/demo/field-notes/index.html", "/demo/field-notes/")):
        note = (lambda s: f"{pre}{s}/index.html") if label == "demo copy" else (lambda s: f"{pre}{s}/")
        assets = "/demo/assets/" if label == "demo copy" else "/assets/"
        # a fresh context each time: nothing cached, so the held-back response is what the page waits for
        ctx = br.new_context(viewport={"width": width, "height": 900}, has_touch=touch, is_mobile=touch)
        ctx.add_init_script(FN_IMG_SPY_JS)
        page = ctx.new_page()
        errs, bad = [], []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(base + idx, wait_until="networkidle")
        page.evaluate("window.__fnMarker = 1")

        def pick(slug, how="slider"):
            t = page.evaluate("""([s, how]) => { const t = performance.now();
              (how === 'older' ? document.querySelector('#fn-main .fn-pn a.pn-older')
                               : document.querySelector('#fn-slider > li[data-entry="' + s + '"] > a.tl-btn')).click();
              return t; }""", [slug, how])
            page.wait_for_function("s => { const a = document.querySelector('#fn-main .fn-read'); return a && a.dataset.entry === s }",
                                   arg=slug, timeout=10000)
            rv = [r for r in page.evaluate("window.__fnReveals") if r["entry"] == slug and r["t"] >= t]
            return t, (rv[0] if rv else None)

        def direct(slug):
            fresh = ctx.new_page()
            fresh.goto(base + note(slug), wait_until="networkidle")
            v = fresh.evaluate(FN_IMG_JS)
            fresh.close()
            return v

        # held-back image (0.8 s, under the limit): revealed only after its decode() resolved, already complete
        img = f"{assets}wodin-desktop.webp"
        DELAY_PATHS[img] = 0.8
        try:
            t, rv = pick("wodin")
        finally:
            DELAY_PATHS.clear()
        page.wait_for_load_state("networkidle")
        decs = [d for d in page.evaluate("window.__fnDecodes") if urlsplit(d[0]).path == img and d[1]]
        if not rv:
            bad.append("wodin: no reveal recorded")
        else:
            if not rv["complete"] or not rv["w"]:
                bad.append(f"wodin: preview image not loaded when the article appeared {rv}")
            if not decs or decs[0][2] > rv["t"]:
                bad.append(f"wodin: no decode() of {img} resolved before the article appeared {decs} {rv}")
            if rv["t"] - t < 700:
                bad.append(f"wodin: article appeared {rv['t'] - t:.0f} ms after the click, before the held-back image")
            if urlsplit(rv["src"]).path != img:
                bad.append(f"wodin: inserted image is {rv['src']}, expected {img}")
        got, want = page.evaluate(FN_IMG_JS), direct("wodin")
        if not got or not want or got[:3] != want[:3]:
            bad.append(f"wodin: swapped image {got} != direct load {want}")
        elif (got[1], got[2]) != (1600, 1000):
            bad.append(f"wodin: natural size {got[1]}x{got[2]}, expected the full 1600x1000 image")

        # Older link and Back/Forward go through the same step: same image URL and size as a direct load
        nxt = page.evaluate("(() => { const a = document.querySelector('#fn-main .fn-pn a.pn-older');"
                            " return a ? new URL(a.href).pathname.replace(/\\/(index\\.html)?$/, '').split('/').pop() : null })()")
        if nxt:
            pick(nxt, "older")
            page.wait_for_load_state("networkidle")
            got, want = page.evaluate(FN_IMG_JS), direct(nxt)
            if got != want:
                bad.append(f"Older -> {nxt}: swapped image {got} != direct load {want}")
        page.go_back()
        page.wait_for_function("() => document.querySelector('#fn-main .fn-read').dataset.entry === 'wodin'")
        page.wait_for_load_state("networkidle")
        got, want = page.evaluate(FN_IMG_JS), direct("wodin")
        if not got or not want or got[:3] != want[:3]:
            bad.append(f"Back -> wodin: swapped image {got} != direct load {want}")

        # an image slower than the limit (3 s) and a missing image: the article still appears, about the limit later
        img = f"{assets}ruin-desktop.webp"
        DELAY_PATHS[img] = 3.0
        try:
            t, rv = pick("ruin")
        finally:
            DELAY_PATHS.clear()
        if not rv or not 1300 <= rv["t"] - t <= 2600:
            bad.append(f"ruin (image held 3 s): article appeared {(rv['t'] - t) if rv else None} ms after the click, "
                       "expected about 1.5 s")
        page.wait_for_load_state("networkidle")
        img = f"{assets}deepr-desktop.webp"
        page.route(f"**{img}", lambda r: r.fulfill(status=404, body=""))
        t, rv = pick("deepr")
        page.unroute(f"**{img}")
        if not rv or rv["t"] - t > 1300:
            bad.append(f"deepr (image 404): article appeared {(rv['t'] - t) if rv else None} ms after the click")
        if not page.evaluate("!!window.__fnMarker"):
            bad.append("full page reload")
        ctx.close()
        check("fn-browser", f"{width}px {label}: switched articles appear only after the preview image is decoded "
              "(held-back image), same image URL and natural size as a direct load (slider, Older, Back); a slow or "
              "missing image does not hold the article back", not bad and not errs, "\n".join(bad + errs))


def pop_ok(p):
    """Floating card: fixed, visible, right of its entry (past the rail's clip edge), inside the viewport."""
    return (p["open"] and p["visible"] and p["position"] == "fixed" and p["h"] > 20
            and p["left"] >= p["btnRight"] - 1 and p["right"] > p["railRight"]
            and p["left"] >= 0 and p["top"] >= 0 and p["right"] <= p["vw"] and p["bottom"] <= p["vh"])
FN_VERTICAL_JS = """() => {
  const tl = document.getElementById('fn-slider'), li = tl.children;
  const a = li[0].getBoundingClientRect(), b = li[1].getBoundingClientRect();
  return getComputedStyle(tl).borderLeftStyle === 'solid'
    && getComputedStyle(li[0], '::before').display !== 'none'
    && getComputedStyle(li[0], '::before').content !== 'none'
    && b.top >= a.bottom - 1 && Math.abs(a.left - b.left) < 1;
}"""


FN_RAIL_FLOW_JS = """() => {
  const r = document.querySelector('.fn-rail'), cs = getComputedStyle(r);
  return {maxHeight: cs.maxHeight, overflowY: cs.overflowY, scrolls: r.scrollHeight > r.clientHeight + 1,
          below: [...document.querySelectorAll('.fn-md > .fn-main')].length};
}"""


def fn_phone_checks(br, base, page, ctx, width, lo, hi, note_ok, wait_note):
    """Phone/tablet accordion (up to 900px): the timeline flows with the page (no box of its own), Enter opens a note
    inline, focus inside the article and the pointer leaving keep it open, and resizing to the two-column layout and
    back keeps the current note."""
    g = f"{width}px:"
    page.goto(base + "/field-notes/wodin/", wait_until="networkidle")
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(300)
    flow = page.evaluate(FN_RAIL_FLOW_JS)
    check("fn-browser", f"{g} phone: the timeline flows with the page (no max-height, no inner scrolling) and nothing "
          "is left in the article area below it", flow == {"maxHeight": "none", "overflowY": "visible", "scrolls": False,
                                                          "below": 0}, str(flow))
    bad = []
    # keyboard: Enter on another entry opens that note inline
    page.evaluate("window.__fnMarker = 1")
    page.locator('#fn-slider > li[data-entry="ruin"] > a.tl-btn').focus()
    page.keyboard.press("Enter")
    wait_note("ruin", "/field-notes/ruin/")
    probs, s = note_ok("ruin", "/field-notes/ruin/")
    if probs:
        bad.append(f"Enter on ruin: {probs}")
    # focus moving into the inline article keeps it open
    page.locator("#fn-main .fn-pn a").first.focus()
    page.wait_for_timeout(300)
    s = page.evaluate(FN_SWAP_JS)
    if s["expandedBtns"] != ["ruin"] or not s["inline"]:
        bad.append(f"focus in the article closed it: {s['expandedBtns']} inline {s['inline']}")
    # resize to the two-column layout: the article goes back beside the slider, previews work; and back again
    page.set_viewport_size({"width": 1280, "height": 900})
    page.wait_for_timeout(400)
    s = page.evaluate(FN_SWAP_JS)
    if not s["besideRail"] or s["expandedLis"] or s["article"] != "ruin" or s["now"] != ["ruin"]:
        bad.append(f"resized to 1280: beside {s['besideRail']} expanded {s['expandedLis']} article {s['article']} now {s['now']}")
    page.locator('#fn-slider > li[data-entry="deepr"] > a.tl-btn').focus()
    page.wait_for_timeout(400)
    pop = page.evaluate(FN_POP_JS, "deepr")
    if not pop_ok(pop):
        bad.append(f"resized to 1280: no floating preview on focus {pop}")
    page.evaluate("document.activeElement.blur()")
    page.set_viewport_size({"width": width, "height": 900})
    page.wait_for_timeout(400)
    s = page.evaluate(FN_SWAP_JS)
    if not s["inline"] or s["expandedBtns"] != ["ruin"] or s["article"] != "ruin" or page.evaluate(FN_ANY_POP_VISIBLE_JS):
        bad.append(f"resized back to {width}: inline {s['inline']} expanded {s['expandedBtns']} article {s['article']}")
    check("fn-browser", f"{g} phone: Enter opens a note inline; focus in the article keeps it open; resizing to two "
          "columns and back keeps the current note (article beside the slider with previews, then inline again)",
          not bad, "\n".join(bad))
    # a narrow window with a mouse: hovering the article and leaving the slider keep it open, and focus stays in it
    mctx = br.new_context(viewport={"width": 800, "height": 900})
    mp = mctx.new_page()
    mp.goto(base + "/field-notes/deepr/", wait_until="networkidle")
    mp.wait_for_timeout(300)
    mp.locator("#fn-main .fn-pn a").first.focus()
    box = mp.locator("#fn-main .fn-read").bounding_box()
    mp.mouse.move(box["x"] + 40, box["y"] + 40); mp.wait_for_timeout(200)
    mp.mouse.move(795, 5); mp.wait_for_timeout(300)
    s = mp.evaluate(FN_SWAP_JS)
    focus_in = mp.evaluate("document.getElementById('fn-main').contains(document.activeElement)")
    mctx.close()
    check("fn-browser", "800px (mouse): the inline article stays open when the pointer leaves, and focus stays in it",
          s["inline"] and s["expandedBtns"] == ["deepr"] and focus_in, f"{s['inline']} {s['expandedBtns']} focus {focus_in}")


# the undated group's heading: what it is and where it sits, next to the entries' own labels
FN_GROUP_JS = """() => {
  const tl = document.getElementById('fn-slider'), g = tl.querySelector(':scope > li.fn-group');
  if (!g) return null;
  const h = g.querySelector('h3'), hs = getComputedStyle(h), b = tl.querySelector(':scope > li[data-entry] b');
  const r = g.getBoundingClientRect(), prev = g.previousElementSibling, next = g.nextElementSibling;
  return {text: h.textContent.trim(), tag: h.tagName, visible: hs.display !== 'none' && hs.visibility === 'visible' && r.height > 0,
          dot: getComputedStyle(g, '::before').content, entry: g.hasAttribute('data-entry'),
          focusable: !!g.querySelector('a,button,[tabindex]') || g.tabIndex >= 0, cursor: getComputedStyle(g).cursor,
          font: hs.fontFamily, labelFont: getComputedStyle(b).fontFamily, labelTransform: getComputedStyle(b).textTransform,
          transform: hs.textTransform, rule: getComputedStyle(g).borderTopStyle,
          prev: prev && prev.dataset.entry, next: next && next.dataset.entry,
          below: !!prev && r.top >= prev.getBoundingClientRect().bottom - 1 && !!next && next.getBoundingClientRect().top >= r.bottom - 1};
}"""


def fn_group_checks(br, base, width, page, ctx, settle, wait_note, note_ok, at_top):
    """The undated group ("More stories coming soon"), below the dated timeline: a heading that is not an entry
    (no dot, no link, not focusable, styled apart from the entries' labels); its notes open in place by click/tap and
    keyboard, its Previous/Next links stay within it, Back/Forward and deep links work, and without JS its links are
    plain links."""
    touch = width <= 600
    g = f"{width}px:"
    fn_html = (ROOT / "field-notes" / "index.html").read_text(encoding="utf-8")
    before, after = fn_html.split(GROUP_LI, 1)
    dated = re.findall(r'<li data-entry="([a-z0-9-]+)"', before)
    undated = re.findall(r'<li data-entry="([a-z0-9-]+)"', after)
    first, second = undated[0], undated[1]
    bad = []
    page.goto(base + "/field-notes/", wait_until="networkidle")
    settle()
    info = page.evaluate(FN_GROUP_JS)
    if not info:
        check("fn-browser", f"{g} the undated group's heading is on the page", False)
        return
    if not (info["text"] == GROUP_LABEL and info["tag"] == "H3" and info["visible"] and info["dot"] in ("none", "normal")
            and not info["entry"] and not info["focusable"] and info["cursor"] != "pointer"
            and info["font"] != info["labelFont"] and info["transform"] == "none" and info["rule"] == "dashed"
            and info["prev"] == dated[-1] and info["next"] == first and info["below"]):
        bad.append(f"heading: {info}")
    # clicking or tapping the heading does nothing
    hl0 = page.evaluate("history.length")
    hd = page.locator("#fn-slider > li.fn-group h3")
    hd.scroll_into_view_if_needed()
    hd.tap() if touch else hd.click()
    page.wait_for_timeout(300)
    if page.evaluate("[location.pathname, history.length]") != ["/field-notes/", hl0]:
        bad.append("clicking the heading navigated")
    # keyboard: Tab goes from the last dated entry straight to the first undated one; Enter opens it in place
    page.evaluate("window.__fnMarker = 1")
    page.locator(f'#fn-slider > li[data-entry="{dated[-1]}"] > a.tl-btn').focus()
    page.keyboard.press("Tab")
    nxt_focus = page.evaluate("(() => { const li = document.activeElement.closest('#fn-slider > li');"
                              " return li ? li.dataset.entry || 'heading' : document.activeElement.tagName })()")
    if nxt_focus != first:
        bad.append(f"Tab from {dated[-1]} went to {nxt_focus}, expected {first}")
    page.keyboard.press("Enter")
    wait_note(first, f"/field-notes/{first}/")
    probs, s = note_ok(first, f"/field-notes/{first}/")
    if probs:
        bad.append(f"Enter on {first}: {probs}")
    pn = page.evaluate("[...document.querySelectorAll('#fn-main .fn-pn a')].map(a => [a.className, a.textContent])")
    if [c for c, _ in pn] != ["pn-next"]:
        bad.append(f"{first}: links {pn}, expected only Next")
    # Next stays within the group; Back and Forward swap in place
    page.locator("#fn-main .fn-pn a.pn-next").click()
    wait_note(second, f"/field-notes/{second}/")
    probs, s = note_ok(second, f"/field-notes/{second}/")
    if probs:
        bad.append(f"Next to {second}: {probs}")
    pn = page.evaluate("[...document.querySelectorAll('#fn-main .fn-pn a')].map(a => a.className)")
    if pn != ["pn-prev", "pn-next"]:
        bad.append(f"{second}: links {pn}, expected Previous and Next")
    page.go_back()
    wait_note(first, f"/field-notes/{first}/")
    probs, s = note_ok(first, f"/field-notes/{first}/")
    if probs:
        bad.append(f"Back to {first}: {probs}")
    page.go_back()
    wait_note(dated[0], "/field-notes/")
    page.go_forward()
    wait_note(first, f"/field-notes/{first}/")
    probs, s = note_ok(first, f"/field-notes/{first}/")
    if probs:
        bad.append(f"Forward to {first}: {probs}")
    # click/tap on an undated entry from a dated note
    page.goto(base + "/field-notes/wodin/", wait_until="networkidle")
    settle()
    page.evaluate("window.__fnMarker = 1")
    last = undated[-1]
    btn = page.locator(f'#fn-slider > li[data-entry="{last}"] > a.tl-btn')
    btn.scroll_into_view_if_needed()
    btn.tap() if touch else btn.click()
    wait_note(last, f"/field-notes/{last}/")
    probs, s = note_ok(last, f"/field-notes/{last}/")
    if probs:
        bad.append(f"{'tap' if touch else 'click'} on {last}: {probs}")
    pn = page.evaluate("[...document.querySelectorAll('#fn-main .fn-pn a')].map(a => a.className)")
    if pn != ["pn-prev"]:
        bad.append(f"{last}: links {pn}, expected only Previous")
    # deep link to an undated note
    page.goto(base + f"/field-notes/{second}/", wait_until="networkidle")
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(400)
    page.evaluate("window.__fnMarker = 1")
    probs, s = note_ok(second, f"/field-notes/{second}/")
    if probs:
        bad.append(f"deep link to {second}: {probs}")
    # the last dated note has no Older link into the group
    page.goto(base + f"/field-notes/{dated[-1]}/", wait_until="networkidle")
    pn = page.evaluate("[...document.querySelectorAll('#fn-main .fn-pn a')].map(a => a.className)")
    if pn != ["pn-newer"]:
        bad.append(f"{dated[-1]}: links {pn}, expected only Newer")
    check("fn-browser", f"{g} \"{GROUP_LABEL}\" is a heading below the dated timeline (no dot, not a link, not focusable, "
          f"styled apart from the entries); its notes open in place by keyboard and {'tap' if touch else 'click'}, "
          f"Previous/Next stay in the group, Back/Forward and deep links work, {at_top}", not bad, "\n".join(bad))
    # without JavaScript: the undated entries and their Next links are plain links
    nctx = br.new_context(viewport={"width": width, "height": 900}, java_script_enabled=False, has_touch=touch,
                          is_mobile=touch)
    np_ = nctx.new_page()
    np_.goto(base + "/field-notes/", wait_until="networkidle")
    np_.locator(f'#fn-slider > li[data-entry="{first}"] > a.tl-btn').click()
    np_.wait_for_url(f"**/field-notes/{first}/", wait_until="networkidle")
    art = np_.locator("#fn-main .fn-read").get_attribute("data-entry")
    np_.locator("#fn-main .fn-pn a.pn-next").click()
    np_.wait_for_url(f"**/field-notes/{second}/", wait_until="networkidle")
    art2 = np_.locator("#fn-main .fn-read").get_attribute("data-entry")
    nctx.close()
    check("fn-browser", f"{g} without JavaScript the undated entries and their Next links are real links",
          art == first and art2 == second, f"{art} {art2}")


def fn_browser_checks(br, base, width):
    """Field Notes slider behaviour: selection navigates, redirects, previews, no page jump."""
    touch = width <= 600
    g = f"{width}px:"
    ctx = br.new_context(viewport={"width": width, "height": 900}, has_touch=touch, is_mobile=touch)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))

    def state():
        return page.evaluate(FN_STATE_JS)

    def settle():
        page.evaluate("document.fonts.ready.then(() => true)")
        page.wait_for_timeout(300)

    lo, hi = HEAD_TOP_RANGE_PHONE if touch else HEAD_TOP_RANGE
    act = "tap" if touch else "click"

    def wait_note(slug, path):
        page.wait_for_function("([s, p]) => location.pathname === p && document.querySelector('#fn-main .fn-read')"
                               " && document.querySelector('#fn-main .fn-read').dataset.entry === s"
                               " && document.querySelector('#fn-slider li.now').dataset.entry === s", arg=[slug, path])
        page.wait_for_timeout(150)

    def note_ok(slug, path, rail_top=None):
        """Swapped page matches the note's own file: article, slider state, metadata, hero heading, header at top."""
        s = page.evaluate(FN_SWAP_JS)
        f = ROOT / path.lstrip("/") / "index.html"
        fp = Page(); fp.feed(f.read_text(encoding="utf-8"))
        want_canon = [l.get("href") for l in fp.links if l.get("rel") == "canonical"]
        own = path != "/field-notes/"
        probs = []
        if not s["marker"]: probs.append("full page reload")
        if s["path"] != path or s["article"] != slug or s["articles"] != 1: probs.append("article/path")
        if touch:
            # phone accordion: the note is open inline under its own entry, which sits near the top
            if s["now"] != [slug] or s["active"] != [slug] or s["open"]:
                probs.append("slider now/active/open")
            if s["expandedLis"] != [slug] or s["expandedBtns"] != [slug]:
                probs.append(f"expanded {s['expandedLis']} aria-expanded {s['expandedBtns']}, expected only {slug}")
            if not s["inline"] or s["mains"] != 1 or s["dupIds"]:
                probs.append(f"article not inline under its entry (inline {s['inline']}, #fn-main x{s['mains']}, "
                             f"duplicate ids {s['dupIds'][:3]})")
            if s["entryTop"] is None or not lo <= s["entryTop"] <= hi + 6:
                probs.append(f"entry top {s['entryTop']} not in {lo}-{hi + 6}")
        else:
            if s["now"] != [slug] or s["active"] != [slug] or s["open"] or s["expanded"]:
                probs.append("slider now/active/open")
            if not s["besideRail"]: probs.append("article pane is not beside the slider")
        if s["current"] != [[slug, "page" if own else "true"]]: probs.append(f"aria-current {s['current']}")
        if s["title"].strip() != fp.title.strip() or s["titles"] != 1: probs.append("title")
        seo = SEO["/field-notes/" if not own else slug]
        if s["title"] != seo[0] or s["meta"].get("description") != seo[1] or s["meta"].get("og:title") != seo[0] \
                or s["meta"].get("og:description") != seo[1]:
            probs.append(f"SEO metadata after switching: {s['title']!r} / {s['meta'].get('description')!r}")
        if s["meta"] != fp.meta: probs.append("meta differs: " + ", ".join(
            sorted(k for k in set(s["meta"]) | set(fp.meta) if s["meta"].get(k) != fp.meta.get(k))))
        if s["canonical"] != want_canon: probs.append(f"canonical {s['canonical']}")
        if s["heroH1"] != (not own) or s["h1s"] != 1: probs.append("hero heading / single h1")
        if not touch and not lo <= s["headTop"] <= hi: probs.append(f"header text top {s['headTop']} not in {lo}-{hi}")
        if not s["nowVisible"]: probs.append("current entry not visible in the slider box")
        if rail_top is not None and abs(s["rail"] - rail_top) > 1: probs.append(f"slider scroll {s['rail']} != {rail_top}")
        return probs, s

    # select three notes with click (mouse) or tap (touch): no reload, article + metadata swapped, the slider keeps
    # its own scroll, the page settles with the Field Notes header at the top
    page.goto(base + "/field-notes/", wait_until="networkidle")
    settle()
    page.evaluate("window.__fnMarker = 1")
    hl0 = page.evaluate("history.length")
    rail0 = page.evaluate("(() => { const r = document.querySelector('.fn-rail');"
                          " r.scrollTop = Math.min(150, r.scrollHeight - r.clientHeight); return r.scrollTop })()")
    # the slider box near the top of the viewport, the header above it (out of view): not at the top yet
    page.evaluate("window.scrollTo(0, document.querySelector('.fn-rail').getBoundingClientRect().top + scrollY - 120)")
    page.wait_for_timeout(200)
    sel_bad, picked = [], []
    for _ in range(3):
        cand = page.evaluate(FN_VISIBLE_JS)
        cand = [c for c in cand if c[0] not in picked]
        if not cand and touch:
            # phone: the open article fills the screen under its entry; the entries above it are a short scroll up
            page.evaluate("window.scrollBy(0, -260)")
            page.wait_for_timeout(200)
            cand = [c for c in page.evaluate(FN_VISIBLE_JS) if c[0] not in picked]
        if not cand and touch:
            # (the open note is long and first in the list: the entries below its article)
            page.evaluate("(() => { const n = document.querySelector('#fn-slider > li.now ~ li[data-entry]');"
                          " if (n) window.scrollTo(0, n.getBoundingClientRect().top + scrollY - 200) })()")
            page.wait_for_timeout(200)
            cand = [c for c in page.evaluate(FN_VISIBLE_JS) if c[0] not in picked]
        if not cand:
            sel_bad.append("no visible slider entry to select"); break
        slug, x, y = cand[0]
        picked.append(slug)
        page.touchscreen.tap(x, y) if touch else page.mouse.click(x, y)
        wait_note(slug, f"/field-notes/{slug}/")
        probs, s = note_ok(slug, f"/field-notes/{slug}/", rail0)
        if probs:
            sel_bad.append(f"{slug}: {probs} {s}")
    hl3 = page.evaluate("history.length")
    if hl3 != hl0 + len(picked):
        sel_bad.append(f"history.length {hl0} -> {hl3} after {len(picked)} selections")
    at_top = "the note opens inline under its entry, entry at the top" if touch else "Field Notes header at the top"
    check("fn-browser", f"{g} {act} on three notes ({', '.join(picked)}) swaps article and metadata without a reload, "
          f"one history entry each, slider scroll kept, {at_top}", not sel_bad, "\n".join(sel_bad))

    # selecting the note already shown: no new history entry
    cur = picked[-1] if picked else "wodin"
    cur_btn = page.locator(f'#fn-slider > li[data-entry="{cur}"] > a.tl-btn')
    cur_btn.tap() if touch else cur_btn.click()
    page.wait_for_timeout(400)
    dup = page.evaluate("[history.length, location.pathname, !!window.__fnMarker]")
    tog = ""
    if touch:
        # phone: tapping the open entry closes its inline article; tapping it again opens it at the top
        closed = page.evaluate(FN_SWAP_JS)
        cur_btn.tap()
        page.wait_for_timeout(400)
        opened = page.evaluate(FN_SWAP_JS)
        dup2 = page.evaluate("[history.length, location.pathname, !!window.__fnMarker]")
        ok_closed = closed["expandedBtns"] == [] and closed["expandedLis"] == [] and not closed["inline"]
        ok_open = (opened["inline"] and opened["expandedBtns"] == [cur] and lo <= opened["entryTop"] <= hi + 6
                   and dup2 == dup)
        if not ok_closed or not ok_open:
            tog = f"closed {closed['expandedBtns']} inline {closed['inline']}; reopened {opened['inline']} " \
                  f"{opened['expandedBtns']} entry top {opened['entryTop']} history {dup2}"
    check("fn-browser", f"{g} selecting the current note again adds no history entry"
          + (" (phone: it closes the inline article, and a second tap opens it again at the top)" if touch else ""),
          dup == [hl3, f"/field-notes/{cur}/", True] and not tog, f"{dup} (history was {hl3}) {tog}")

    # the article's Older link: swapped in place too; the slider box moves only if the new note is outside it
    order = page.evaluate("[...document.querySelectorAll('#fn-slider > li[data-entry]')].map(li => li.dataset.entry)")
    nxt = page.evaluate("(() => { const a = document.querySelector('#fn-main .fn-pn a.pn-older');"
                        " return a ? new URL(a.href).pathname.split('/').filter(Boolean).pop() : null })()")
    pn_bad = []
    if nxt:
        was_inside = page.evaluate(FN_IN_RAIL_JS, nxt)
        rail_b = page.evaluate("document.querySelector('.fn-rail').scrollTop")
        page.locator("#fn-main .fn-pn a.pn-older").click()
        wait_note(nxt, f"/field-notes/{nxt}/")
        probs, s = note_ok(nxt, f"/field-notes/{nxt}/", rail_b if was_inside else None)
        if not was_inside and s["rail"] == rail_b:
            probs.append("new note was outside the slider box but the box did not scroll")
        if page.evaluate("window.scrollX") != 0:
            probs.append("page scrolled sideways")
        if probs:
            pn_bad.append(f"{nxt}: {probs} {s}")
    else:
        pn_bad.append(f"no older note after {cur}")
    check("fn-browser", f"{g} the article's Older link swaps in place; the slider box scrolls only when the new note "
          "is outside it", not pn_bad, "\n".join(pn_bad))

    # Back through every selection to the index, then Forward: swapped in place, header at the top each time
    hist_bad = []
    for slug in list(reversed(picked)):
        page.go_back()
        wait_note(slug, f"/field-notes/{slug}/")
        probs, s = note_ok(slug, f"/field-notes/{slug}/")
        if probs: hist_bad.append(f"Back to {slug}: {probs}")
    page.go_back()
    wait_note(order[0], "/field-notes/")
    probs, s = note_ok(order[0], "/field-notes/")
    if probs: hist_bad.append(f"Back to /field-notes/: {probs} {s}")
    if picked:
        page.go_forward()
        wait_note(picked[0], f"/field-notes/{picked[0]}/")
        probs, s = note_ok(picked[0], f"/field-notes/{picked[0]}/")
        if probs: hist_bad.append(f"Forward to {picked[0]}: {probs}")
    check("fn-browser", f"{g} Back/Forward swap the notes and the index in place with metadata, {at_top}",
          not hist_bad, "\n".join(hist_bad))

    # rapid selections: the latest wins even when an earlier response arrives later; one history entry
    page.goto(base + "/field-notes/", wait_until="networkidle")
    page.evaluate("window.__fnMarker = 1")
    hl0 = page.evaluate("history.length")
    slow, fast = "kitchen-dashboard", "first-flock"
    DELAY_PATHS[f"/field-notes/{slow}/"] = 1.0
    try:
        page.evaluate("""([a, b]) => {
          document.querySelector('#fn-slider > li[data-entry="' + a + '"] > a.tl-btn').click();
          setTimeout(() => document.querySelector('#fn-slider > li[data-entry="' + b + '"] > a.tl-btn').click(), 50);
        }""", [slow, fast])
        wait_note(fast, f"/field-notes/{fast}/")
        page.wait_for_timeout(1500)
    finally:
        DELAY_PATHS.clear()
    probs, s = note_ok(fast, f"/field-notes/{fast}/")
    hl1 = page.evaluate("history.length")
    if hl1 != hl0 + 1:
        probs.append(f"history.length {hl0} -> {hl1}")
    check("fn-browser", f"{g} rapid selections: the latest wins (slow earlier response ignored), one history entry",
          not probs, f"{probs} {s}")

    # modified clicks, middle clicks, target links, other sites' links and downloads are left to the browser
    mod = page.evaluate(FN_MODIFIED_JS)
    check("fn-browser", f"{g} modified/middle clicks, target=_blank, external and download links are not intercepted; "
          "a plain click is", mod == {"ctrl": False, "meta": False, "shift": False, "alt": False, "middle": False,
                                       "blank": False, "external": False, "download": False}, str(mod))

    # an unexpected response falls back to a normal page load of that note
    fb_calls = []

    def fb_route(route):
        fb_calls.append(route.request.resource_type)
        if len(fb_calls) == 1:
            route.fulfill(status=200, content_type="text/plain", body="not a page")
        else:
            route.continue_()
    page.goto(base + "/field-notes/", wait_until="networkidle")
    page.evaluate("window.__fnMarker = 1")
    page.route("**/field-notes/ruin/", fb_route)
    page.locator('#fn-slider > li[data-entry="ruin"] > a.tl-btn').dispatch_event("click")
    page.wait_for_url("**/field-notes/ruin/", wait_until="networkidle")
    page.wait_for_function("!window.__fnMarker && document.querySelector('.fn-read') "
                           "&& document.querySelector('.fn-read').dataset.entry === 'ruin'")
    page.unroute("**/field-notes/ruin/")
    check("fn-browser", f"{g} an unexpected response falls back to a normal page load", len(fb_calls) == 2
          and fb_calls[0] == "fetch" and fb_calls[1] == "document", str(fb_calls))

    if not touch:
        # keyboard: focus opens the preview, Enter opens the note page
        page.goto(base + "/field-notes/", wait_until="networkidle")
        settle()
        before = page.evaluate(FN_ITEMS_JS)
        page.locator('#fn-slider > li[data-entry="vrp-offer-modeler"] > a.tl-btn').focus()
        page.wait_for_timeout(400)
        foc = state()
        fpop = page.evaluate(FN_POP_JS, "vrp-offer-modeler")
        after = page.evaluate(FN_ITEMS_JS)
        page.keyboard.press("Escape"); page.wait_for_timeout(300)
        esc_closed = state()["open"] is None and not page.evaluate(FN_ANY_POP_VISIBLE_JS)
        page.locator('#fn-slider > li[data-entry="vrp-offer-modeler"] > a.tl-btn').focus()
        page.wait_for_timeout(300)
        page.keyboard.press("Enter")
        page.wait_for_url("**/field-notes/vrp-offer-modeler/", wait_until="networkidle")
        ent = state()
        check("fn-browser", f"{g} keyboard focus opens the floating preview card, Escape closes it, Enter opens the note page",
              foc["open"] == "vrp-offer-modeler" and pop_ok(fpop) and esc_closed
              and ent["active"] == ent["article"] == "vrp-offer-modeler", f"{foc}\n{fpop}\nesc {esc_closed}\n{ent}")
        check("fn-browser", f"{g} keyboard focus preview does not move the slider items", before == after,
              f"{before}\n{after}")
        # hover opens the card to the right of the entry; leaving returns to the current note
        page.goto(base + "/field-notes/wodin/", wait_until="networkidle")
        settle()
        before = page.evaluate(FN_ITEMS_JS)
        hov = page.locator('#fn-slider > li[data-entry="starship-fleet-tracker"] > a.tl-btn')
        hov.hover(position={"x": 20, "y": 10}); page.wait_for_timeout(250)
        hov.hover(position={"x": 30, "y": 12}); page.wait_for_timeout(450)
        pop = page.evaluate(FN_POP_JS, "starship-fleet-tracker")
        mid = page.evaluate(FN_ITEMS_JS)
        page.mouse.move(width - 5, 5); page.wait_for_timeout(300)
        back = state()
        gone = not page.evaluate(FN_ANY_POP_VISIBLE_JS)
        check("fn-browser", f"{g} hover floats the preview card right of the entry, over the article, inside the viewport; "
              "mouseleave closes it", pop_ok(pop) and back["active"] == "wodin" and back["open"] is None and gone,
              f"{pop}\n{back}\ngone {gone}")
        check("fn-browser", f"{g} hover preview does not move the slider items", before == mid, f"{before}\n{mid}")
        # entries near the top and the bottom of the slider: the card is clamped inside the viewport
        clamp_bad = []
        for vh in (900, 600):
            page.set_viewport_size({"width": width, "height": vh})
            page.goto(base + "/field-notes/", wait_until="networkidle")
            settle()
            for slug in (order[0], order[-1]):
                page.locator(f'#fn-slider > li[data-entry="{slug}"] > a.tl-btn').focus()
                page.wait_for_timeout(400)
                p = page.evaluate(FN_POP_JS, slug)
                if not pop_ok(p):
                    clamp_bad.append(f"{vh}px tall, {slug}: {p}")
            page.evaluate("document.activeElement.blur()")
            page.mouse.move(width - 5, 5)
        page.set_viewport_size({"width": width, "height": 900})
        check("fn-browser", f"{g} preview cards for the first and last entries stay inside the viewport (900 and 600px tall)",
              not clamp_bad, "\n".join(clamp_bad))
    else:
        # phone/touch: no floating card, even on keyboard focus, and nothing in the list moves
        page.goto(base + "/field-notes/", wait_until="networkidle")
        settle()
        before = page.evaluate(FN_ITEMS_JS)
        page.locator('#fn-slider > li[data-entry="wodin"] > a.tl-btn').focus()
        page.wait_for_timeout(400)
        after = page.evaluate(FN_ITEMS_JS)
        shown = page.evaluate(FN_ANY_POP_VISIBLE_JS)
        check("fn-browser", f"{g} no preview pop-up on phone (tap opens the note) and focus does not move the slider items",
              not shown and before == after, f"shown {shown}\n{before}\n{after}")
        fn_phone_checks(br, base, page, ctx, width, lo, hi, note_ok, wait_note)

    # old hash links: replaced by the note page (Back skips the hash URL); unknown hashes stay
    page.goto(base + "/about/", wait_until="networkidle")
    try:
        page.goto(base + "/field-notes/#wodin", wait_until="commit")
    except Exception:
        pass
    page.wait_for_url("**/field-notes/wodin/", wait_until="networkidle")
    r1 = state()
    page.go_back(wait_until="networkidle")
    r2 = page.evaluate("location.pathname")
    page.goto(base + "/field-notes/#no-such-note", wait_until="networkidle")
    page.wait_for_timeout(300)
    r3 = state()
    ok = (r1["path"] == "/field-notes/wodin/" and r1["active"] == "wodin" and r2 == "/about/"
          and r3["path"] == "/field-notes/" and r3["article"] == "starship-fleet-tracker")
    check("fn-browser", f"{g} /field-notes/#wodin is replaced by /field-notes/wodin/ (Back skips it); unknown hash stays",
          ok, f"{r1}\n{r2}\n{r3}")

    # direct loads: /field-notes/ stays at the top; note pages (and the old #slug redirect) land with the Field Notes
    # header at the top; another in-page anchor in the URL is respected; the current entry is visible in the slider
    bad = []
    for u, want in (("/field-notes/", "starship-fleet-tracker"), ("/field-notes/wodin/", "wodin"),
                    ("/field-notes/dramatic-pause/", "dramatic-pause"), ("/field-notes/#ruin", "ruin"),
                    ("/field-notes/wodin/#contact", "wodin")):
        p2 = ctx.new_page()
        p2.goto(base + u, wait_until="networkidle")
        if "#ruin" in u:
            p2.wait_for_url("**/field-notes/ruin/", wait_until="networkidle")
        p2.evaluate("document.fonts.ready.then(() => true)")
        p2.wait_for_timeout(400)
        s = p2.evaluate(FN_STATE_JS)
        sw = p2.evaluate(FN_SWAP_JS)
        # what lands at the top: the Field Notes header (desktop) or the note's own entry, opened inline (phone)
        top = sw["entryTop"] if touch else sw["headTop"]
        if s["now"] != want or s["article"] != want or not s["nowVisible"]:
            bad.append(f"{u}: {s}")
        elif touch and (not sw["inline"] or sw["expandedBtns"] != [want] or sw["dupIds"]):
            bad.append(f"{u}: phone: not opened inline under its entry {sw['inline']} {sw['expandedBtns']} {sw['dupIds'][:3]}")
        elif u == "/field-notes/" and s["scrollY"] != 0:
            bad.append(f"{u}: index not at the top, scrollY {s['scrollY']}")
        elif u.endswith("#contact"):
            c = p2.evaluate("[document.getElementById('contact').getBoundingClientRect().top, scrollY,"
                            " document.documentElement.scrollHeight - innerHeight]")
            if not (abs(c[0]) <= 2 or c[1] >= c[2] - 2) or lo <= top <= hi:
                bad.append(f"{u}: #contact not respected {c}, header/entry top {top}")
        elif u != "/field-notes/" and not lo <= top <= (hi + 6 if touch else hi):
            bad.append(f"{u}: {'entry' if touch else 'header text'} top {top} not in {lo}-{hi}")
        p2.close()
    # the main navigation's Field Notes link from a note page opens the index at the top
    p2 = ctx.new_page()
    p2.goto(base + "/field-notes/wodin/", wait_until="networkidle")
    p2.locator('nav.navlinks a[href="/field-notes/"]').click()
    p2.wait_for_url("**/field-notes/", wait_until="networkidle")
    p2.wait_for_timeout(400)
    ny = p2.evaluate("scrollY")
    if ny != 0:
        bad.append(f"main nav -> /field-notes/: scrollY {ny}")
    p2.close()
    check("fn-browser", f"{g} deep links and the #slug redirect land with the {at_top.replace('the note opens', 'note open')}; "
          "/field-notes/ (direct or from the main nav) stays at the top; other #anchors respected", not bad, "\n".join(bad))

    # without JavaScript the slider entries are plain links to the note pages
    nctx = br.new_context(viewport={"width": width, "height": 900}, java_script_enabled=False, has_touch=touch,
                          is_mobile=touch)
    np_ = nctx.new_page()
    np_.goto(base + "/field-notes/", wait_until="networkidle")
    np_.locator('#fn-slider > li[data-entry="deepr"] > a.tl-btn').click()
    np_.wait_for_url("**/field-notes/deepr/", wait_until="networkidle")
    nojs_art = np_.locator("#fn-main .fn-read").get_attribute("data-entry")
    np_.locator("#fn-main .fn-pn a.pn-older").click()
    np_.wait_for_load_state("networkidle")
    nojs_next = np_.url
    nctx.close()
    check("fn-browser", f"{g} without JavaScript the slider and Older links are real links to the note pages",
          nojs_art == "deepr" and nojs_next.endswith("/field-notes/first-flock/"), f"{nojs_art} {nojs_next}")

    fn_group_checks(br, base, width, page, ctx, settle, wait_note, note_ok, at_top)

    page.goto(base + "/field-notes/", wait_until="networkidle")
    check("fn-browser", f"{g} slider is a vertical timeline with the line and dots", page.evaluate(FN_VERTICAL_JS))
    check("fn-browser", f"{g} no script errors during the Field Notes checks", not errs, "\n".join(errs))
    ctx.close()


# Page-start spacing: gap from the bottom of the hero (or, on pages without a hero, the nav)
# to the first content, and the left edge of that content.
MEASURE_JS = """() => {
  const main = document.querySelector('main');
  const hero = main.querySelector('.hero');
  const nav = document.querySelector('header.nav');
  const ref = (hero || nav).getBoundingClientRect().bottom;
  const tw = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  let n, el = null;
  while ((n = tw.nextNode())) {
    if (!n.textContent.trim() || (hero && hero.contains(n))) continue;
    el = n.parentElement;
    while (getComputedStyle(el).display.startsWith('inline')) el = el.parentElement;
    break;
  }
  const r = el.getBoundingClientRect();
  const side = document.querySelector('.fn-side');
  const pillars = [...document.querySelectorAll('.pillars > .pillar')].map(p => {
    const b = p.getBoundingClientRect(), l = p.querySelector('.proof-link');
    return {top: b.top, h: b.height, linkGap: l ? b.bottom - l.getBoundingClientRect().bottom : null};
  });
  // hero text: top of its first line and bottom of its last line (text line boxes), and the
  // distance from that last line to the first content text line below the hero
  let heroDist = null, heroTextTop = null;
  if (hero) {
    const rng = document.createRange();
    let top = Infinity, bottom = -Infinity, t;
    const hw = document.createTreeWalker(hero, NodeFilter.SHOW_TEXT);
    while ((t = hw.nextNode())) {
      if (!t.textContent.trim()) continue;
      rng.selectNodeContents(t);
      for (const b of rng.getClientRects()) { top = Math.min(top, b.top); bottom = Math.max(bottom, b.bottom); }
    }
    rng.selectNodeContents(n);
    heroDist = rng.getClientRects()[0].top - bottom;
    heroTextTop = top;
  }
  // the hero box and where its text starts (page coordinates), and the contact footer's padding and inner gaps
  let heroBox = null;
  if (hero) {
    const b = hero.getBoundingClientRect(), w = hero.querySelector('.wrap'), cs = getComputedStyle(w);
    const t = e => Math.round((e.getBoundingClientRect().top + scrollY) * 10) / 10;
    heroBox = {top: Math.round((b.top + scrollY) * 10) / 10, h: Math.round(b.height * 10) / 10, left: b.left, w: b.width,
               eyebrow: t(hero.querySelector('.eyebrow')), title: t(hero.querySelector('h1, .hero-h1')),
               pad: [cs.paddingTop, cs.paddingBottom]};
  }
  const cw = document.querySelector('#contact .wrap'), ccs = getComputedStyle(cw);
  const px = (s, k) => { const e = cw.querySelector(s); return e ? parseFloat(getComputedStyle(e)[k]) : null; };
  const contact = {pt: parseFloat(ccs.paddingTop), pb: parseFloat(ccs.paddingBottom),
                   gaps: [px(':scope > .eyebrow', 'marginBottom'), px('h2', 'marginBottom'), px('h2 + p', 'marginBottom'),
                          px('.foot-next', 'marginBottom'), px('.contact-copy', 'marginTop')],
                   last: cw.lastElementChild && cw.lastElementChild.className};
  return {gap: r.top - ref, left: r.left, top: r.top,
          side: side ? side.getBoundingClientRect().top : null, pillars,
          heroDist, heroTextTop, navBottom: nav.getBoundingClientRect().bottom, heroBox, contact};
}"""
LAYOUT_PAGES = ("/", "/field-notes/", "/about/", "/field-notes/wodin/", "/404.html")
LAYOUT_WIDTHS = (1440, 1280, 1100, 1024, 1000, 900, 760, 601, 600, 480, 390, 360, 320)
HERO_PAGES = ("/", "/field-notes/", "/about/", "/field-notes/wodin/")  # common hero (target ~56px / ~40px)
HERO_DIST_DESKTOP = (48, 64)
HERO_DIST_PHONE = (36, 48)


def layout_checks(br, base):
    gap_bad, left_bad, side_bad, hero_bad, nav_bad, pil_bad, report = [], [], [], [], [], [], {}
    same_bad, contact_bad = [], []
    for width in LAYOUT_WIDTHS:
        want = 20 if width <= 600 else 28
        ctx = br.new_context(viewport={"width": width, "height": 900})
        m = {}
        for u in LAYOUT_PAGES:
            page = ctx.new_page()
            page.goto(base + u, wait_until="networkidle")
            page.evaluate("document.fonts.ready.then(() => true)")
            m[u] = page.evaluate(MEASURE_JS)
            page.close()
        ctx.close()
        report[width] = m
        for u, v in m.items():
            if abs(v["gap"] - want) > 1:
                gap_bad.append(f"{width}px {u}: gap {v['gap']:.1f} != {want}")
        lefts = {u: m[u]["left"] for u in ("/", "/field-notes/", "/about/", "/field-notes/wodin/", "/404.html")}
        if max(lefts.values()) - min(lefts.values()) > 0.5:
            left_bad.append(f"{width}px: " + ", ".join(f"{u} x={x:.1f}" for u, x in lefts.items()))
        if width > 1000 and abs(m["/"]["side"] - m["/"]["top"]) > 1:
            side_bad.append(f"{width}px: sidebar top {m['/']['side']:.1f} != main top {m['/']['top']:.1f}")
        pil = m["/"]["pillars"]
        gaps = [p["linkGap"] for p in pil]
        if len(pil) != 3 or None in gaps or max(gaps) - min(gaps) > 1:
            pil_bad.append(f"{width}px: proof links not aligned at the card bottom {pil}")
        elif width > 760 and (max(p["h"] for p in pil) - min(p["h"] for p in pil) > 1
                              or max(p["top"] for p in pil) - min(p["top"] for p in pil) > 1):
            pil_bad.append(f"{width}px: pillar cards not equal height in one row {pil}")
        lo, hi = HERO_DIST_PHONE if width <= 600 else HERO_DIST_DESKTOP
        # one hero size: same box, padding and eyebrow/title positions on every hero page
        boxes = {u: m[u]["heroBox"] for u in HERO_PAGES}
        ref = boxes["/field-notes/"]
        for u, b in boxes.items():
            if not b or not ref or any(abs(b[k] - ref[k]) > 0.5 for k in ("top", "h", "left", "w", "eyebrow", "title")) \
                    or b["pad"] != ref["pad"]:
                same_bad.append(f"{width}px {u}: {b} != /field-notes/ {ref}")
        # contact footer: 44px top and bottom (30px phone), tight inner gaps, the copyright last
        want_pad = 30 if width <= 600 else 44
        for u, v in m.items():
            c = v["contact"]
            if abs(c["pt"] - want_pad) > 0.5 or abs(c["pb"] - want_pad) > 0.5 or None in c["gaps"] \
                    or max(c["gaps"]) > 19 or c["last"] != "contact-copy":
                contact_bad.append(f"{width}px {u}: {c}")
        for u in HERO_PAGES:
            v = m[u]
            if v["heroDist"] is None:
                hero_bad.append(f"{width}px {u}: no hero"); continue
            # home has no offer line: in the same hero box its last line sits higher by that line's height, so its
            # distance is the other pages' plus that difference (checked through the shared box above)
            if u == "/":
                if not lo <= v["heroDist"] <= hi + 80:
                    hero_bad.append(f"{width}px {u}: last hero line to first content {v['heroDist']:.1f} not in {lo}-{hi + 80}")
            elif not lo <= v["heroDist"] <= hi:
                hero_bad.append(f"{width}px {u}: last hero line to first content {v['heroDist']:.1f} not in {lo}-{hi}")
            if v["heroTextTop"] < v["navBottom"]:
                nav_bad.append(f"{width}px {u}: hero text top {v['heroTextTop']:.1f} < nav bottom {v['navBottom']:.1f}")
        for u in LAYOUT_PAGES:
            if u not in HERO_PAGES and m[u]["heroDist"] is not None:
                hero_bad.append(f"{width}px {u}: unexpected hero")
    for w in (1280, 390):
        print(f"layout {w}px: " + ", ".join(f"{u} gap {v['gap']:.1f} x {v['left']:.1f}" for u, v in report[w].items()))
    for w in (1440, 1280, 1024, 390):
        print(f"hero {w}px: " + ", ".join(f"{u} text->content {report[w][u]['heroDist']:.1f} height "
                                          f"{report[w][u]['heroBox']['h']}" for u in HERO_PAGES))
    for w in (1280, 390):
        print(f"contact {w}px: " + ", ".join(f"{u} {report[w][u]['contact']['pt']:.0f}/{report[w][u]['contact']['pb']:.0f}"
                                             for u in LAYOUT_PAGES))
    check("layout", f"one hero size: hero box, padding, eyebrow and title positions identical on {len(HERO_PAGES)} hero "
          f"pages at {len(LAYOUT_WIDTHS)} widths", not same_bad, "\n".join(same_bad))
    check("layout", f"contact footer padding 44px desktop / 30px phone, inner gaps at most 19px, copyright last "
          f"({len(LAYOUT_PAGES)} pages x {len(LAYOUT_WIDTHS)} widths)", not contact_bad, "\n".join(contact_bad))
    check("layout", f"last hero line to first content is {HERO_DIST_DESKTOP[0]}-{HERO_DIST_DESKTOP[1]}px desktop, "
          f"{HERO_DIST_PHONE[0]}-{HERO_DIST_PHONE[1]}px phone ({len(HERO_PAGES)} hero pages x {len(LAYOUT_WIDTHS)} widths)",
          not hero_bad, "\n".join(hero_bad))
    check("layout", "hero text starts below the navigation at every width", not nav_bad, "\n".join(nav_bad))
    check("layout", f"gap below hero/nav is 28px desktop, 20px phone ({len(LAYOUT_PAGES)} pages x {len(LAYOUT_WIDTHS)} widths)",
          not gap_bad, "\n".join(gap_bad))
    check("layout", "home content left edge matches Field Notes, a note page, About and 404 at every width",
          not left_bad, "\n".join(left_bad))
    check("layout", "desktop home sidebar card and main column start at the same height", not side_bad, "\n".join(side_bad))
    check("layout", f"home pillar cards equal height in a row with the proof link at the bottom ({len(LAYOUT_WIDTHS)} widths)",
          not pil_bad, "\n".join(pil_bad))


if __name__ == "__main__":
    sys.exit(main())
