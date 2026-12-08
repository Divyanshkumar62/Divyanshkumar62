#!/usr/bin/env python3
"""Build the profile README cards from live GitHub data: header, contribution city, profile signal,
landmarks (your pinned repos) and the Visit buttons.

Run:  python scripts/profile_cards.py           -> writes SVGs to $CARDS_OUT (default data/drafts/assets)
      python scripts/profile_cards.py --check   -> self-check with fake data, no network
In the profile repo, .github/workflows/profile-cards.yml runs this every 6 hours with CARDS_OUT=assets,
so every number refreshes without anyone touching it.
It also rewrites the landmark links in the README (between the landmarks markers) to match the pinned repos. Stdlib only, so the workflow needs no installs.
"""
import base64
import json
import math
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("CARDS_OUT") or ROOT / "data" / "drafts" / "assets")
README = Path(os.environ.get("CARDS_README") or ROOT / "data" / "drafts" / "PROFILE_README.md")
LOGIN = "Divyanshkumar62"
W = 840  # every card has the same width so they line up in the README

# The only hand-written text. Everything else comes from GitHub on each run.
HEADLINE = "Backend engineer. I build services that stay correct under retries and load."
PILLS = ["Java", "Spring Boot", "Node.js", "PostgreSQL"]
BUTTONS = [  # (file, icon, label, handle)
    ("btn-github.svg", "G", "GitHub", "@" + LOGIN),
    ("btn-linkedin.svg", "in", "LinkedIn", "divyansh-1-kumar"),
    ("btn-portfolio.svg", "↗", "Portfolio", "divyansh-kumar-portfolio"),
]

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Consolas,'Liberation Mono',monospace"
GREENS = ["#0e4429", "#006d32", "#26a641", "#39d353"]  # GitHub's own contribution levels 1-4 (dark theme)
EMPTY = "#16302f"

DEFS = f"""<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0b2b2e"/><stop offset=".55" stop-color="#0d3d3c"/><stop offset="1" stop-color="#123a4a"/></linearGradient>
<radialGradient id="glow" cx=".15" cy="0" r=".9"><stop offset="0" stop-color="#2dd4bf" stop-opacity=".18"/><stop offset="1" stop-color="#2dd4bf" stop-opacity="0"/></radialGradient>
<linearGradient id="pcard" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0f4644"/><stop offset="1" stop-color="#0a2633"/></linearGradient>
<linearGradient id="pband" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1a6b63" stop-opacity=".55"/><stop offset="1" stop-color="#1d4f73" stop-opacity=".35"/></linearGradient>
<linearGradient id="pedge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5eead4" stop-opacity=".8"/><stop offset=".5" stop-color="#2a7f76" stop-opacity=".5"/><stop offset="1" stop-color="#60a5fa" stop-opacity=".6"/></linearGradient>
<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".13"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="ringc" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#34d399"/><stop offset=".5" stop-color="#60a5fa"/><stop offset="1" stop-color="#a78bfa"/></linearGradient>
</defs>
<style>
text{{font-family:{FONT};fill:#e6fffb}} .mono{{font-family:{MONO}}} .dim{{fill:#8fd8cc}} .acc{{fill:#5eead4}}
.rise{{animation:rise .9s cubic-bezier(.2,.8,.2,1) both}} @keyframes rise{{from{{opacity:0;transform:translateY(14px)}}to{{opacity:1;transform:none}}}}
.grow{{transform-box:fill-box;transform-origin:bottom;animation:grow .8s cubic-bezier(.2,.8,.2,1) both}} @keyframes grow{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}
.ring{{animation:ring 1.4s ease-out both}} @keyframes ring{{from{{stroke-dashoffset:var(--c)}}}}
.blink{{animation:blink 1.6s ease-in-out infinite}} @keyframes blink{{50%{{opacity:.25}}}}
.ping{{transform-box:fill-box;transform-origin:center;animation:ping 1.6s ease-out infinite}} @keyframes ping{{from{{transform:scale(1);opacity:.7}}to{{transform:scale(2.6);opacity:0}}}}
.sweep{{animation:sweep 6s ease-in-out infinite}} @keyframes sweep{{0%{{transform:translateX(-160px)}}45%,100%{{transform:translateX(560px)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
</style>"""


def card(h: int, body: str, label: str, w: int = W) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label)}">'
            f"<title>{escape(label)}</title>{DEFS}"
            f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="18" fill="url(#bg)" stroke="#2a7f76" stroke-opacity=".6"/>'
            f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="18" fill="url(#glow)"/>{body}</svg>')


def fmt(n: int) -> str:
    return f"{n/1000:.1f}K".replace(".0K", "K") if n >= 10000 else f"{n:,}"


def shade(hex_color: str, k: float) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


def ago(iso_day: str, today: date) -> str:
    days = (today - date.fromisoformat(iso_day)).days
    return "today" if days <= 0 else f"{days}d ago" if days < 60 else f"{days // 30}mo ago"


def pill(x: float, y: float, text: str, size: int = 13) -> tuple:
    w = len(text) * size * 0.62 + 26
    return (f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{size+15}" rx="{(size+15)/2}" fill="#0b2b2e" fill-opacity=".55" stroke="#3fb8a8" stroke-opacity=".7"/>'
            f'<text x="{x+w/2:.1f}" y="{y+size+3}" font-size="{size}" font-weight="600" text-anchor="middle">{escape(text)}</text>', w)


def header_svg(d: dict) -> str:
    av = f'<image href="data:image/png;base64,{d["avatar_b64"]}" x="44" y="40" width="130" height="130" clip-path="url(#av)"/>' if d.get("avatar_b64") else ""
    pills, x = "", 214
    for p in PILLS:
        s, w = pill(x, 150, p)
        pills += s
        x += w + 12
    body = (f'<clipPath id="av"><circle cx="109" cy="105" r="65"/></clipPath>'
            f'<circle cx="109" cy="105" r="71" fill="none" stroke="#5eead4" stroke-width="3" stroke-opacity=".8"/>{av}'
            f'<g class="rise"><text x="214" y="62" class="mono acc" font-size="14" font-weight="700" letter-spacing="2">@{LOGIN.lower()}</text>'
            f'<path d="M214 72 Q400 58 560 70" stroke="#5eead4" stroke-opacity=".35" fill="none"/>'
            f'<text x="212" y="112" font-size="44" font-weight="800">{escape(d["name"])}</text>'
            f'<text x="214" y="138" class="dim" font-size="14">{escape(HEADLINE)}</text>{pills}</g>'
            f'<g class="rise" style="animation-delay:.25s"><text x="752" y="92" class="acc" font-size="44" font-weight="800" text-anchor="middle">{d["merged_prs"]}+</text>'
            f'<text x="752" y="114" class="dim" font-size="11" font-weight="700" letter-spacing="2.5" text-anchor="middle">MERGED OSS PRS</text></g>')
    return card(210, body, f'{d["name"]}: {HEADLINE}')


def levels(flat: list) -> list:
    """GitHub-style levels: quartiles of the non-zero days."""
    nz = sorted(c for c in flat if c)
    if not nz:
        return [0, 0, 0]
    return [nz[int(len(nz) * q)] for q in (0.25, 0.5, 0.75)]


def city_svg(d: dict) -> str:
    weeks = d["weeks"]  # list of weeks, each a list of day counts (Sun..Sat)
    flat = [c for w in weeks for c in w]
    peak = max(flat) or 1
    q1, q2, q3 = levels(flat)
    a, b, hmax = 9.8, 9.0, 135.0  # week step, day step, tallest tower
    ox, oy = 255.0, 178.0
    fill_k = 0.84  # footprint fill, leaves a street between blocks
    blocks = []
    for wi, week in enumerate(weeks):
        for di, c in enumerate(week):
            px, py = ox + wi * a + di * b, oy + wi * a / 2 - di * b / 2
            ux, uy, vx, vy = a * fill_k, a * fill_k / 2, b * fill_k, -b * fill_k / 2
            h = 2.5 if c == 0 else 7 + hmax * math.sqrt(c / peak)
            color = EMPTY if c == 0 else GREENS[(c > q1) + (c > q2) + (c > q3)]
            p0, p1, p2, p3 = (px, py), (px + ux, py + uy), (px + ux + vx, py + uy + vy), (px + vx, py + vy)
            up = lambda p: (p[0], p[1] - h)
            pts = lambda ps: " ".join(f"{x:.1f},{y:.1f}" for x, y in ps)
            delay = f' style="animation-delay:{wi*0.018:.2f}s"' if c else ""
            blocks.append((py + uy, f'<g class="grow"{delay}><polygon points="{pts([p0, p1, up(p1), up(p0)])}" fill="{shade(color, .72)}"/>'
                                    f'<polygon points="{pts([p1, p2, up(p2), up(p1)])}" fill="{shade(color, .5)}"/>'
                                    f'<polygon points="{pts([up(p) for p in (p0, p1, p2, p3)])}" fill="{color}"/></g>'))
    city = "".join(s for _, s in sorted(blocks, key=lambda t: t[0]))  # painter's order: back rows first
    legend = "".join(f'<rect x="{36+i*16}" y="226" width="12" height="12" rx="2" fill="{c}"/>' for i, c in enumerate([EMPTY] + GREENS))
    body = (f'<g class="rise"><text x="36" y="56" class="mono acc" font-size="12" font-weight="700" letter-spacing="3">CONTRIBUTION CITY</text>'
            f'<text x="36" y="102" font-size="40" font-weight="800">{fmt(d["total"])}</text>'
            f'<text x="36" y="128" class="dim" font-size="14">contributions in the last year</text>'
            f'<text x="36" y="166" font-size="13">{d["active_days"]} active days</text>'
            f'<text x="36" y="188" font-size="13">Busiest day: {peak}</text>'
            f'<text x="36" y="218" class="dim" font-size="10">Less</text>{legend}<text x="120" y="236" class="dim" font-size="10">More</text>'
            f'<text x="36" y="442" class="mono dim" font-size="11">@{LOGIN} · updated {escape(d["updated"])}</text></g>{city}')
    return card(470, body, f'Contribution city: {d["total"]} contributions in the last year')


def signal_svg(d: dict) -> str:
    stats = [  # (label, value, bar fill 0..1 or None, caption)
        ("Contributions", fmt(d["total"]), d["active_days"] / 365, f'{d["active_days"]} of 365 days active'),
        ("Open-source PRs", str(d["oss_total"]), d["merged_prs"] / max(d["oss_total"], 1), f'{d["merged_prs"]} merged'),
        ("Repos", str(d["repos"]), None, "public, owned"),
        ("Stars", fmt(d["stars"]), None, "across all repos"),
    ]
    colors = ["#5eead4", "#a78bfa", "#60a5fa", "#5eead4"]
    cw, gap, x0 = 180, 14, 36
    tiles = ""
    for i, (label, val, fill, cap) in enumerate(stats):
        x = x0 + i * (cw + gap)
        bar = ""
        if fill is not None:
            bar = (f'<rect x="{x+18}" y="180" width="{cw-36}" height="6" rx="3" fill="#0b2b2e"/>'
                   f'<rect class="grow" x="{x+18}" y="180" width="{(cw-36)*min(fill,1):.1f}" height="6" rx="3" fill="{colors[i]}"/>')
        tiles += (f'<g class="rise" style="animation-delay:{i*0.1:.1f}s"><rect x="{x}" y="88" width="{cw}" height="118" rx="14" fill="#0b2b2e" fill-opacity=".5" stroke="#3fb8a8" stroke-opacity=".55"/>'
                  f'<text x="{x+18}" y="114" font-size="12" font-weight="700">{label}</text>'
                  f'<text x="{x+18}" y="152" font-size="32" font-weight="800" style="fill:{colors[i]}">{val}</text>'
                  f'<text x="{x+18}" y="172" class="dim" font-size="11">{cap}</text>{bar}</g>')
    body = (f'<text x="36" y="50" font-size="26" font-weight="800">Profile Signal</text>'
            f'<text x="36" y="72" class="dim" font-size="12" font-weight="600">Live GitHub stats · updated {escape(d["updated"])}</text>{tiles}')
    return card(232, body, "Profile signal: GitHub stats")


def donut(cx: float, cy: float, pct: float, lang: str) -> str:
    r = 26
    c = 2 * math.pi * r
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#0b2b2e" stroke-width="7"/>'
            f'<circle class="ring" cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#ringc)" stroke-width="7" stroke-linecap="round" '
            f'stroke-dasharray="{c*pct:.1f} {c:.1f}" style="--c:{c*pct:.1f}" stroke-dashoffset="0" transform="rotate(-90 {cx} {cy})"/>'
            f'<text x="{cx}" y="{cy+4}" font-size="12" font-weight="800" text-anchor="middle">{round(pct*100)}%</text>'
            f'<text x="{cx}" y="{cy+r+18}" class="mono dim" font-size="10" text-anchor="middle">{escape(lang)}</text>')


def wrap(text: str, width: int, max_lines: int) -> list:
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines += [cur] if cur else []
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: width - 1].rstrip(" ,.:;") + "…"
    return lines


CW, CH, GAP, TOP = 372, 170, 24, 78  # project card size, gap between cards, y of the first row


def project_body(p: dict, i: int, x: float, y: float) -> str:
    cw, ch = CW, CH
    lines = "".join(f'<text x="{x+18}" y="{y+76+k*16}" class="mono dim" font-size="11">{escape(l)}</text>'
                    for k, l in enumerate(wrap(p["desc"], 40, 2)))
    tx, chips = x + 18, ""
    for t in p["tags"][:3]:
        s, w = pill(tx, y + 108, t, 9)
        if tx + w > x + cw - 92:  # keep clear of the language ring
            break
        chips += s
        tx += w + 8
    return (f'<g class="rise" style="animation-delay:{i*0.12:.2f}s">'
            f'<clipPath id="pc{i}"><rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="12"/></clipPath>'
            f'<rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="12" fill="url(#pcard)"/>'
            f'<g clip-path="url(#pc{i})"><rect x="{x}" y="{y}" width="{cw}" height="32" fill="url(#pband)"/>'
            f'<rect class="sweep" x="{x}" y="{y-40}" width="90" height="{ch+80}" fill="url(#shine)" transform="skewX(-20)" style="animation-delay:{i*1.2:.1f}s"/></g>'
            f'<rect x="{x+.5}" y="{y+.5}" width="{cw-1}" height="{ch-1}" rx="12" fill="none" stroke="url(#pedge)"/>'
            f'<path d="M{x} {y+32}H{x+cw}" stroke="#5eead4" stroke-opacity=".25"/>'
            f'<text x="{x+18}" y="{y+21}" class="mono dim" font-size="10">• {escape(p["name"])}</text>'
            f'<circle class="ping" cx="{x+cw-20}" cy="{y+16}" r="4" fill="#34d399"/><circle class="blink" cx="{x+cw-20}" cy="{y+16}" r="4" fill="#34d399"/>'
            f'<text x="{x+18}" y="{y+57}" class="mono" font-size="15" font-weight="700">{escape(p["name"])} <tspan class="acc blink">_</tspan></text>{lines}{chips}'
            f'<text x="{x+18}" y="{y+154}" class="mono dim" font-size="10"><tspan style="fill:#fbbf24">★</tspan> {p["stars"]}   updated {escape(p["updated"])}</text>'
            f'{donut(x+cw-54, y+80, p["pct"], p["lang"])}</g>')


def landmarks_slices(d: dict) -> dict:
    """The landmarks card is drawn once, then cut into a header strip plus one tile per project.
    Each tile is the same drawing with a cropped viewBox, so the frame and gradient line up seamlessly
    and the README can wrap each project tile in a link to its repo."""
    projects = d["projects"]
    rows = (len(projects) + 1) // 2
    h = TOP + rows * CH + (rows - 1) * GAP + 32
    cards = "".join(project_body(p, i, 36 + (i % 2) * (CW + GAP), TOP + (i // 2) * (CH + GAP)) for i, p in enumerate(projects))
    body = (f'<text x="36" y="44" class="mono acc" font-size="12" font-weight="700" letter-spacing="2">PROJECTS.LIST</text>'
            f'<text x="190" y="44" class="mono dim" font-size="11">./projects.sh --all</text>'
            f'<text x="{W-36}" y="44" class="mono dim" font-size="11" text-anchor="end">{len(projects)} projects</text>'
            f'<path d="M36 56H{W-36}" stroke="#3fb8a8" stroke-opacity=".5"/>{cards}')
    full = card(h, body, "Landmarks: " + ", ".join(p["name"] for p in projects))
    box = f'width="{W}" height="{h}" viewBox="0 0 {W} {h}"'
    crop = lambda x, y, w, hh: full.replace(box, f'width="{w}" height="{hh}" viewBox="{x} {y} {w} {hh}"', 1)
    cuts = [0, TOP - GAP // 2] + [TOP + r * (CH + GAP) - GAP // 2 for r in range(1, rows)] + [h]
    out = {"landmarks-head.svg": crop(0, 0, W, cuts[1])}
    for r in range(rows):
        for c in range(2):
            out[f"landmarks-{2*r+c+1}.svg"] = crop(c * W // 2, cuts[r + 1], W // 2, cuts[r + 2] - cuts[r + 1])
    return out


def landmarks_block(d: dict) -> str:
    """README HTML: header strip, then the tiles two per row. align=top and no whitespace between tags (floats get GitHub's 20px padding),
    so the pieces sit flush and read as one card; each project tile links to its repo."""
    parts = ['<img src="assets/landmarks-head.svg" alt="Projects" width="100%" align="top" />']
    for i in range(((len(d["projects"]) + 1) // 2) * 2):
        img = f'<img src="assets/landmarks-{i+1}.svg" alt="%s" width="50%%" align="top" />'
        if i < len(d["projects"]):
            p = d["projects"][i]
            parts.append(f'<a href="{p["url"]}">{img % escape(p["name"])}</a>')
        else:
            parts.append(img % "")
    return '<p align="center">' + "".join(parts) + '</p>'


def update_readme(path: Path, d: dict) -> None:
    start, end = "<!-- landmarks:start -->", "<!-- landmarks:end -->"
    text = path.read_text(encoding="utf-8")
    a, b = text.index(start) + len(start), text.index(end)
    path.write_text(text[:a] + "\n" + landmarks_block(d) + "\n" + text[b:], encoding="utf-8")


def button_svg(icon: str, label: str, handle: str) -> str:
    w, h = 250, 64
    body = (f'<rect x="12" y="12" width="{w-24}" height="{h-24}" rx="20" fill="url(#pcard)" stroke="url(#pedge)" stroke-width="1.5"/>'
            f'<g clip-path="url(#bc)"><rect class="sweep" x="0" y="-20" width="60" height="{h+40}" fill="url(#shine)" transform="skewX(-20)"/></g>'
            f'<clipPath id="bc"><rect x="12" y="12" width="{w-24}" height="{h-24}" rx="20"/></clipPath>'
            f'<circle cx="34" cy="32" r="11" fill="#e6fffb"/><text x="34" y="36" font-size="{11 if len(icon) > 1 else 12}" font-weight="800" text-anchor="middle" style="fill:#0b2b2e">{escape(icon)}</text>'
            f'<text x="54" y="29" class="acc" font-size="10" font-weight="700">{escape(label)}</text>'
            f'<text x="54" y="43" font-size="12" font-weight="700">{escape(handle)}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label)}">'
            f'<title>{escape(label)}: {escape(handle)}</title>{DEFS}{body}</svg>')


def _token() -> str:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()
    p = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                       text=True, capture_output=True, timeout=10)
    return dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l).get("password", "")


def _get(url: str, tok: str, body: dict = None) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {tok}", "User-Agent": "profile-cards",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch() -> dict:
    tok = _token()
    q = f'''query {{ user(login:"{LOGIN}") {{ name avatarUrl(size:260)
      repositories(ownerAffiliations:OWNER, privacy:PUBLIC, first:100) {{ totalCount nodes {{ stargazerCount }} }}
      pinnedItems(first:4, types:REPOSITORY) {{ nodes {{ ... on Repository {{ name url description stargazerCount pushedAt
        repositoryTopics(first:3) {{ nodes {{ topic {{ name }} }} }}
        languages(first:1, orderBy:{{field:SIZE, direction:DESC}}) {{ totalSize edges {{ size node {{ name }} }} }} }} }} }}
      contributionsCollection {{ contributionCalendar {{ totalContributions weeks {{ contributionDays {{ contributionCount }} }} }} }} }} }}'''
    res = _get("https://api.github.com/graphql", tok, {"query": q})
    if res.get("errors"):
        raise SystemExit(f"GitHub GraphQL error: {res['errors']}")
    u = res["data"]["user"]
    search = lambda s: _get("https://api.github.com/search/issues?per_page=1&q=" + urllib.parse.quote(s), tok)["total_count"]
    oss = f"is:pr author:{LOGIN} -user:{LOGIN}"  # PRs to repos I don't own
    cal = u["contributionsCollection"]["contributionCalendar"]
    weeks = [[x["contributionCount"] for x in w["contributionDays"]] for w in cal["weeks"]]
    with urllib.request.urlopen(u["avatarUrl"], timeout=30) as r:
        avatar = base64.b64encode(r.read()).decode()
    today = date.today()
    projects = []
    for r in u["pinnedItems"]["nodes"]:
        langs = r["languages"]
        top = langs["edges"][0] if langs["edges"] else {"size": 0, "node": {"name": ""}}
        projects.append({"name": r["name"], "url": r["url"], "desc": r["description"] or "", "stars": r["stargazerCount"],
                         "tags": [t["topic"]["name"] for t in r["repositoryTopics"]["nodes"]],
                         "lang": top["node"]["name"], "pct": top["size"] / langs["totalSize"] if langs["totalSize"] else 0,
                         "updated": ago(r["pushedAt"][:10], today)})
    return {"name": (u["name"] or LOGIN).title(), "avatar_b64": avatar, "weeks": weeks,
            "total": cal["totalContributions"], "active_days": sum(1 for w in weeks for c in w if c),
            "repos": u["repositories"]["totalCount"], "stars": sum(n["stargazerCount"] for n in u["repositories"]["nodes"]),
            "merged_prs": search(oss + " is:merged"), "oss_total": search(oss),
            "projects": projects, "updated": today.strftime("%d %b %Y")}


def build(d: dict) -> dict:
    out = {"header.svg": header_svg(d), "city.svg": city_svg(d), "signal.svg": signal_svg(d), }
    out.update(landmarks_slices(d))
    out.update({f: button_svg(i, l, h) for f, i, l, h in BUTTONS})
    return out


def check() -> None:
    import xml.dom.minidom
    fake = {"name": "Test User", "weeks": [[(w * d) % 9 for d in range(7)] for w in range(53)], "total": 1234, "active_days": 300,
            "repos": 10, "stars": 5, "merged_prs": 3, "oss_total": 4, "updated": "01 Jan 2026",
            "projects": [{"name": "demo", "url": "https://github.com/x/demo", "desc": "word " * 40, "stars": 1, "tags": ["java"], "lang": "Java", "pct": 0.9, "updated": "2d ago"}]}
    out = build(fake)
    for svg in out.values():
        xml.dom.minidom.parseString(svg)  # raises if the SVG is not well-formed
    assert out["city.svg"].count('class="grow"') == 53 * 7
    assert "1,234" in out["city.svg"] and "3+" in out["header.svg"] and "Busiest day: 8" in out["city.svg"]
    assert levels([0, 1, 2, 3, 4, 5, 6, 7, 8]) == [3, 5, 7] and levels([0, 0]) == [0, 0, 0]
    assert len(wrap("word " * 40, 40, 2)) == 2 and wrap("word " * 40, 40, 2)[-1].endswith("…")
    assert ago("2026-01-01", date(2026, 1, 4)) == "3d ago" and ago("2026-01-01", date(2026, 1, 1)) == "today"
    assert '<a href="https://github.com/x/demo"><img src="assets/landmarks-1.svg"' in landmarks_block(fake)
    assert set(out) >= {"landmarks-head.svg", "landmarks-1.svg", "landmarks-2.svg"}
    print("check passed")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        d = fetch()
        OUT.mkdir(parents=True, exist_ok=True)
        for name, svg in build(d).items():
            (OUT / name).write_text(svg, encoding="utf-8")
        update_readme(README, d)
        print(f"{d['total']} contributions, {d['merged_prs']}/{d['oss_total']} merged OSS PRs, "
              f"{len(d['projects'])} pinned projects -> {OUT}")
