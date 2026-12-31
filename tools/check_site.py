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
    (one paragraph, exactly one proof link each); the Field Notes sidebar lists only the five written notes
  * feed.xml and sitemap.xml parse and contain only absolute https://beachmonkey.ai URLs
  * every slider entry has its article page, OG image, feed item and sitemap entry
Browser checks (headless Microsoft Edge via Playwright, served over a local HTTP server)
  * console errors, failed requests (excluding /explore/), horizontal overflow at 1280 and 390
  * Field Notes: click (1280), tap (390, touch) and Enter open the note's own page with that entry
    active and its article shown; Back/Forward work; /field-notes/#<slug> is replaced by the note page
    (Back skips it), unknown hashes stay; hover and keyboard focus open the preview as a fixed card
    floating right of the entry (outside the rail's clip), inside the viewport for the first and last
    entries, without moving the slider items; Escape/mouseleave close it; no pop-up on phone; vertical
    timeline on phone; deep links and /field-notes/ load at scrollY 0 with the active entry visible
    inside the slider box
  * every custom scroll area (overflow auto/scroll) has the thin teal scrollbar (webkit + Firefox rules)
  * page-start spacing from 320 to 1440px: 28px (desktop) / 20px (<=600px) from the hero, or the nav
    on article pages and 404, to the first content; home content left edge matches the other pages;
    desktop home sidebar card starts level with the main column; home pillar cards are equal height
    in a row with the proof link at the bottom
  * hero pages (home, Field Notes, a note page, About): last hero text line to the first content is 48-64px
    desktop / 36-48px phone, and the hero text starts below the navigation
"""
import functools
import html
import http.server
import re
import sys
import threading
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://beachmonkey.ai"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EXTERNAL_PATHS = ("/explore/",)  # served by another repo on the same domain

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

    # ---------------- home metadata matches production
    home = pages[ROOT / "index.html"]
    check("metadata", "home keeps production title/description",
          home.title == "Odin Anderson — Turning edge cases into mechanisms · Beach Monkey"
          and home.meta.get("description", "").startswith("Designing agentic systems to enhance and amplify your business."))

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
    want_notes = [("strong-period", "December 18, 2026", "Strong, Period", "Starting Strength Training for Men Over 50"),
                  ("starship-fleet-tracker", "December 5, 2026", "Starship Fleet Tracker", "A Starship View You Can Trust"),
                  ("wodin", "September 14, 2026", "WODin", "A Workout App With No Server"),
                  ("galactic-colonization-simulator", "September 3, 2026", "Galactic Colonization Simulator",
                   "So Where Is Everybody?"),
                  ("vrp-offer-modeler", "May 5, 2026", "VRP Offer Modeler", "Is the Package Enough?")]
    notes = re.findall(r'<a class="sb-item uniform" href="/field-notes/([a-z0-9-]+)/"><span class="sb-text">'
                       r'<span class="sb-when">([^<]+)</span><span class="sb-title">([^<]+)</span>'
                       r'<span class="sb-teaser">([^<]+)</span></span></a>', side_t)
    check("home", "Field Notes sidebar lists only the five written notes (date, title, subtitle), no tags",
          notes == want_notes and side_t.count('class="sb-item') == 5 and 'class="tag' not in side_t
          and "Coming soon" not in side_t and "progress-not-peaks" not in side_t
          and '<a class="rail-more" href="/field-notes/">All Field Notes →</a>' in side_t,
          f"got {notes}")

    # ---------------- feed / sitemap
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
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
    prob = []
    for i, slug in enumerate(order):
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
        if i > 0 and f"/field-notes/{order[i-1]}/" not in refs:
            prob.append(f"{slug}: no newer link")
        if i < len(order) - 1 and f"/field-notes/{order[i+1]}/" not in refs:
            prob.append(f"{slug}: no older link")
    check("articles", f"{len(order)} slider entries have article pages, OG images, permalinks, prev/next", not prob, "\n".join(prob))
    check("articles", "feed.xml order == slider order", links == [f"{SITE}/field-notes/{s}/" for s in order])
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
                       r'<div aria-label="[^"]*" class="tl-pop" id="fnp-\1" role="region"><div><h4>[^<]+</h4><p>[^<]+</p></div></div>\s*</li>')
    js_need = ("getElementById('fn-slider')", "addEventListener('mousemove'", "Date.now()-lastScroll>150",
               "addEventListener('pointerdown'", "addEventListener('focus'", "addEventListener('mouseleave'",
               "addEventListener('focusout'", "e.key==='Escape'", "(hover:hover) and (pointer:fine)",
               "classList.toggle('open',on&&open)", "setAttribute('aria-expanded'")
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
        if [x[0] for x in lis] != order or len(re.findall(r"<li\b", ol.group(1))) != len(order):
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
        sb_need = (".fn-rail::-webkit-scrollbar{width:6px", ".fn-rail::-webkit-scrollbar-track{background:transparent}",
                   ".fn-rail::-webkit-scrollbar-thumb{background:rgba(94,234,212,.45);border-radius:999px}",
                   "@supports not selector(::-webkit-scrollbar){.fn-rail{scrollbar-width:thin;scrollbar-color:")
        sb_miss = [k for k in sb_need if k not in style]
        if sb_miss:
            css_bad.append(f"{u}: themed scrollbar rules missing {sb_miss}")
        js = "".join(re.findall(r"<script>(.*?)</script>", t, re.S))
        js_miss = [k for k in js_need if k not in js]
        if js_miss:
            js_bad.append(f"{u}: script lacks {js_miss}")
        if "scrollIntoView" in t or "window.scrollTo" in t or ".preventDefault()" in js:
            js_bad.append(f"{u}: scrollIntoView / window.scrollTo / preventDefault in the page")
    check("slider", f"slider markup is the career component on {len(fn_pages)} Field Notes pages "
          "(ol.timeline > li > a.tl-btn link with <b> label + .tl-pop)", not markup_bad, "\n".join(markup_bad))
    check("slider", f"career timeline CSS rules present verbatim ({len(career_rules)} rules, no left-floating card); "
          "fixed right-floating preview card, hidden on phone; thin teal scrollbar on the slider box",
          not css_bad, "\n".join(css_bad))
    check("slider", "career interaction script (hover+scroll guard, focus, tap, mouseleave/focusout/Escape), no page scrolling",
          not js_bad, "\n".join(js_bad))
    sa_bad, n_sa = [], 0
    for f in html_files:
        st = "".join(re.findall(r"<style>(.*?)</style>", f.read_text(encoding="utf-8"), re.S))
        for sel in re.findall(r"(?:^|[}\s])([.#][\w-]+)\{[^}]*overflow(?:-[xy])?:(?:auto|scroll)", st):
            n_sa += 1
            if f"{sel}::-webkit-scrollbar-thumb{{" not in st or f"{sel}{{scrollbar-width:thin;" not in st:
                sa_bad.append(f"{f.relative_to(ROOT).as_posix()}: {sel}")
    check("slider", f"every custom scroll area has the thin themed scrollbar ({n_sa} in {len(html_files)} pages)",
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


def browser_checks(urls):
    from playwright.sync_api import sync_playwright

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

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
            ctx = br.new_context(viewport={"width": width, "height": 900})
            # unknown URL is served the branded 404
            page = ctx.new_page()
            resp = page.goto(base + "/no/such/page/", wait_until="networkidle")
            nf = resp.status == 404 and "out of orbit" in page.content() and page.evaluate(
                "getComputedStyle(document.querySelector('.lost h1')).fontFamily").lstrip('"').startswith("Orbitron")
            page.close()
            ctx.close()
            check("browser", f"{width}px: console errors ({len(urls)} pages)", not errs, "\n".join(errs))
            check("browser", f"{width}px: failed requests", not fails, "\n".join(fails))
            check("browser", f"{width}px: horizontal overflow", not over, "\n".join(over))
            check("browser", f"{width}px: unknown nested URL gets styled 404", nf)
        layout_checks(br, base)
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

    # select with click (mouse) or tap (touch) -> the note's own page, then Back / Forward
    page.goto(base + "/field-notes/", wait_until="networkidle")
    btn = page.locator('#fn-slider > li[data-entry="wodin"] > a.tl-btn')
    btn.tap() if touch else btn.click()
    page.wait_for_url("**/field-notes/wodin/", wait_until="networkidle")
    s1 = state()
    page.go_back(wait_until="networkidle"); s2 = state()
    page.go_forward(wait_until="networkidle"); s3 = state()
    ok = (s1["path"] == "/field-notes/wodin/" and s1["active"] == s1["now"] == s1["article"] == "wodin"
          and s2["path"] == "/field-notes/" and s2["active"] == s2["article"] == "progress-not-peaks"
          and s3["path"] == "/field-notes/wodin/" and s3["article"] == "wodin")
    check("fn-browser", f"{g} {'tap' if touch else 'click'} opens /field-notes/wodin/ with wodin active; Back/Forward work",
          ok, f"{s1}\n{s2}\n{s3}")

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
        page.goto(base + "/field-notes/strong-period/", wait_until="networkidle")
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
              "mouseleave closes it", pop_ok(pop) and back["active"] == "strong-period" and back["open"] is None and gone,
              f"{pop}\n{back}\ngone {gone}")
        check("fn-browser", f"{g} hover preview does not move the slider items", before == mid, f"{before}\n{mid}")
        # entries near the top and the bottom of the slider: the card is clamped inside the viewport
        clamp_bad = []
        for vh in (900, 600):
            page.set_viewport_size({"width": width, "height": vh})
            page.goto(base + "/field-notes/", wait_until="networkidle")
            settle()
            for slug in ("progress-not-peaks", "dramatic-pause"):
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
          and r3["path"] == "/field-notes/" and r3["article"] == "progress-not-peaks")
    check("fn-browser", f"{g} /field-notes/#wodin is replaced by /field-notes/wodin/ (Back skips it); unknown hash stays",
          ok, f"{r1}\n{r2}\n{r3}")

    # no page jump on load; the current entry is visible inside the slider box
    bad = []
    for u, want in (("/field-notes/", "progress-not-peaks"), ("/field-notes/wodin/", "wodin"),
                    ("/field-notes/dramatic-pause/", "dramatic-pause")):
        p2 = ctx.new_page()
        p2.goto(base + u, wait_until="networkidle")
        p2.evaluate("document.fonts.ready.then(() => true)")
        p2.wait_for_timeout(400)
        s = p2.evaluate(FN_STATE_JS)
        if s["scrollY"] != 0 or s["now"] != want or s["article"] != want or not s["nowVisible"]:
            bad.append(f"{u}: {s}")
        p2.close()
    check("fn-browser", f"{g} /field-notes/ and note pages load at scrollY 0 with the current entry visible in the slider",
          not bad, "\n".join(bad))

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
  return {gap: r.top - ref, left: r.left, top: r.top,
          side: side ? side.getBoundingClientRect().top : null, pillars,
          heroDist, heroTextTop, navBottom: nav.getBoundingClientRect().bottom};
}"""
LAYOUT_PAGES = ("/", "/field-notes/", "/about/", "/field-notes/wodin/", "/404.html")
LAYOUT_WIDTHS = (1440, 1280, 1100, 1024, 1000, 900, 760, 601, 600, 480, 390, 360, 320)
HERO_PAGES = ("/", "/field-notes/", "/about/", "/field-notes/wodin/")  # common hero (target ~56px / ~40px)
HERO_DIST_DESKTOP = (48, 64)
HERO_DIST_PHONE = (36, 48)


def layout_checks(br, base):
    gap_bad, left_bad, side_bad, hero_bad, nav_bad, pil_bad, report = [], [], [], [], [], [], {}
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
        for u in HERO_PAGES:
            v = m[u]
            if v["heroDist"] is None:
                hero_bad.append(f"{width}px {u}: no hero"); continue
            if not lo <= v["heroDist"] <= hi:
                hero_bad.append(f"{width}px {u}: last hero line to first content {v['heroDist']:.1f} not in {lo}-{hi}")
            if v["heroTextTop"] < v["navBottom"]:
                nav_bad.append(f"{width}px {u}: hero text top {v['heroTextTop']:.1f} < nav bottom {v['navBottom']:.1f}")
        for u in LAYOUT_PAGES:
            if u not in HERO_PAGES and m[u]["heroDist"] is not None:
                hero_bad.append(f"{width}px {u}: unexpected hero")
    for w in (1280, 390):
        print(f"layout {w}px: " + ", ".join(f"{u} gap {v['gap']:.1f} x {v['left']:.1f}" for u, v in report[w].items()))
    for w in (1440, 1280, 1024, 390):
        print(f"hero {w}px: " + ", ".join(f"{u} text->content {report[w][u]['heroDist']:.1f}" for u in HERO_PAGES))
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
