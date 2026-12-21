"""Draws the profile's contribution city, stats and landmark cards as SVG.

Each month is a city block, each day a lot, and each building's height is that
day's contribution count. Standard library only.

Env: GITHUB_TOKEN, USERNAME. Optional: LANDMARKS (comma separated public repos)
and STATS_TOKEN, a read-only personal token that lets the languages and
repository count include private repos. Only totals are ever drawn.
YEARS (comma separated, e.g. 2025,2024) also draws city-<year>.svg for each.
HEADER_TITLE and HEADER_TAGLINE draw header.svg.
"""
import datetime as dt
import json
import math
import os
import random
import textwrap
import urllib.error
import urllib.request
from html import escape
from pathlib import Path

OUT = Path(__file__).parent
W, H = 1280, 860
U = 22                      # size of one day's lot, in px
OX, OY = 526, 130           # screen position of the city's back corner
STREET, MARGIN = 2.0, 0.8   # in lots
COLS, ROWS = 4, 3           # month blocks
BW, BD = 7, 6               # a block is 7 weekdays by up to 6 weeks
CX = math.cos(math.radians(30))

# Palette sampled from the profile logo: slate, navy, electric blue, icy core.
INK, MUTED, ACCENT, GLOW = "#ddfbfd", "#8fb3c4", "#39b3e3", "#ddfbfd"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
# (roof, left wall, right wall) by GitHub contribution level 1-4
WALLS = [("#1c5592", "#193e63", "#14304d"), ("#1a68ad", "#1a4b82", "#163c68"),
         ("#178fd0", "#1a68ad", "#1a4b82"), ("#aceaf7", "#197cc2", "#1c5592")]
LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]


def pick_token():
    """Use STATS_TOKEN when it works, so an expired one never stops the city."""
    personal = os.environ.get("STATS_TOKEN")
    if personal:
        fallback, os.environ["GITHUB_TOKEN"] = os.environ.get("GITHUB_TOKEN", ""), personal
        try:
            api("{viewer{login}}")
            return
        except urllib.error.HTTPError as err:
            print(f"::warning::STATS_TOKEN was rejected ({err.code}). Showing public repos only.")
            os.environ["GITHUB_TOKEN"] = fallback


def api(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": "bearer " + os.environ["GITHUB_TOKEN"],
         "Content-Type": "application/json", "User-Agent": "contribution-city"})
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]


def month_starts(today):
    """First day of the last 12 calendar months, oldest first."""
    n = today.year * 12 + today.month - 1
    return [dt.date(m // 12, m % 12 + 1, 1) for m in range(n - 11, n + 1)]


def fetch(user, start, today):
    data = api("""query($u:String!,$f:DateTime!,$t:DateTime!){user(login:$u){
        contributionsCollection(from:$f,to:$t){contributionYears contributionCalendar{
        weeks{contributionDays{date contributionCount contributionLevel}}}}}}""",
               u=user, f=f"{start}T00:00:00Z", t=f"{today}T23:59:59Z")
    col = data["user"]["contributionsCollection"]
    days = {}
    for week in col["contributionCalendar"]["weeks"]:
        for d in week["contributionDays"]:
            date = dt.date.fromisoformat(d["date"])
            if start <= date <= today:
                days[date] = (d["contributionCount"], LEVELS.index(d["contributionLevel"]))
    years = sorted(col["contributionYears"])
    parts = "".join(f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")'
                    "{contributionCalendar{weeks{contributionDays{date contributionCount contributionLevel}}}}" for y in years)
    calendars = api("query($u:String!){user(login:$u){" + parts + "}}", u=user)["user"] if years else {}
    levels = {dt.date.fromisoformat(d["date"]): (d["contributionCount"], LEVELS.index(d["contributionLevel"]))
              for cal in calendars.values() for week in cal["contributionCalendar"]["weeks"]
              for d in week["contributionDays"]}
    return days, levels


def fetch_repos(user):
    """Owned, non-fork repos as {language: bytes}, GitHub's colour for each, and a count."""
    sizes, colours, count, cursor = {}, {}, 0, None
    while True:
        page = api("""query($u:String!,$c:String){user(login:$u){repositories(first:100,after:$c,
            ownerAffiliations:OWNER,isFork:false){totalCount pageInfo{hasNextPage endCursor}
            nodes{name languages(first:20,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}""",
                   u=user, c=cursor)["user"]["repositories"]
        count = page["totalCount"]
        for repo in page["nodes"]:
            if repo["name"].lower() == user.lower():
                continue  # this script is not a sample of your work
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                sizes[name] = sizes.get(name, 0) + edge["size"]
                colours[name] = edge["node"]["color"]
        if not page["pageInfo"]["hasNextPage"]:
            return sizes, colours, count
        cursor = page["pageInfo"]["endCursor"]


def longest_streak(history):
    best = run = 0
    previous = None
    for day in sorted(d for d, n in history.items() if n):
        run = run + 1 if previous and day - previous == dt.timedelta(1) else 1
        best, previous = max(best, run), day
    return best


def iso(x, y, z=0):
    return OX + (x - y) * CX * U, OY + (x + y) * U / 2 - z


def pts(*points):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def poly(points, fill, extra=""):
    return f'<polygon points="{pts(*points)}" fill="{fill}"{extra}/>'


def ground(x0, y0, x1, y1, fill, z=0):
    return poly([iso(x0, y0, z), iso(x1, y0, z), iso(x1, y1, z), iso(x0, y1, z)], fill)


def box(half, h0, h1, colours):
    """A box centred on the local origin, standing between heights h0 and h1."""
    a, b = half * 2 * CX * U, half * U
    roof, left, right = colours
    return (poly([(-a, -h0), (0, b - h0), (0, b - h1), (-a, -h1)], left)
            + poly([(0, b - h0), (a, -h0), (a, -h1), (0, b - h1)], right)
            + poly([(0, -b - h1), (a, -h1), (0, b - h1), (-a, -h1)], roof))


def windows(half, h0, h1, rng):
    a, b = half * 2 * CX * U, half * U
    lit = {ACCENT: [], GLOW: [], "#0f2742": []}
    z = h0 + 5
    while z + 4 < h1 - 2:
        for side in (-1, 1):
            for i in range(3):
                t0 = 0.14 + i * 0.27
                t1 = t0 + 0.16
                # t runs from the outer corner (0) to the front corner (1)
                p = [(side * a * (1 - t), b * t) for t in (t0, t1)]
                colour = rng.choices(list(lit), (3, 3, 4))[0]
                lit[colour].append(
                    f"M{p[0][0]:.1f} {p[0][1]-z:.1f}L{p[1][0]:.1f} {p[1][1]-z:.1f}"
                    f"V{p[1][1]-z-4:.1f}L{p[0][0]:.1f} {p[0][1]-z-4:.1f}z")
        z += 8
    return "".join(f'<path d="{"".join(d)}" fill="{c}"/>' for c, d in lit.items() if d)


def building(count, level, height, rng):
    colours = WALLS[max(level, 1) - 1]
    if height < 64:
        return box(.41, 0, height, colours) + windows(.41, 0, height, rng)
    # Busy days become towers with a setback, and the busiest get a mast.
    step = height * .72
    out = box(.43, 0, step, colours) + windows(.43, 0, step, rng)
    out += box(.29, step, height, colours) + windows(.29, step, height, rng)
    if count >= 10:
        out += (f'<path d="M0 {-height:.1f}v-20" stroke="{INK}" stroke-width="1.6"/>'
                f'<circle class="beacon" cy="{-height-21:.1f}" r="2.6" fill="{GLOW}"/>')
    return out


def tree(rng):
    s = rng.uniform(.8, 1.15)
    return (f'<path d="M0 0v{-5*s:.1f}" stroke="#19323b" stroke-width="2"/>'
            f'<path d="M{-5*s:.1f} {-4*s:.1f}L0 {-17*s:.1f}L{5*s:.1f} {-4*s:.1f}z" fill="#2a5560"/>'
            f'<path d="M0 {-17*s:.1f}L{5*s:.1f} {-4*s:.1f}H0z" fill="#1f434d"/>')


def text(x, y, value, size, fill=INK, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{escape(str(value))}</text>')


def traffic(full_w, full_d):
    """Headlights on every street. Drawn before buildings, so they pass behind them."""
    out, n = [], 0

    def car(start, end, colour):
        nonlocal n
        (x0, y0), (x1, y1) = iso(*start), iso(*end)
        dur = 15 + n * 3 % 11
        out.append(f'<circle r="2.4" fill="{colour}"><animateMotion dur="{dur}s" begin="{-n*4}s" '
                   f'repeatCount="indefinite" path="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}"/></circle>')
        n += 1

    for c in range(1, COLS):
        x = MARGIN + c * BW + (c - .5) * STREET
        out.append('<path d="M{:.1f} {:.1f}L{:.1f} {:.1f}" class="lane"/>'.format(*iso(x, 0), *iso(x, full_d)))
        car((x - .45, 0), (x - .45, full_d), GLOW)
        car((x + .45, full_d), (x + .45, 0), "#39b3e3")
    for r in range(1, ROWS):
        y = MARGIN + r * BD + (r - .5) * STREET
        out.append('<path d="M{:.1f} {:.1f}L{:.1f} {:.1f}" class="lane"/>'.format(*iso(0, y), *iso(full_w, y)))
        car((0, y - .45), (full_w, y - .45), "#39b3e3")
        car((full_w, y + .45), (0, y + .45), GLOW)
    return "".join(out)


def month_label(first, bx, by, shadows):
    """Paint the month on the block's front edge, where buildings hide it least."""
    def hidden(end):
        x, y = iso(bx + end - 1, by + BD - .5)  # middle of the word
        return sum(abs(px - x) < 40 and top < y + 12 and base > y for px, top, base in shadows)

    end = min((BW - .1, 2.2, 4.6), key=hidden)
    x, y = iso(bx + end, by + BD - .12)
    return (f'<text transform="matrix({CX:.3f} .5 {-CX:.3f} .5 {x:.1f} {y:.1f})" font-size="23" '
            f'font-weight="700" text-anchor="end" fill="#9cc9dd">{first:%b}</text>')


def city(days, totals, months, today):
    full_w = COLS * BW + (COLS - 1) * STREET + 2 * MARGIN
    full_d = ROWS * BD + (ROWS - 1) * STREET + 2 * MARGIN
    peak = max((c for c, _ in days.values()), default=0)
    scale = min(1, math.sqrt(40 / peak)) if peak else 1

    sky = random.Random(7)
    body = [f'<rect width="{W}" height="{H}" rx="16" fill="#0e2024"/>']
    body += [f'<circle cx="{sky.uniform(20, W-20):.0f}" cy="{sky.uniform(16, 330):.0f}" '
             f'r="{sky.choice((.8, 1, 1.4))}" fill="{INK}" opacity="{sky.uniform(.2, .6):.2f}"/>' for _ in range(70)]

    # The slab the city stands on.
    left, front, right = iso(0, full_d), iso(full_w, full_d), iso(full_w, 0)
    down = lambda p: (p[0], p[1] + 14)
    body += [poly([left, front, down(front), down(left)], "#0f242b"),
             poly([front, right, down(right), down(front)], "#0a171b"),
             ground(0, 0, full_w, full_d, "#132a32"), traffic(full_w, full_d)]

    lots, objects, blocks, shadows = [], [], [], []
    for i, first in enumerate(months):
        bx = MARGIN + (i % COLS) * (BW + STREET)
        by = MARGIN + (i // COLS) * (BD + STREET)
        blocks.append((first, bx, by))
        lots.append(ground(bx - .2, by - .2, bx + BW + .2, by + BD + .2, "#19323b"))
        offset = (first.weekday() + 1) % 7  # Sunday first, like GitHub
        day = first
        while day.month == first.month:
            slot = offset + day.day - 1
            x, y = bx + slot % 7 + .5, by + slot // 7 + .5
            count, level = days.get(day, (0, 0))
            rng = random.Random(day.toordinal())
            px, py = iso(x, y)
            lots.append(ground(x - .44, y - .44, x + .44, y + .44, "#21414d" if day <= today else "#162d36"))
            if count:
                height = 8 + 28 * math.sqrt(count) * scale
                art = building(count, level, height, rng)
                shadows.append((px, py - height, py))
                unit = "contribution" if count == 1 else "contributions"
                objects.append((x + y, f'<g transform="translate({px:.1f} {py:.1f})"><g class="rise" '
                                f'style="animation-delay:{i*.09:.2f}s"><title>{day}: {count} {unit}</title>{art}</g></g>'))
            elif day <= today and rng.random() < .2:
                objects.append((x + y, f'<g transform="translate({px:.1f} {py:.1f})">{tree(rng)}</g>'))
            day += dt.timedelta(1)
    labels = [month_label(first, bx, by, shadows) for first, bx, by in blocks]
    body += lots + labels + [art for _, art in sorted(objects, key=lambda o: o[0])]

    # Captions sit in the four empty corners around the diamond.
    total = sum(c for c, _ in days.values())
    body += [text(48, 92, f"{total:,}", 64, INK, 700),
             text(50, 126, "contributions", 24, MUTED),
             text(50, 156, f"{months[0]:%b %Y} to {today:%b %Y}", 20, MUTED)]
    if peak:
        best = max(days, key=lambda d: (days[d][0], d))
        body += [text(W - 48, 72, "Tallest building", 20, MUTED, anchor="end"),
                 text(W - 48, 106, f"{best.day} {best:%B}", 30, INK, 700, "end"),
                 text(W - 48, 136, f"{peak} contributions", 20, MUTED, anchor="end")]
    top = max(totals.values(), default=0) or 1
    y = H - 44 - 30 * (len(totals) - 1)
    body.append(text(50, y - 34, "Year by year", 20, MUTED))
    for year, n in totals.items():
        shown = any(m.year == year for m in months)
        body += [text(50, y, year, 20, INK if shown else MUTED),
                 f'<rect x="110" y="{y-13}" width="{max(3, 150*n/top):.0f}" height="12" rx="2" '
                 f'fill="{ACCENT if shown else "#35576a"}"/>',
                 text(120 + max(3, 150 * n / top), y, f"{n:,}", 20, MUTED)]
        y += 30
    body += [text(W - 48, H - 74, "One block per month", 20, MUTED, anchor="end"),
             text(W - 48, H - 44, "One building per active day", 20, MUTED, anchor="end")]

    style = (f"text{{font-family:{FONT}}}.lane{{stroke:#35576a;stroke-width:1.4;stroke-dasharray:8 9}}"
             ".rise{animation:rise .9s cubic-bezier(.2,.8,.2,1) backwards}"
             "@keyframes rise{from{transform:scaleY(0)}}"
             ".beacon{animation:blink 2.4s steps(2,jump-none) infinite}@keyframes blink{to{opacity:.25}}"
             "@media(prefers-reduced-motion:reduce){.rise,.beacon{animation:none}}")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="Isometric city of {total} contributions"><style>{style}</style>{"".join(body)}</svg>')


def landmark(repo):
    lang = repo["primaryLanguage"] or {"name": "Code", "color": ACCENT}
    lines = textwrap.wrap(repo["description"] or "", 44)
    if len(lines) > 3:
        lines = lines[:2] + [textwrap.shorten(" ".join(lines[2:]), 44, placeholder="…")]
    body = ['<rect width="440" height="170" rx="12" fill="#132a32"/>', text(24, 42, repo["name"], 22, INK, 700)]
    body += [text(24, 72 + i * 22, line, 15, "#b4d0dc") for i, line in enumerate(lines)]
    body += [f'<circle cx="30" cy="143" r="6" fill="{lang["color"] or ACCENT}"/>', text(44, 148, lang["name"], 15, MUTED)]
    if repo["stargazerCount"]:
        n = repo["stargazerCount"]
        body.append(text(416, 148, f"{n} star{'s' if n != 1 else ''}", 15, MUTED, anchor="end"))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="440" height="170" viewBox="0 0 440 170">'
            f"<style>text{{font-family:{FONT}}}</style>{''.join(body)}</svg>")


def header(title, tagline, history, today):
    """The profile banner: a trail rising over a skyline of the last 52 weeks.

    Each building is one week of contributions. The trail follows the rooftops,
    then climbs and ends in a small arrow.
    """
    hw, hh, ground = 1280, 360, 338
    weeks = []
    for i in range(52):
        end = today - dt.timedelta(7 * (51 - i))
        weeks.append(sum(history.get(end - dt.timedelta(d), 0) for d in range(7)))
    peak = max(weeks) or 1

    rng = random.Random(5)
    body = [f'<rect width="{hw}" height="{hh}" rx="18" fill="url(#sky)"/>',
            '<rect width="1280" height="360" rx="18" fill="url(#haze)"/>']
    body += [f'<circle cx="{rng.uniform(20, hw-20):.0f}" cy="{rng.uniform(14, 210):.0f}" r="{rng.choice((.7, 1, 1.3))}" '
             f'fill="{INK}" opacity="{rng.uniform(.15, .6):.2f}"/>' for _ in range(80)]

    # Far skyline for depth: no data, just texture.
    x, far = 0.0, []
    while x < hw:
        w = rng.uniform(18, 46)
        far.append(f'M{x:.1f} {ground}V{ground - rng.uniform(26, 92):.1f}h{w:.1f}V{ground}z')
        x += w + rng.uniform(0, 6)
    body.append(f'<path d="{"".join(far)}" fill="#10283a"/>')

    # Near skyline: one building per week.
    step = 1110 / 52  # the skyline stops short of the right edge, leaving room for the climb
    tops, lit, dark, near = [], [], [], []
    for i, n in enumerate(weeks):
        w = step - 3
        x0 = i * step + 1.5
        h = 16 + 132 * math.sqrt(n / peak)
        top = ground - h
        tops.append((x0 + w / 2, top))
        near.append(f'M{x0:.1f} {ground}V{top:.1f}h{w:.1f}V{ground}z')
        wrng = random.Random(i)
        for wy in range(int(top) + 7, ground - 8, 9):
            for wx in (x0 + 4, x0 + w / 2 - 1.5, x0 + w - 7):
                on = wrng.random() < (.12 + .7 * n / peak if n else .05)
                (lit if on else dark).append(f'M{wx:.1f} {wy}h3v4h-3z')
    body += [f'<path d="{"".join(near)}" fill="url(#tower)"/>',
             f'<path d="{"".join(dark)}" fill="#0f2742"/>',
             f'<path d="{"".join(lit)}" fill="{INK}" opacity=".85"/>',
             f'<rect y="{ground}" width="{hw}" height="{hh-ground}" fill="#0a171b"/>']

    # The trail: smoothed rooftops, then the climb to the arrow.
    pts = [(0, tops[0][1] - 26)]
    for k in range(0, 52, 4):
        xs, ys = zip(*tops[k:k + 4])
        pts.append((sum(xs) / len(xs), min(ys) - 26))
    pts = [p for p in pts if p[0] < 1010]  # leave room for a smooth climb
    pts += [(1062, min(y for _, y in tops[-6:]) - 34), (1176, 104)]
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for a, b in zip(pts[:-2], pts[1:-1]):
        mx = (a[0] + b[0]) / 2
        d += f"C{mx:.1f} {a[1]:.1f} {mx:.1f} {b[1]:.1f} {b[0]:.1f} {b[1]:.1f}"
    # The last stretch leaves flat and arrives climbing, so the arrow points up and right.
    (ax, ay), (bx, by) = pts[-2], pts[-1]
    c2 = (bx - (bx - ax) * .35, by + (ay - by) * .3)
    d += f"C{ax + (bx - ax) * .45:.1f} {ay:.1f} {c2[0]:.1f} {c2[1]:.1f} {bx:.1f} {by:.1f}"
    length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) * 1.15
    angle = math.degrees(math.atan2(by - c2[1], bx - c2[0]))
    body += [f'<path d="{d}" fill="none" stroke="url(#trail)" stroke-width="7" stroke-linecap="round" '
             f'opacity=".35" filter="url(#glow)" class="draw" style="--len:{length:.0f}"/>',
             f'<path d="{d}" fill="none" stroke="url(#trail)" stroke-width="2.4" stroke-linecap="round" '
             f'class="draw" style="--len:{length:.0f}"/>']

    chevron = "M-11 -7L0 0L-11 7"
    body.append(f'<g transform="translate({bx:.1f} {by:.1f}) rotate({angle:.1f})"><g class="fly">'
                f'<path d="{chevron}" fill="none" stroke="#39b3e3" stroke-width="7" stroke-linecap="round" '
                f'stroke-linejoin="round" opacity=".45" filter="url(#glow)"/>'
                f'<path d="{chevron}" fill="none" stroke="{INK}" stroke-width="2.6" stroke-linecap="round" '
                f'stroke-linejoin="round"/></g></g>')

    body += [text(64, 138, title, 76, INK, 800).replace("<text ", '<text letter-spacing="-1.5" '),
             text(68, 182, tagline, 25, ACCENT, 600)]

    style = (f"text{{font-family:{FONT}}}"
             ".draw{stroke-dasharray:var(--len);animation:draw 2.6s cubic-bezier(.5,0,.2,1) backwards}"
             "@keyframes draw{from{stroke-dashoffset:var(--len)}}"
             ".fly{animation:fly 2.6s cubic-bezier(.5,0,.2,1) backwards}"
             "@keyframes fly{from{transform:translateX(-40px);opacity:0}70%{opacity:0}}"
             "@media(prefers-reduced-motion:reduce){.draw,.fly{animation:none}}")
    defs = ('<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b1a24"/>'
            '<stop offset="1" stop-color="#14304a"/></linearGradient>'
            '<radialGradient id="haze" cx=".88" cy=".28" r=".55"><stop offset="0" stop-color="#1a68ad" stop-opacity=".35"/>'
            '<stop offset="1" stop-color="#1a68ad" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="tower" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1c4f7e"/>'
            '<stop offset="1" stop-color="#112b44"/></linearGradient>'
            '<linearGradient id="trail" x1="0" x2="1"><stop offset="0" stop-color="#39b3e3" stop-opacity=".3"/>'
            '<stop offset=".55" stop-color="#39b3e3"/><stop offset="1" stop-color="#ddfbfd"/></linearGradient>'
            '<filter id="glow" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="4"/></filter>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{hw}" height="{hh}" viewBox="0 0 {hw} {hh}" role="img" '
            f'aria-label="{escape(title)}, {escape(tagline)}"><style>{style}</style><defs>{defs}'
            f'<clipPath id="card"><rect width="{hw}" height="{hh}" rx="18"/></clipPath></defs>'
            f'<g clip-path="url(#card)">{"".join(body)}</g></svg>')


def button(label, back=False):
    """A badge-style link button: towers and a forward arrow, or a back arrow."""
    if back:
        icon = (f'<path d="M27 13l-7 7l7 7" fill="none" stroke="{INK}" stroke-width="2.4" '
                'stroke-linecap="round" stroke-linejoin="round"/>')
    else:
        icon = ""
        for x, h, shade in ((14, 12, "#aceaf7"), (22, 20, "#ddfbfd"), (30, 9, "#aceaf7")):
            icon += (f'<path d="M{x} {33-h}l4 -2v{h}l-4 2z" fill="{shade}"/>'
                     f'<path d="M{x+4} {31-h}l4 2v{h}l-4 -2z" fill="#39b3e3"/>'
                     f'<path d="M{x} {33-h}l4 -2l4 2l-4 2z" fill="#ffffff"/>')
    width = 60 + len(label) * 11 + (16 if back else 44)
    arrow = "" if back else (f'<path d="M{width-26} 15l6 5l-6 5" fill="none" stroke="{ACCENT}" '
                             'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="40" viewBox="0 0 {width} 40" '
            f'role="img" aria-label="{label.title()}">'
            f"<style>text{{font-family:{FONT};font-size:13px}}</style>"
            f'<rect width="{width}" height="40" rx="6" fill="#193e63"/>'
            f'<path d="M6 0H46V40H6A6 6 0 0 1 0 34V6A6 6 0 0 1 6 0z" fill="#1a68ad"/>{icon}'
            f'<text x="60" y="25" font-weight="700" letter-spacing="2" fill="{INK}">{label}</text>{arrow}</svg>')


def year_page(user, year, years):
    """A page for one past year: back to the profile, the city, then the other years."""
    others = "\n".join(f'  <a href="./year-{y}.md"><img height="40" src="./button-{y}.svg" alt="Visit {y}"/></a>'
                       for y in years if y != year)
    return f"""<p align="left">
  <a href="https://github.com/{user}"><img height="40" src="./button-back.svg" alt="Back to profile"/></a>
</p>

<p align="center">
  <img width="100%" src="./city-{year}.svg" alt="Contribution city for {year}"/>
</p>

<p align="center"><sub>Every building is a day. Taller means more contributions.</sub></p>

<p align="center">
{others}
</p>
"""


def card(title, body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="440" height="210" viewBox="0 0 440 210">'
            f"<style>text{{font-family:{FONT}}}</style>"
            f'<rect width="440" height="210" rx="12" fill="#132a32"/>{text(24, 40, title, 19, INK, 700)}{body}</svg>')


def stats_card(history, repo_count):
    total, active = sum(history.values()), sum(n > 0 for n in history.values())
    cells = [(total, "contributions"), (active, "active days"),
             (longest_streak(history), "day longest streak"), (repo_count, "repositories")]
    body = ""
    for i, (value, label) in enumerate(cells):
        x, y = 24 + i % 2 * 208, 96 + i // 2 * 68
        body += text(x, y, f"{value:,}", 34, ACCENT, 700) + text(x, y + 23, label, 15, MUTED)
    return card("All-time activity", body)


def languages_card(sizes, colours):
    total = sum(sizes.values())
    if not total:
        return card("Languages", text(24, 84, "No code to count yet", 15, MUTED))
    ranked = sorted(sizes.items(), key=lambda item: -item[1])
    top = ranked[:6] if len(ranked) <= 6 else ranked[:5] + [("Other", sum(n for _, n in ranked[5:]))]
    # GitHub's own language colours; "Other" and colourless languages use GitHub's grey.
    shades = [colours.get(name) or "#ededed" for name, _ in top]
    x, body = 24.0, '<clipPath id="bar"><rect x="24" y="62" width="392" height="12" rx="4"/></clipPath><g clip-path="url(#bar)">'
    for (_, size), shade in zip(top, shades):
        width = 392 * size / total
        body += f'<rect x="{x:.1f}" y="62" width="{width:.1f}" height="12" fill="{shade}"/>'
        x += width
    body += "</g>"
    for i, ((name, size), shade) in enumerate(zip(top, shades)):
        x, y = 24 + i % 2 * 208, 110 + i // 2 * 34
        body += (f'<circle cx="{x+6}" cy="{y-5}" r="6" fill="{shade}"/>' + text(x + 20, y, name, 15, INK)
                 + text(x + 184, y, f"{100*size/total:.1f}%", 15, MUTED, anchor="end"))
    return card("Languages", body)


def main():
    user = os.environ["USERNAME"]
    today = dt.datetime.now(dt.timezone.utc).date()
    months = month_starts(today)
    pick_token()
    days, levels = fetch(user, months[0], today)
    history = {day: n for day, (n, _) in levels.items()}
    totals = {}
    for day, n in history.items():
        totals[day.year] = totals.get(day.year, 0) + n
    totals = dict(sorted(totals.items())[-4:])
    sizes, colours, repo_count = fetch_repos(user)
    (OUT / "stats.svg").write_text(stats_card(history, repo_count))
    (OUT / "languages.svg").write_text(languages_card(sizes, colours))
    (OUT / "city.svg").write_text(city(days, totals, months, today))
    if os.environ.get("HEADER_TITLE"):
        (OUT / "header.svg").write_text(header(os.environ["HEADER_TITLE"], os.environ.get("HEADER_TAGLINE", ""),
                                               history, today))
    years = [int(y) for y in os.environ.get("YEARS", "").replace(" ", "").split(",") if y]
    if years:
        (OUT / "button-back.svg").write_text(button("BACK TO PROFILE", back=True))
    for year in years:
        span = [dt.date(year, m, 1) for m in range(1, 13)]
        past = {d: v for d, v in levels.items() if d.year == year}
        (OUT / f"city-{year}.svg").write_text(city(past, totals, span, dt.date(year, 12, 31)))
        (OUT / f"button-{year}.svg").write_text(button(f"VISIT {year}"))
        (OUT / f"year-{year}.md").write_text(year_page(user, year, years))
    for name in filter(None, os.environ.get("LANDMARKS", "").split(",")):
        repo = api("""query($u:String!,$n:String!){repository(owner:$u,name:$n){
            name description isPrivate stargazerCount primaryLanguage{name color}}}""", u=user, n=name.strip())["repository"]
        if repo["isPrivate"]:
            raise SystemExit(f"{name} is private, so it is not drawn on a public profile")
        (OUT / f"landmark-{repo['name']}.svg").write_text(landmark(repo))


if __name__ == "__main__":
    main()
