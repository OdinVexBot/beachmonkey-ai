"""Site checks for beachmonkey.ai (the repo has no test suite).

Usage:  python tools/check_site.py [--no-browser]

Static checks
  * every internal href/src/srcset (and CSS url()) resolves to a file in the repo,
    including #fragments (must match an id on the target page; /field-notes/#<slug>
    is a JS deep link and must match a slider data-entry)
  * /explore/ is allowed without a local file: the live Explore app is served from its
    own repository at that path
  * no demo traces ("Demo", demo-tag/toast, mockup, placeholder, noindex outside 404.html)
  * no "BeachMonkey.AI", no .ttf references
  * required metadata on every page
  * feed.xml and sitemap.xml parse and contain only absolute https://beachmonkey.ai URLs
  * every slider entry has its article page, OG image, feed item and sitemap entry
Browser checks (headless Microsoft Edge via Playwright, served over a local HTTP server)
  * console errors, failed requests (excluding /explore/), horizontal overflow at 1280 and 390
  * page-start spacing from 320 to 1440px: 28px (desktop) / 20px (<=600px) from the hero, or the nav
    on article pages and 404, to the first content; home content left edge matches the other pages;
    desktop home sidebar starts level with the main column
  * hero pages (home, Field Notes, About): last hero text line to the first content is 48-64px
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
    order = re.findall(r'<li data-entry="([a-z0-9-]+)">', fn_html)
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
            # hash deep link on the slider selects the entry and scrolls to the article
            page = ctx.new_page()
            page.goto(base + "/field-notes/#wodin", wait_until="networkidle")
            deep = page.evaluate("""() => { const a = document.getElementById('article-wodin');
                return !a.hidden && document.querySelector('#fn-slider > li.active').dataset.entry === 'wodin'
                       && window.scrollY > 200; }""")
            page.close()
            # without a hash, selecting the first slider entry must not scroll the page
            top0 = True
            if width == 390:
                page = ctx.new_page()
                page.goto(base + "/field-notes/", wait_until="networkidle")
                page.evaluate("document.fonts.ready.then(() => true)")
                top0 = page.evaluate("window.scrollY") == 0
                page.close()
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
            check("browser", f"{width}px: /field-notes/#wodin selects and scrolls to the entry", deep)
            if width == 390:
                check("browser", f"{width}px: /field-notes/ without a hash stays at scrollY 0", top0)
            check("browser", f"{width}px: unknown nested URL gets styled 404", nf)
        layout_checks(br, base)
        br.close()
    srv.shutdown()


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
  const side = document.querySelector('.fn-side h2.col');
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
          side: side ? side.getBoundingClientRect().top : null,
          heroDist, heroTextTop, navBottom: nav.getBoundingClientRect().bottom};
}"""
LAYOUT_PAGES = ("/", "/field-notes/", "/about/", "/field-notes/wodin/", "/404.html")
LAYOUT_WIDTHS = (1440, 1280, 1100, 1024, 1000, 900, 760, 601, 600, 480, 390, 360, 320)
HERO_PAGES = ("/", "/field-notes/", "/about/")  # pages with the common hero (target ~56px / ~40px)
HERO_DIST_DESKTOP = (48, 64)
HERO_DIST_PHONE = (36, 48)


def layout_checks(br, base):
    gap_bad, left_bad, side_bad, hero_bad, nav_bad, report = [], [], [], [], [], {}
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
        lefts = {u: m[u]["left"] for u in ("/", "/field-notes/", "/about/", "/404.html")}
        if max(lefts.values()) - min(lefts.values()) > 0.5:
            left_bad.append(f"{width}px: " + ", ".join(f"{u} x={x:.1f}" for u, x in lefts.items()))
        if width > 1000 and abs(m["/"]["side"] - m["/"]["top"]) > 1:
            side_bad.append(f"{width}px: sidebar top {m['/']['side']:.1f} != main top {m['/']['top']:.1f}")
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
    check("layout", "home content left edge matches Field Notes, About and 404 at every width", not left_bad, "\n".join(left_bad))
    check("layout", "desktop home sidebar and main column start at the same height", not side_bad, "\n".join(side_bad))


if __name__ == "__main__":
    sys.exit(main())
