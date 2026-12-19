"""Draws the profile's contribution city and landmark cards as SVG.

Each month is a city block, each day a lot, and each building's height is that
day's contribution count. Standard library only.

Env: GITHUB_TOKEN, USERNAME. Optional: LANDMARKS (comma separated public repos).
"""
import datetime as dt
import json
import math
import os
import random
import textwrap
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
    years = sorted(col["contributionYears"])[-4:]
    parts = "".join(f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")'
                    "{contributionCalendar{totalContributions}}" for y in years)
    totals = api("query($u:String!){user(login:$u){" + parts + "}}", u=user)["user"]
    return days, {y: totals[f"y{y}"]["contributionCalendar"]["totalContributions"] for y in years}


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
        body += [text(50, y, year, 20, INK),
                 f'<rect x="110" y="{y-13}" width="{max(3, 150*n/top):.0f}" height="12" rx="2" fill="{ACCENT}"/>',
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


def main():
    user = os.environ["USERNAME"]
    today = dt.datetime.now(dt.timezone.utc).date()
    months = month_starts(today)
    days, totals = fetch(user, months[0], today)
    (OUT / "city.svg").write_text(city(days, totals, months, today))
    for name in filter(None, os.environ.get("LANDMARKS", "").split(",")):
        repo = api("""query($u:String!,$n:String!){repository(owner:$u,name:$n){
            name description isPrivate stargazerCount primaryLanguage{name color}}}""", u=user, n=name.strip())["repository"]
        if repo["isPrivate"]:
            raise SystemExit(f"{name} is private, so it is not drawn on a public profile")
        (OUT / f"landmark-{repo['name']}.svg").write_text(landmark(repo))


if __name__ == "__main__":
    main()
