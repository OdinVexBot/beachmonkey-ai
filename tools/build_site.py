"""Generate the derived parts of beachmonkey.ai from the hand-edited pages.

Source of truth: field-notes/index.html (the slider page). From it this script writes
  field-notes/<slug>/index.html   one page per slider entry (newest first)
  assets/og/<slug>.jpg            1200x630 Open Graph image per entry   (--og, needs Playwright + Edge)
  feed.xml                        RSS 2.0, same order as the slider
  sitemap.xml, robots.txt, 404.html

Usage:  python tools/build_site.py [--og]
Re-run it after editing an entry on field-notes/index.html.
"""
import html
import re
import sys
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://beachmonkey.ai"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
FEED_TITLE = "Field Notes · Odin Anderson · Beach Monkey"
FEED_DESC = ("A timeline of the builds, the lessons they hold for a small business, "
             "and the story of the journey through AI, in order.")
SITE_OG_ALT = ("Deep field of distant galaxies above the glowing edge of a planet, "
               "with the headline Turning edge cases into mechanisms.")


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


def write(p, text):
    out = ROOT / p
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")


def text_of(fragment):
    t = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def clip(t, n=200):
    if len(t) <= n:
        return t
    cut = t[:n]
    dot = cut.rfind(". ")
    if dot > n * 0.5:
        return cut[:dot + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"


def esc(t):
    return html.escape(t, quote=True)


def parse_date(when):
    try:
        return datetime.strptime(when, "%B %d, %Y").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- parse the slider page
FN = read("field-notes/index.html")
STYLE_FN = re.search(r"<style>(.*?)</style>", FN, re.S).group(1)
HEADER_FN = re.search(r'<header class="nav">.*?</header>', FN, re.S).group(0)
FOOTER = re.search(r'<footer class="site-footer">.*?</footer>', FN, re.S).group(0)
FONT_FACES = "\n".join(re.findall(r"@font-face\{[^}]*\}", STYLE_FN))

order = re.findall(r'<li data-entry="([a-z0-9-]+)">', FN)
rail_titles = dict(re.findall(
    r'<button[^>]*data-entry="([a-z0-9-]+)"[^>]*>.*?<span class="fn-rail-title">(.*?)</span>', FN, re.S))
bodies = {m.group(1): m.group(2) for m in re.finditer(
    r'<article class="fn-read" data-entry="([a-z0-9-]+)"[^>]*>(.*?)</article>', FN, re.S)}
missing = [s for s in order if s not in bodies]
if missing:
    sys.exit(f"slider entries without an article pane: {missing}")

ENTRIES = []
for slug in order:
    body = bodies[slug]
    when_m = re.search(r'<span class="fn-when">(.*?)</span>', body)
    sub_m = re.search(r'<p class="fn-sub">(.*?)</p>', body, re.S)
    prev_m = re.search(r'<figure class="fn-preview"><img alt="([^"]*)" src="([^"]*)"', body)
    lead_m = (re.search(r'<p class="fn-lead">(.*?)</p>', body, re.S)
              or re.search(r'<div class="fn-body"><p>(.*?)</p>', body, re.S))
    title = text_of(rail_titles[slug])
    sub = text_of(sub_m.group(1)) if sub_m else ""
    soon = "tag-soon" in body
    if lead_m:
        desc = clip(text_of(lead_m.group(1)))
    else:
        desc = f"{title}: a Field Notes article by Odin Anderson, coming soon."
    ENTRIES.append(dict(
        slug=slug, title=title, sub=sub, soon=soon, body=body, desc=desc,
        when=text_of(when_m.group(1)) if when_m else "",
        preview=prev_m.group(2) if prev_m else "",
        preview_alt=html.unescape(prev_m.group(1)) if prev_m else "",
    ))


# ---------------------------------------------------------------- shared head
def head(*, title, desc, url, og_title, og_desc, og_image, og_alt, og_type="website",
         extra_meta="", robots=None):
    r = f'<meta name="robots" content="{robots}">\n' if robots else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/><meta content="width=device-width, initial-scale=1" name="viewport"/>
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{r}<meta name="theme-color" content="#03030D">
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<link rel="canonical" href="{url}">
<link rel="alternate" type="application/rss+xml" title="{esc(FEED_TITLE)}" href="/feed.xml">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Beach Monkey">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{esc(og_title)}">
<meta property="og:description" content="{esc(og_desc)}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(og_alt)}">
{extra_meta}<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{og_image}">
<meta name="twitter:image:alt" content="{esc(og_alt)}">
"""


# ---------------------------------------------------------------- article pages
ARTICLE_CSS = """
section.block.article-page{padding:8.5rem 0 4.5rem}
.fn-article{max-width:52rem}
.fn-back{margin:0 0 1.6rem;font-family:var(--f-mono);font-size:.8rem;letter-spacing:.04em}
.fn-back a{color:var(--muted);text-decoration:none;border-bottom:1px solid rgba(201,207,232,.35);padding-bottom:.1rem}
.fn-back a:hover{color:var(--teal);border-bottom-color:var(--teal)}
.fn-article .fn-title{font-size:clamp(1.7rem,3.6vw,2.6rem);line-height:1.2}
.fn-article .fn-preview img{max-height:none;aspect-ratio:auto}
.fn-pn{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem;margin-top:3rem;padding-top:1.6rem;border-top:1px solid var(--line)}
.fn-pn a{display:block;border:1px solid var(--line);border-radius:12px;padding:.9rem 1.1rem;text-decoration:none;color:var(--ink);background:rgba(14,16,48,.4)}
.fn-pn a:hover{border-color:var(--teal)}
.fn-pn span{display:block;font-family:var(--f-mono);font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;color:var(--teal);margin-bottom:.3rem}
.fn-pn b{display:block;font-family:var(--f-head);font-size:.92rem;line-height:1.35}
.fn-pn .pn-older{grid-column:2;text-align:right}
@media(max-width:600px){
 section.block.article-page{padding:9.5rem 0 3rem}
 .fn-pn{grid-template-columns:minmax(0,1fr)}
 .fn-pn .pn-older{grid-column:auto}
}
/* ==== page-start spacing: nav-based pages (2026-12-30) ==== */
.nav{position:relative}
section.block.article-page,.lost{padding-top:28px}
@media(max-width:600px){
 section.block.article-page,.lost{padding-top:20px}
}
/* ==== end page-start spacing ==== */
"""


def og_image_url(e):
    return f"{SITE}/assets/og/{e['slug']}.jpg"


def og_alt(e):
    t = e["title"] + (f": {e['sub']}" if e["sub"] else "")
    return f"Field Notes by Odin Anderson: {t}"


def article_page(i, e):
    url = f"{SITE}/field-notes/{e['slug']}/"
    full = e["title"] + (f" — {e['sub']}" if e["sub"] else "")
    body = re.sub(r'<a class="fn-perma"[^>]*>.*?</a>', "", e["body"])
    body = re.sub(r'<h2 class="fn-title">(.*?)</h2>', r'<h1 class="fn-title">\1</h1>', body, count=1, flags=re.S)
    dt = parse_date(e["when"])
    extra = '<meta property="article:author" content="Odin Anderson">\n'
    if dt:
        extra += f'<meta property="article:published_time" content="{dt.date().isoformat()}">\n'
    pn = []
    if i > 0:
        n = ENTRIES[i - 1]
        pn.append(f'<a class="pn-newer" href="/field-notes/{n["slug"]}/" rel="prev"><span>← Newer</span><b>{esc(n["title"])}</b></a>')
    if i < len(ENTRIES) - 1:
        o = ENTRIES[i + 1]
        pn.append(f'<a class="pn-older" href="/field-notes/{o["slug"]}/" rel="next"><span>Older →</span><b>{esc(o["title"])}</b></a>')
    return head(
        title=f"{full} · Field Notes · Beach Monkey",
        desc=e["desc"], url=url, og_title=full, og_desc=e["desc"],
        og_image=og_image_url(e), og_alt=og_alt(e), og_type="article", extra_meta=extra,
    ) + f"""<style>{STYLE_FN}{ARTICLE_CSS}</style></head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div aria-hidden="true" class="stars"></div>
{HEADER_FN}
<main id="main">
<section class="block article-page"><div class="wrap fn-article">
<p class="fn-back"><a href="/field-notes/#{e['slug']}">← All Field Notes</a></p>
<article class="fn-read" data-entry="{e['slug']}" id="article-{e['slug']}">{body}</article>
<nav aria-label="More Field Notes" class="fn-pn">{''.join(pn)}</nav>
</div></section>
</main>
{FOOTER}
</body></html>
"""


# ---------------------------------------------------------------- 404
def page_404():
    home = read("index.html")
    style = re.search(r"<style>(.*?)</style>", home, re.S).group(1)
    header = re.search(r'<header class="nav">.*?</header>', home, re.S).group(0)
    header = header.replace(' aria-current="page"', "")
    css = """
.lost{padding:10rem 0 6rem;min-height:70vh}
.lost h1{font-size:clamp(2rem,5vw,3.4rem);max-width:15em;margin:0 0 1.2rem}
.lost h1 em{font-style:normal;color:var(--violet-h);display:block}
.lost-links{display:flex;flex-wrap:wrap;gap:.8rem;margin:2rem 0 0;padding:0;list-style:none}
@media(max-width:600px){.lost{padding:9.5rem 0 4rem}}
/* ==== page-start spacing: nav-based pages (2026-12-30) ==== */
.nav{position:relative}
section.block.article-page,.lost{padding-top:28px}
@media(max-width:600px){
 section.block.article-page,.lost{padding-top:20px}
}
/* ==== end page-start spacing ==== */
"""
    return head(
        title="Page not found · Beach Monkey",
        desc="This page isn't here. Head back to Odin Anderson's home page, Field Notes, Explore or About.",
        url=f"{SITE}/404.html",
        og_title="Page not found · Beach Monkey",
        og_desc="This page isn't here. Head back to the home page, Field Notes, Explore or About.",
        og_image=f"{SITE}/assets/og-image.jpg", og_alt=SITE_OG_ALT, robots="noindex",
    ) + f"""<style>{style}{css}</style></head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div aria-hidden="true" class="stars"></div>
{header}
<main id="main">
<section class="lost"><div class="wrap">
<p class="eyebrow">Error 404</p>
<h1>This page drifted <em>out of orbit.</em></h1>
<p class="lead">The page you were looking for isn't here. It may have moved, or the link may be mistyped.</p>
<ul class="lost-links">
<li><a class="see-all" href="/">Home</a></li>
<li><a class="see-all" href="/field-notes/">Field Notes</a></li>
<li><a class="see-all" href="/explore/">Explore</a></li>
<li><a class="see-all" href="/about/">About</a></li>
</ul>
</div></section>
</main>
{FOOTER}
</body></html>
"""


# ---------------------------------------------------------------- feed / sitemap / robots
def feed():
    now = format_datetime(datetime.now(timezone.utc).replace(microsecond=0))
    items = []
    for e in ENTRIES:
        url = f"{SITE}/field-notes/{e['slug']}/"
        title = e["title"] + (f": {e['sub']}" if e["sub"] else "")
        if e["soon"]:
            title += " (coming soon)"
        dt = parse_date(e["when"])
        pub = f"\n      <pubDate>{format_datetime(dt)}</pubDate>" if dt else ""
        items.append(f"""    <item>
      <title>{esc(title)}</title>
      <link>{url}</link>
      <guid isPermaLink="true">{url}</guid>
      <description>{esc(e['desc'])}</description>{pub}
    </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{esc(FEED_TITLE)}</title>
    <link>{SITE}/field-notes/</link>
    <atom:link href="{SITE}/feed.xml" rel="self" type="application/rss+xml"/>
    <description>{esc(FEED_DESC)}</description>
    <language>en</language>
    <lastBuildDate>{now}</lastBuildDate>
{chr(10).join(items)}
  </channel>
</rss>
"""


def sitemap():
    urls = [f"{SITE}/", f"{SITE}/field-notes/", f"{SITE}/about/"]
    urls += [f"{SITE}/field-notes/{e['slug']}/" for e in ENTRIES]
    body = "\n".join(f"  <url><loc>{u}</loc></url>" for u in urls)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{body}
</urlset>
"""


ROBOTS = f"""User-agent: *
Allow: /

Sitemap: {SITE}/sitemap.xml
"""


# ---------------------------------------------------------------- OG images
def og_html(e):
    a = ROOT / "assets"
    faces = re.sub(r'url\("/assets/', lambda m: 'url("' + a.as_uri() + "/", FONT_FACES)
    title = esc(e["title"])
    n = len(e["title"])
    size = 66 if n <= 18 else 56 if n <= 30 else 46 if n <= 46 else 40
    has_shot = bool(e["preview"])
    width = 560 if has_shot else 820
    eyebrow = "Field Notes" + (f" · {e['when']}" if e["when"] else "")
    sub = f'<p class="sub">{esc(e["sub"])}</p>' if e["sub"] else ""
    soon = '<p class="soon">Coming soon</p>' if e["soon"] else ""
    shot = ""
    if has_shot:
        src = (ROOT / e["preview"].lstrip("/")).as_uri()
        pos = "center" if e["preview"].endswith(".jpg") else "top left"
        shot = f'<div class="shot"><img src="{src}" style="object-position:{pos}"></div>'
    hero = (a / "hero-1920.webp").as_uri()
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
{faces}
html,body{{margin:0}}
body{{width:1200px;height:630px;overflow:hidden;position:relative;background:#03030D;color:#F3F5FF;font-family:"Exo 2",sans-serif}}
.bg{{position:absolute;inset:0;background:url("{hero}") 62% 50%/cover;opacity:{.38 if has_shot else .85}}}
.shade{{position:absolute;inset:0;background:linear-gradient(90deg,rgba(3,3,13,.97) 0%,rgba(3,3,13,.9) 40%,rgba(3,3,13,.35) 75%,rgba(3,3,13,.1) 100%),linear-gradient(180deg,rgba(3,3,13,.5),rgba(3,3,13,0) 30%,rgba(3,3,13,0) 70%,rgba(3,3,13,.8))}}
.rim{{position:absolute;left:0;right:0;bottom:0;height:6px;background:linear-gradient(90deg,#7C5CFF,#5EEAD4)}}
.left{{position:absolute;left:72px;top:60px;bottom:64px;width:{width}px;display:flex;flex-direction:column}}
.brand{{display:flex;align-items:center;gap:16px}}
.brand svg{{width:58px;height:58px;overflow:visible}}
.brand b{{display:block;font-family:Orbitron;font-weight:700;font-size:22px;letter-spacing:.14em}}
.brand small{{display:block;font-family:"IBM Plex Mono";font-size:13px;letter-spacing:.34em;color:#5EEAD4;margin-top:4px}}
.mid{{margin:auto 0}}
.eyebrow{{font-family:"IBM Plex Mono";font-weight:500;font-size:18px;letter-spacing:.2em;text-transform:uppercase;color:#5EEAD4;margin:0 0 18px}}
h1{{font-family:Orbitron;font-weight:700;font-size:{size}px;line-height:1.14;letter-spacing:.01em;margin:0}}
.sub{{font-size:28px;font-weight:500;color:#9B84FF;margin:18px 0 0;line-height:1.3}}
.soon{{display:inline-block;margin:22px 0 0;font-family:"IBM Plex Mono";font-weight:500;font-size:15px;letter-spacing:.14em;text-transform:uppercase;color:#F0A81F;border:1px dashed rgba(240,168,31,.7);border-radius:999px;padding:4px 14px}}
.foot{{font-family:"IBM Plex Mono";font-size:18px;letter-spacing:.06em;color:#C9CFE8}}
.shot{{position:absolute;left:680px;top:140px;width:560px;height:350px;border-radius:16px;overflow:hidden;border:1px solid rgba(224,228,235,.3);box-shadow:0 30px 80px rgba(0,0,0,.65),0 0 60px rgba(124,92,255,.3);background:#07081a}}
.shot img{{width:100%;height:100%;object-fit:cover;display:block}}
</style></head><body>
<div class="bg"></div><div class="shade"></div>{shot}<div class="rim"></div>
<div class="left">
<div class="brand"><svg viewBox="0 0 64 64" fill="none"><g stroke-width="3"><ellipse cx="32" cy="32" rx="26" ry="10" stroke="#5EEAD4" transform="rotate(-28 32 32)"/><ellipse cx="32" cy="32" rx="26" ry="10" stroke="#9B84FF" transform="rotate(28 32 32)"/></g><circle cx="32" cy="32" r="5" fill="#E0E4EB"/></svg><span><b>ODIN ANDERSON</b><small>BEACH MONKEY</small></span></div>
<div class="mid"><p class="eyebrow">{esc(eyebrow)}</p><h1>{title}</h1>{sub}{soon}</div>
<div class="foot">beachmonkey.ai/field-notes</div>
</div></body></html>"""


def render_og():
    import tempfile
    from playwright.sync_api import sync_playwright
    outdir = ROOT / "assets" / "og"
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=EDGE, headless=True)
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        for e in ENTRIES:
            f = Path(tmp) / f"{e['slug']}.html"
            f.write_text(og_html(e), encoding="utf-8")
            page.goto(f.as_uri())
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(outdir / f"{e['slug']}.jpg"), type="jpeg", quality=86)
            print("og", e["slug"])
        browser.close()


def main():
    for i, e in enumerate(ENTRIES):
        write(f"field-notes/{e['slug']}/index.html", article_page(i, e))
    write("feed.xml", feed())
    write("sitemap.xml", sitemap())
    write("robots.txt", ROBOTS)
    write("404.html", page_404())
    print(f"{len(ENTRIES)} article pages, feed.xml, sitemap.xml, robots.txt, 404.html")
    if "--og" in sys.argv:
        render_og()


if __name__ == "__main__":
    main()
