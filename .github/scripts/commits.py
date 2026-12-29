"""Refresh the profile's public commit counts. Only Python's standard library is needed."""
import json
import os
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
AUTHOR = "denissavishchev"
PROFILE = f"{AUTHOR}/{AUTHOR}"
QUERY = f"author:{AUTHOR} is:public -repo:{PROFILE}"
START, END = "<!-- commits:start -->", "<!-- commits:end -->"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def api(path, **params):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "denissavishchev-profile"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    url = f"https://api.github.com/{path}"
    request = Request(url + ("?" + urlencode(params) if params else ""), headers=headers)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                data = json.load(response)
            if not isinstance(data, dict) or not data.get("incomplete_results"):
                return data
        except HTTPError as exc:
            if exc.code < 500 or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError("Incomplete GitHub search. Keeping the last successful chart.")


def search(qualifier="", page=1, size=100):
    return api("search/commits", q=QUERY + qualifier, per_page=size, page=page)


def author_day(item):
    stamp = item["commit"]["author"]["date"]
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc).date()


def profile_days():
    """Count the author's full main history, including every commit in a fresh push."""
    meta = api(f"repos/{PROFILE}")
    if meta["private"] or meta["default_branch"] != "main":
        raise RuntimeError("Expected the public profile with default branch main.")
    ref = os.getenv("PROFILE_SHA", "main")
    commits = {}
    page = 1
    while True:
        items = api(f"repos/{PROFILE}/commits", sha=ref, author=AUTHOR, per_page=100, page=page)
        for item in items:
            if item["sha"] in commits or (item.get("author") or {}).get("login") != AUTHOR:
                raise RuntimeError("Unexpected author or duplicate commit on the profile.")
            commits[item["sha"]] = author_day(item)
        if len(items) < 100:
            return list(commits.values())
        page += 1


def authored_days(first, last):
    # Search exposes at most 1,000 items per query. Split longer periods if needed.
    dates = f" author-date:{first}..{last}"
    data = search(dates)
    count = data["total_count"]
    if count > 1000:
        if first == last:
            raise RuntimeError("Search limit exceeded in one day.")
        mid = first + timedelta(days=(last - first).days // 2)
        return authored_days(first, mid) + authored_days(mid + timedelta(days=1), last)
    items = list(data["items"])
    for page in range(2, (count + 99) // 100 + 1):
        items.extend(search(dates, page)["items"])
    if len(items) != count or len({i["url"] for i in items}) != count:
        raise RuntimeError("Search results changed during pagination.")
    if any(i["repository"]["full_name"] == PROFILE or i["repository"]["private"] for i in items):
        raise RuntimeError("Search returned an unexpected repository.")
    return [author_day(i) for i in items]


def window_start(today):
    # A full set of 12 calendar months can include a leap day.
    first_month = date(today.year - int(today.month != 12), today.month % 12 + 1, 1)
    return min(first_month, today - timedelta(days=364))


def metrics(today, total, days):
    if not isinstance(total, int) or total < len(days) or total < 1:
        raise ValueError("Invalid all-time total.")
    if any(not window_start(today) <= d <= today for d in days):
        raise ValueError("Date outside the requested window.")
    counts = [total] + [sum((today - d).days < n for d in days) for n in (365, 30, 7)]
    months = Counter(d.year * 12 + d.month - 1 for d in days)
    latest = today.year * 12 + today.month - 1
    bars = [(m // 12, MONTHS[m % 12], months[m]) for m in range(latest - 11, latest + 1)]
    return counts, bars


def weekly(today, days):
    # Each point is a complete seven-date window ending on the date shown.
    weeks = [0] * 16
    for d in days:
        i = (today - d).days // 7
        if 0 <= i < len(weeks):
            weeks[-1 - i] += 1
    return [(today - timedelta(days=7 * (15 - i)), v) for i, v in enumerate(weeks)]


def short(d):
    return f"{d.day} {MONTHS[d.month-1]}"


def chart(counts, points, dark):
    bg, border, text, muted, grid = (
        ("#0d1117", "#3d444d", "#f0f6fc", "#a9b5c3", "#293440") if dark else
        ("#ffffff", "#d1d9e0", "#1f2328", "#526277", "#e4e9ef"))
    blue, aqua, amber = (("#58a6ff", "#42d3c3", "#ffba55") if dark else
                         ("#0969da", "#008677", "#ae5100"))
    peak = max(v for _, v in points)
    ceiling = max(4, ((peak + 3) // 4) * 4)
    latest = points[-1][0]
    best = max(i for i, (_, v) in enumerate(points) if v == peak)
    desc = ", ".join(f"{short(d)} {d.year}: {v}" for d, v in points)
    out = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="832" height="344" viewBox="0 0 832 344" role="img" aria-labelledby="t d">
<title id="t">Public commits by Denis Savishchev</title>
<desc id="d">Commits per seven days, by period end. {desc}</desc>
<defs>
  <linearGradient id="line"><stop stop-color="{blue}"/><stop offset="1" stop-color="{aqua}"/></linearGradient>
  <linearGradient id="sea" x1="0" x2="0" y1="0" y2="1"><stop stop-color="{aqua}" stop-opacity=".40"/><stop offset="1" stop-color="{blue}" stop-opacity=".015"/></linearGradient>
  <linearGradient id="gold" x1="0" x2=".2" y1="0" y2="1"><stop stop-color="#ffe799"/><stop offset=".46" stop-color="#ffb331"/><stop offset="1" stop-color="#d8750c"/></linearGradient>
  <linearGradient id="glass" x2=".4" y2="1"><stop stop-color="#94f9fa"/><stop offset=".4" stop-color="#127d9a"/><stop offset="1" stop-color="#032441"/></linearGradient>
  <linearGradient id="beam"><stop stop-color="#ffd36c" stop-opacity="0"/><stop offset="1" stop-color="#ffca55" stop-opacity=".44"/></linearGradient>
  <clipPath id="frame"><rect x=".5" y=".5" width="831" height="343" rx="6"/></clipPath>
</defs>
<rect x=".5" y=".5" width="831" height="343" rx="6" fill="{bg}" stroke="{border}"/>
<g clip-path="url(#frame)" font-family="Helvetica Neue,Arial,sans-serif">
<path d="M1 100H831" stroke="{border}"/>
<g transform="translate(740 53)">
  <g fill="none" stroke="{aqua}" stroke-opacity=".16">
    <circle r="39"/><circle r="55"/><circle r="71"/>
    <path d="M-89 0H93 M0 -54V46 M-49 -49L49 49 M-49 49L49 -49" stroke-dasharray="3 5"/>
  </g>
  <path d="M-107 -16 L-33 3 L-33 9 L-107 36Z" fill="url(#beam)"/>
  <g stroke="#864916" stroke-width="1.2" stroke-linejoin="round">
    <path d="M-3 -18V-28Q-3 -32 -8 -32H-12" fill="none" stroke="#dc8821" stroke-width="6"/>
    <rect x="-15" y="-36" width="5" height="8" rx="1.5" fill="#ffca5c"/>
    <rect x="-13" y="-22" width="23" height="12" rx="5" fill="url(#gold)"/>
    <path d="M22 -3H39V5H22" fill="#e59221"/>
    <path d="M32 -12Q48 -13 48 1T32 14" stroke-width="3" stroke="#d88d29" fill="none"/>
    <path d="M38 1C29 -11 46 -11 38 1C46 13 29 13 38 1Z" fill="#ffbc46"/>
    <path d="M-32 1C-32 -22 5 -25 25 -10Q35 1 24 12C3 27 -32 23 -32 1Z" fill="url(#gold)"/>
    <path d="M13 -16Q22 1 13 17" fill="none" stroke="#bd7417"/>
    <circle cx="-16" r="13" fill="#fdc851"/><circle cx="-16" r="10.6" fill="url(#glass)" stroke="#132b3a"/>
    <circle cx="6" cy="-2" r="4.3" fill="url(#glass)"/>
    <path d="M-23 -3Q-21 -8 -15 -8" fill="none" stroke="#defcff" stroke-width="1.7" stroke-linecap="round"/>
    <circle cx="-32" cy="6" r="3.5" fill="#fff7cd" stroke="#ffb83c"/>
  </g>
  <g stroke="{aqua}" stroke-opacity=".68" fill="none">
    <circle cx="53" cy="-6" r="2"/><circle cx="59" cy="-15" r="3.5"/><circle cx="56" cy="-24" r="1.6"/><circle cx="64" cy="-32" r="4.3"/>
  </g>
</g>''']
    def label(x, y, value, size, color, weight=400, align="start"):
        out.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" font-weight="{weight}" fill="{color}">{value}</text>')
    for i, (n, name) in enumerate(zip(counts, ["All time", "Last 365 days", "Last 30 days", "Last 7 days"])):
        x = 26 + 161*i
        label(x, 35, name, 15, muted, 500)
        label(x, 75, f"{n:,}", 34 if n < 100000 else 28, text if i < 3 else aqua, 700)
        if i:
            out.append(f'<path d="M{x-28} 25v50" stroke="{grid}"/>')
    label(26, 136, "Weekly commits", 19, text, 700)
    label(805, 136, f"{short(points[0][0]-timedelta(days=6))} {points[0][0].year if points[0][0].year != latest.year else ''} – {short(latest)} {latest.year}".replace("  ", " "), 14, muted, 500, "end")
    left, base, height, gap = 54, 293, 119, 48
    for tick in range(5):
        y = base - tick*height/4
        label(34, y+5, tick*ceiling//4, 13, muted, 400, "end")
        dash = ' stroke-dasharray="3 5"' if tick else ""
        out.append(f'<path d="M{left} {y}H798" stroke="{grid}"{dash}/>')
    coords = [(left+i*gap, round(base-n*height/ceiling, 2)) for i, (_, n) in enumerate(points)]
    line = "M" + " L".join(f"{x} {y}" for x,y in coords)
    out.append(f'<path d="{line}V{base}H{left}Z" fill="url(#sea)"/>')
    out.append(f'<path d="{line}" fill="none" stroke="url(#line)" stroke-width="3.3" stroke-linejoin="round" stroke-linecap="round"/>')
    for i, ((x,y), (end, n)) in enumerate(zip(coords,points)):
        last, high = i == 15, peak > 0 and i == best
        color = amber if high else aqua if i >= 8 else blue
        if last or high:
            out.append(f'<circle cx="{x}" cy="{y}" r="10" fill="{color}" opacity=".17"/>')
        out.append(f'<circle cx="{x}" cy="{y}" r="{4.9 if high or last else 3.5}" stroke="{color}" stroke-width="2.3" fill="{color if high or last else bg}"><title>{short(end-timedelta(days=6))} – {short(end)}: {n}</title></circle>')
        if n or last:
            label(x, y-13, n, 15, color if high or last else text, 700, "middle")
        if i % 3 == 0:
            label(x, 322, short(end), 14, muted, 500, "middle")
    out.append("</g></svg>")
    return "\n".join(out)+"\n"


def render(today, total, days, root=ROOT):
    counts, bars = metrics(today, total, days)
    points = weekly(today, days)
    caption = f"{short(today)} {today.year} (UTC)"
    alt = (f"Public commits — {counts[0]:,} all time, {counts[1]:,} in 365 days, "
           f"{counts[2]:,} in 30 days and {counts[3]:,} in 7 days. "
           f"Last 16 weeks: {', '.join(str(v) for _,v in points)}.")
    first, last = bars[0], bars[-1]
    content = (f'<picture>\n'
               f'  <source media="(prefers-color-scheme: dark)" srcset="assets/commits.svg">\n'
               f'  <img src="assets/commits-light.svg" width="100%" alt="{alt}">\n'
               f'</picture>\n\n'
               f'<sub>Public commits on default branches · Each point ends a seven-day period · {caption}</sub>\n\n'
               f'<details>\n<summary>Monthly totals · {first[1]} {first[0]} – {last[1]} {last[0]}</summary>\n\n'
               + "\n\n".join(" · ".join(f"{month} **{n}**" for _, month, n in row) for row in (bars[:6],bars[6:]))
               + '\n\n</details>')
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("Missing or repeated commit markers in README.md.")
    result = text[:text.index(START)] + START + "\n" + content + "\n" + text[text.index(END):]
    (root / "assets").mkdir(exist_ok=True)
    outputs = {root / "assets" / name: chart(counts, points, dark)
               for dark, name in [(True, "commits.svg"), (False, "commits-light.svg")]}
    outputs[readme] = result
    for path, content in outputs.items():
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            path.write_text(content, encoding="utf-8")
    print(caption, *counts)


def read_activity(today):
    # GitHub Search can lag behind a push. Read main directly and exclude it
    # from both searches, so indexing cannot double-count the profile later.
    first = window_start(today)
    profile = profile_days()
    other_total = search(size=1)["total_count"]
    others = authored_days(first, today)
    if other_total < len(others) or other_total != search(size=1)["total_count"]:
        raise RuntimeError("Public counts changed during refresh. Retry on the next run.")
    recent = [day for day in profile if first <= day <= today]
    return len(profile) + other_total, recent + others


if __name__ == "__main__":
    now = datetime.now(timezone.utc).date()
    render(now, *read_activity(now))
