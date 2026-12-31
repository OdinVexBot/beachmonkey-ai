"""Generate the derived parts of beachmonkey.ai from the hand-edited pages.

Source of truth: tools/field-notes-source.html. It holds the Field Notes page template (head,
style, hero, section heading, footer, slider script), the entry list (the <ol id="fn-slider">,
newest first) and every entry's article pane. From it this script writes
  field-notes/index.html          the newest entry: slider on the left, article on the right
  field-notes/<slug>/index.html   one page per entry, same hero, slider and layout, that entry active
  assets/og/<slug>.jpg            1200x630 Open Graph image per entry   (--og, or --og=<slug>,<slug> for some;
                                  needs Playwright + Edge)
  feed.xml                        RSS 2.0, same order as the slider

The slider has two groups: the dated timeline, newest first, then the undated entries under the heading
"More stories coming soon" (a list item that is not an entry), in the source order. Newer/Older links stay within
the dated timeline and Previous/Next links within the undated group; nothing links one group to the other.
  sitemap.xml, robots.txt, 404.html

The slider is the About page career timeline component (ol.timeline > li > .tl-btn with a <b>
label, plus a .tl-pop preview); each entry is a link to /field-notes/<slug>/. With JS, the slider script swaps
in the selected note's article (#fn-main) without a page load and keeps the Field Notes header (#fn-head) at the
top; up to 900px wide the slider is an accordion instead (the article opens inline under its entry, which settles
at the top); without JS the links simply open the pages. The preview card shows the note's subtitle and a short
description from its own summary.

Usage:  python tools/build_site.py [--og | --og=<slug>,<slug>]
Re-run it after editing tools/field-notes-source.html. Do not edit the generated field-notes pages.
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
FEED_DESC = "A timeline of what I've built, what it taught me, and how those lessons apply to a small business."
GROUP_LABEL = "More stories coming soon"  # heading of the undated entries, below the dated timeline
# search/share metadata per note (<title>, meta description, og:title, og:description), approved in content review
# round 2; every title ends in "· Beach Monkey" and is at most 60 characters, every description at most 160. The
# visible titles, subtitles, article text, preview cards and RSS items keep their own copy. Home (index.html) and
# /field-notes/ (the head of tools/field-notes-source.html) carry their values by hand.
SEO = {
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
# (RSS description, pop-up description) set by hand where the automatic clip()/trim() would drop approved copy.
# DeepR: the approved December 30 replacement sentence is longer, and the automatic cut would lose it from the
# pop-up and lose the third sentence from the RSS item, so both keep their earlier sentences with only that fix.
DESC_OVERRIDES = {
    "deepr": ("Ask one AI model a hard question and you get one confident answer. I built DeepR to compare models "
              "and test ways of combining several AI models' answers. It's a deep research assistant with three "
              "decision frameworks.",
              "Ask one AI model a hard question and you get one confident answer. I built DeepR to compare models "
              "and test ways of combining several AI models' answers."),
}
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


def trim(t, n=140):
    """About n characters: whole sentences (up to n + 10) if the first one is long enough, else cut at a word
    boundary with an ellipsis."""
    if len(t) <= n + 10:
        return t
    cut = t[:n + 11]
    dot = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if dot >= 60:
        return cut[:dot + 1]
    cut = t[:n + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:—–-") + "…"


def same(a, b):
    """Two texts say the same thing: equal, case, punctuation and spacing aside, or one nearly all of the other."""
    na, nb = (re.sub(r"[\W_]+", " ", x).strip().lower() for x in (a, b))
    lo, hi = sorted((na, nb), key=len)
    return bool(lo) and lo in hi and len(lo) >= .8 * len(hi)


def esc(t):
    return html.escape(t, quote=True)


def parse_date(when):
    try:
        return datetime.strptime(when, "%B %d, %Y").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


def when_key(when):
    """Sort key for a date label ("May 5, 2026", "January 2026", "Late June – July 2026", "Late 2024 – December 2024"):
    the last date it names, as (year, month, day); a missing month or day counts as 0."""
    last = re.split(r"\s+[–-]\s+", when)[-1].lower()
    year = re.search(r"\b(\d{4})\b", last)
    month = next((i + 1 for i, m in enumerate(MONTHS) if m in last), 0)
    day = re.search(r"\b(\d{1,2}),", last)
    return (int(year.group(1)) if year else 0, month, int(day.group(1)) if day else 0)


# ---------------------------------------------------------------- parse the slider page
FN = read("tools/field-notes-source.html")
HEAD_FN = FN[:FN.index("<style>")]  # head of /field-notes/ (title, description, canonical, OG)
STYLE_FN = re.search(r"<style>(.*?)</style>", FN, re.S).group(1)
HEADER_FN = re.search(r'<header class="nav">.*?</header>', FN, re.S).group(0)
HERO_FN = re.search(r'<section class="hero" id="top">.*?</section>', FN, re.S).group(0)
SEC_HEAD_FN = re.search(r'<div class="sec-head" id="fn-head">.*?</div>', FN, re.S).group(0)
SCRIPT_FN = re.search(r"<script>.*?</script>", FN, re.S).group(0)
FOOTER = re.search(r'<footer class="site-footer">.*?</footer>', FN, re.S).group(0)
# the copyright line lives inside the blue contact section; there is no separate bottom strip
COPYRIGHT = '<p class="contact-copy">© 2026 Odin Anderson · Beach Monkey</p>'
if "footer-bottom" in FOOTER or COPYRIGHT + "</div></section>" not in FOOTER:
    sys.exit("footer in tools/field-notes-source.html must end the contact section with the copyright line")
FONT_FACES = "\n".join(re.findall(r"@font-face\{[^}]*\}", STYLE_FN))

order = re.findall(r'<li data-entry="([a-z0-9-]+)">', FN)
rail_titles = dict(re.findall(
    r'<button[^>]*data-entry="([a-z0-9-]+)"[^>]*>.*?<span class="fn-rail-title">(.*?)</span>', FN, re.S))
bodies = {m.group(1): m.group(2) for m in re.finditer(
    r'<article class="fn-read" data-entry="([a-z0-9-]+)"[^>]*>(.*?)</article>', FN, re.S)}
missing = [s for s in order if s not in bodies]
if missing:
    sys.exit(f"slider entries without an article pane: {missing}")
if set(order) != set(SEO):
    sys.exit(f"SEO metadata does not match the entries: missing {sorted(set(order) - set(SEO))}, "
             f"extra {sorted(set(SEO) - set(order))}")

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
    # the slider's quick preview: the subtitle as its heading, then a short description taken from the note's own
    # summary/teaser (or the first paragraph of the article); nothing is shown twice and no copy is invented
    pop_desc = trim(text_of(lead_m.group(1))) if lead_m else ""
    if pop_desc and (same(pop_desc, sub) or same(pop_desc, title) or same(pop_desc, "Full article coming soon.")):
        pop_desc = ""
    if slug in DESC_OVERRIDES:
        desc, pop_desc = DESC_OVERRIDES[slug]
    ENTRIES.append(dict(
        slug=slug, title=title, sub=sub, soon=soon, body=body, desc=desc, pop_desc=pop_desc,
        when=text_of(when_m.group(1)) if when_m else "",
        preview=prev_m.group(2) if prev_m else "",
        preview_alt=html.unescape(prev_m.group(1)) if prev_m else "",
    ))

# two groups: the dated timeline, newest first (a stable sort, so entries with the same date keep the source
# order), then the undated entries under GROUP_LABEL, in the source order
DATED = sorted((e for e in ENTRIES if e["when"]), key=lambda e: when_key(e["when"]), reverse=True)
UNDATED = [e for e in ENTRIES if not e["when"]]
ENTRIES = DATED + UNDATED
for e in ENTRIES:
    e["group"] = DATED if e["when"] else UNDATED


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


# ---------------------------------------------------------------- Field Notes pages
def slider(active, own_page):
    """The career-timeline slider; `active` is the entry shown on this page."""
    lis = []
    for e in ENTRIES:
        s, on = e["slug"], e["slug"] == active
        if e is (UNDATED[0] if UNDATED else None):
            # the undated group's heading: part of the list but not an entry (no data-entry, no link, no dot)
            lis.append(f'<li class="fn-group"><h3 class="fn-group-label" id="fn-more">{esc(GROUP_LABEL)}</h3></li>')
        cls = ' class="now active"' if on else ""
        cur = (' aria-current="page"' if own_page else ' aria-current="true"') if on else ""
        label = e["when"] or "Coming soon"
        # preview: subtitle heading + description; without a subtitle the description alone (the entry already
        # shows the title); with neither, the title, so the card is never empty
        h4 = e["sub"] or ("" if e["pop_desc"] else e["title"])
        pop = (f'<h4>{esc(h4)}</h4>' if h4 else "") + (f'<p>{esc(e["pop_desc"])}</p>' if e["pop_desc"] else "")
        lis.append(
            f'<li data-entry="{s}"{cls}>\n'
            f'<a aria-controls="fnp-{s}" aria-expanded="false"{cur} class="tl-btn" href="/field-notes/{s}/">'
            f'<b>{esc(label)}</b>{esc(e["title"])}</a>\n'
            f'<div aria-label="{esc(e["title"])}: preview" class="tl-pop" id="fnp-{s}" role="region"><div>'
            f'{pop}</div></div>\n</li>')
    return ('<nav aria-label="Field Notes timeline" class="fn-rail">'
            '<ol aria-label="Field Notes, newest first, then more stories coming soon" class="timeline fn-slider" '
            'id="fn-slider">\n'
            + "\n".join(lis) + "\n</ol></nav>")


def hash_redirect():
    """Old /field-notes/#<slug> links open the note's own page (replace, so Back doesn't bounce)."""
    slugs = ",".join(f"'{e['slug']}'" for e in ENTRIES)
    return ("<script>(function(){var s=[" + slugs + "],h=location.hash.slice(1);"
            "try{h=decodeURIComponent(h)}catch(e){}"
            "if(s.indexOf(h)>=0)location.replace('/field-notes/'+h+'/');})();</script>\n")


def og_image_url(e):
    return f"{SITE}/assets/og/{e['slug']}.jpg"


def og_alt(e):
    t = e["title"] + (f": {e['sub']}" if e["sub"] else "")
    return f"Field Notes by Odin Anderson: {t}"


def fn_page(i, e, index=False):
    """/field-notes/ (index=True, newest entry) or /field-notes/<slug>/: hero, slider, article."""
    url = f"{SITE}/field-notes/{e['slug']}/"
    body, hero = e["body"], HERO_FN
    if not index:
        # the note's own page: its title is the page's h1, so the shared hero heading becomes a styled <p>
        body = re.sub(r'<a class="fn-perma"[^>]*>.*?</a>', "", body)
        body = re.sub(r'<h2 class="fn-title">(.*?)</h2>', r'<h1 class="fn-title">\1</h1>', body, count=1, flags=re.S)
        hero = re.sub(r"<h1>(.*?)</h1>", r'<p class="hero-h1">\1</p>', hero, count=1, flags=re.S)
    dt = parse_date(e["when"])
    extra = '<meta property="article:author" content="Odin Anderson">\n'
    if dt:
        extra += f'<meta property="article:published_time" content="{dt.date().isoformat()}">\n'
    # Newer/Older within the dated timeline; Previous/Next within the undated group; never across the two
    grp = e["group"]
    j = grp.index(e)
    back, fwd = (("pn-newer", "← Newer"), ("pn-older", "Older →")) if e["when"] else \
        (("pn-prev", "← Previous"), ("pn-next", "Next →"))
    pn = []
    if j > 0:
        n = grp[j - 1]
        pn.append(f'<a class="{back[0]}" href="/field-notes/{n["slug"]}/" rel="prev"><span>{back[1]}</span><b>{esc(n["title"])}</b></a>')
    if j < len(grp) - 1:
        o = grp[j + 1]
        pn.append(f'<a class="{fwd[0]}" href="/field-notes/{o["slug"]}/" rel="next"><span>{fwd[1]}</span><b>{esc(o["title"])}</b></a>')
    if index:
        top = HEAD_FN + hash_redirect()
    else:
        seo_title, seo_desc = SEO[e["slug"]]
        top = head(
            title=seo_title, desc=seo_desc, url=url, og_title=seo_title, og_desc=seo_desc,
            og_image=og_image_url(e), og_alt=og_alt(e), og_type="article", extra_meta=extra,
        )
    return top + f"""<style>{STYLE_FN}</style></head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div aria-hidden="true" class="stars"></div>
{HEADER_FN}
<main id="main">
{hero}
<section class="block a3-first" id="field-notes"><div class="wrap">{SEC_HEAD_FN}<div class="fn-md">{slider(e['slug'], not index)}
<div class="fn-main" id="fn-main"><article class="fn-read" data-entry="{e['slug']}" id="article-{e['slug']}">{body}</article>
<nav aria-label="More Field Notes" class="fn-pn">{''.join(pn)}</nav></div>
</div></div></section>
</main>
{FOOTER}
{SCRIPT_FN}</body></html>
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


def render_og(only=None):
    """Render the share images: every entry, or only the slugs in `only`."""
    import tempfile
    from playwright.sync_api import sync_playwright
    if only:
        unknown = sorted(set(only) - {e["slug"] for e in ENTRIES})
        if unknown:
            sys.exit(f"--og: unknown entries {unknown}")
    outdir = ROOT / "assets" / "og"
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(executable_path=EDGE, headless=True)
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        for e in ENTRIES:
            if only and e["slug"] not in only:
                continue
            f = Path(tmp) / f"{e['slug']}.html"
            f.write_text(og_html(e), encoding="utf-8")
            page.goto(f.as_uri())
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_load_state("networkidle")
            page.screenshot(path=str(outdir / f"{e['slug']}.jpg"), type="jpeg", quality=86)
            print("og", e["slug"])
        browser.close()


def main():
    write("field-notes/index.html", fn_page(0, ENTRIES[0], index=True))
    for i, e in enumerate(ENTRIES):
        write(f"field-notes/{e['slug']}/index.html", fn_page(i, e))
    write("feed.xml", feed())
    write("sitemap.xml", sitemap())
    write("robots.txt", ROBOTS)
    write("404.html", page_404())
    print(f"field-notes/index.html, {len(ENTRIES)} article pages, feed.xml, sitemap.xml, robots.txt, 404.html")
    for a in sys.argv[1:]:
        if a == "--og":
            render_og()
        elif a.startswith("--og="):
            render_og([s for s in a[len("--og="):].split(",") if s])


if __name__ == "__main__":
    main()
