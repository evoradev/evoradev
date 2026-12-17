"""Update the profile README with recent commits, the current stack and
activity charts.

With a personal access token (GH_PAT secret), commits from private
repositories are included. Private repositories are anonymised by default:
only the date and language are shown, never the repository name or the
commit message. Set SHOW_PRIVATE_DETAILS=true to show everything.

Without a personal token it falls back to public commits only.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import charts  # noqa: E402

USER = os.environ.get("GH_USER", "evoradev")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = os.environ.get("README_PATH", "README.md")
ASSETS = os.environ.get("ASSETS_DIR", "assets")
MAX_COMMITS = int(os.environ.get("MAX_COMMITS", "16"))
SHOW_PRIVATE = os.environ.get("SHOW_PRIVATE_DETAILS", "").lower() == "true"
STACK_DAYS = int(os.environ.get("STACK_DAYS", "90"))       # window for the stack
HISTORY_DAYS = int(os.environ.get("HISTORY_DAYS", "365"))  # window for the charts
TZ_OFFSET = float(os.environ.get("TZ_OFFSET_HOURS", "-3"))
PROFILE_REPO = f"{USER}/{USER}".lower()
NOW = datetime.now(timezone.utc)

# GitHub language name -> Simple Icons slug (used by shields.io)
LOGOS = {
    "C#": "dotnet", "C++": "cplusplus", "Shell": "gnubash",
    "Jupyter Notebook": "jupyter", "Vue": "vuedotjs", "HCL": "terraform",
    "Dockerfile": "docker", "Objective-C": "apple", "HTML": "html5",
    "CSS": "css", "SCSS": "sass", "GDScript": "godotengine",
    "ShaderLab": "unity", "HLSL": "unity",
}


# --- GitHub API ----------------------------------------------------------------

def api(path, params=None, auth=True, body=None):
    url = path if path.startswith("http") else f"https://api.github.com{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-readme-updater",
        **({"Authorization": f"Bearer {TOKEN}"} if TOKEN and auth else {}),
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def paginate(path, params, max_pages=10):
    out = []
    for page in range(1, max_pages + 1):
        batch = api(path, {**params, "per_page": 100, "page": page})
        out.extend(batch)
        if len(batch) < 100:
            break
    return out


def has_personal_token():
    """The default Actions token cannot read /user; a personal token can."""
    if os.environ.get("PAT_SET", "").lower() == "false":
        print("::warning::Secret GH_PAT not found. Create it under Settings > "
              "Secrets and variables > Actions > Repository secrets.")
        return False
    if not TOKEN:
        return False
    try:
        login = api("/user").get("login", "")
    except urllib.error.HTTPError as e:
        print(f"::warning::GH_PAT rejected by GitHub (HTTP {e.code}). "
              "It may be expired, revoked or copied incorrectly.")
        return False
    if login.lower() != USER.lower():
        print(f"::warning::GH_PAT belongs to '{login}', not '{USER}'.")
        return False
    return True


# --- Commits: personal token (public + private) ------------------------------

def commits_with_token():
    since_dt = NOW - timedelta(days=HISTORY_DAYS)
    since = since_dt.isoformat()
    repos = paginate("/user/repos", {
        "affiliation": "owner,collaborator,organization_member", "sort": "pushed",
    }, max_pages=5)
    repos = [r for r in repos
             if not r["fork"] and r["full_name"].lower() != PROFILE_REPO
             and r.get("pushed_at") and r["pushed_at"] >= since[:19]]

    commits, seen = [], set()
    for repo in repos:
        try:
            items = paginate(f"/repos/{repo['full_name']}/commits",
                             {"author": USER, "since": since})
        except urllib.error.HTTPError:
            continue  # empty repository, no access, etc.
        for c in items:
            if c["sha"] in seen:
                continue
            seen.add(c["sha"])
            commits.append({
                "repo": repo["full_name"],
                "private": repo["private"],
                "language": repo["language"],
                "message": c["commit"]["message"],
                "date": c["commit"]["author"]["date"],
                "url": c["html_url"],
            })
    commits.sort(key=lambda c: c["date"], reverse=True)
    print(f"Scanned {len(repos)} repositories pushed in the last {HISTORY_DAYS} days.")
    return commits


def contribution_calendar():
    """Daily contribution counts (includes private ones when enabled on the
    profile). Returns {date: count} and the total, or (None, None)."""
    query = """query($login: String!) { user(login: $login) {
      contributionsCollection { contributionCalendar { totalContributions
        weeks { contributionDays { date contributionCount } } } } } }"""
    try:
        data = api("/graphql", body={"query": query, "variables": {"login": USER}})
        cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    except Exception as e:
        print(f"Contribution calendar unavailable ({e}); using commit counts.")
        return None, None
    days = {d["date"]: d["contributionCount"]
            for w in cal["weeks"] for d in w["contributionDays"]}
    return days, cal["totalContributions"]


# --- Commits: fallback (public only) -------------------------------------------

_lang_cache = {}


def repo_language(full_name):
    if full_name not in _lang_cache:
        try:
            _lang_cache[full_name] = api(
                f"/repos/{full_name}", auth=False).get("language")
        except Exception:
            _lang_cache[full_name] = None
    return _lang_cache[full_name]


def commits_public():
    params = {"q": f"author:{USER}", "sort": "author-date",
              "order": "desc", "per_page": 100}
    items = api("/search/commits", params, auth=False).get("items", [])
    return [{
        "repo": it["repository"]["full_name"],
        "private": False,
        "language": repo_language(it["repository"]["full_name"]),
        "message": it["commit"]["message"],
        "date": it["commit"]["author"]["date"],
        "url": it["html_url"],
    } for it in items
        if it["repository"]["full_name"].lower() != PROFILE_REPO]


# --- README sections -------------------------------------------------------------

def parse_date(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def badge(lang):
    label = urllib.parse.quote(lang.replace("-", "--").replace("_", "__"))
    slug = LOGOS.get(lang, re.sub(r"[^a-z0-9]", "", lang.lower()))
    return (f'<img src="https://img.shields.io/badge/{label}-161b22?style=flat-square'
            f'&logo={slug}&logoColor=white" alt="{lang}"/>')


def commit_row(c):
    date = parse_date(c["date"]).strftime("%b %d")
    lang = escape(c["language"] or "—")
    if c["private"] and not SHOW_PRIVATE:
        repo_cell = f"🔒 Private<br><sub>{lang}</sub>"
        msg_cell = "<sub><i>private</i></sub>"
    else:
        msg = c["message"].splitlines()[0].strip()
        msg = escape(msg if len(msg) <= 40 else msg[:37] + "...")
        repo = c["repo"].split("/", 1)[1] if c["repo"].lower().startswith(
            USER.lower() + "/") else c["repo"]
        if c["private"]:  # links to private repos would 404 for visitors
            repo_cell = f"🔒 {escape(repo)}<br><sub>{lang}</sub>"
            msg_cell = msg
        else:
            repo_cell = (f'<a href="https://github.com/{c["repo"]}">{escape(repo)}</a>'
                         f"<br><sub>{lang}</sub>")
            msg_cell = f'<a href="{c["url"]}">{msg}</a>'
    return f"<tr><td><sub>{date}</sub></td><td>{repo_cell}</td><td>{msg_cell}</td></tr>"


def commit_table(rows):
    head = "<tr><th>Date</th><th>Repository</th><th>Commit</th></tr>"
    return "<table>" + head + "".join(rows) + "</table>"


def build_activity(commits):
    shown = commits[:MAX_COMMITS]
    if not shown:
        return "_No recent commits._"
    rows = [commit_row(c) for c in shown]
    half = -(-len(rows) // 2)
    left, right = rows[:half], rows[half:]
    if not right:
        return commit_table(left)
    return ('<table><tr>'
            f'<td valign="top" width="50%">{commit_table(left)}</td>'
            f'<td valign="top" width="50%">{commit_table(right)}</td>'
            '</tr></table>')


def build_stack(commits):
    cutoff = NOW - timedelta(days=STACK_DAYS)
    counts = Counter(c["language"] for c in commits
                     if c["language"] and parse_date(c["date"]) >= cutoff)
    if not counts:  # nothing in the window: use whatever history there is
        counts = Counter(c["language"] for c in commits if c["language"])
    if not counts:
        return "_Not enough data yet._"
    return "<p>\n  " + "\n  ".join(
        badge(l) for l, _ in counts.most_common(12)) + "\n</p>"


# --- Charts ------------------------------------------------------------------------

def build_charts(commits, calendar, total):
    os.makedirs(ASSETS, exist_ok=True)
    tz = timezone(timedelta(hours=TZ_OFFSET))
    since = NOW - timedelta(days=HISTORY_DAYS)
    recent = [c for c in commits if parse_date(c["date"]) >= since]

    # Weekly totals for the last 52 weeks (from the calendar when available)
    daily = Counter()
    if calendar:
        for d, n in calendar.items():
            daily[d] = n
    else:
        for c in recent:
            daily[parse_date(c["date"]).astimezone(tz).date().isoformat()] += 1
        total = len(recent)
    today = NOW.astimezone(tz).date()
    start = today - timedelta(days=today.weekday() + 51 * 7)
    weeks, last_month = [], None
    for w in range(52):
        wk_start = start + timedelta(days=7 * w)
        count = sum(daily.get((wk_start + timedelta(days=d)).isoformat(), 0) for d in range(7))
        label = ""
        if wk_start.month != last_month and w % 4 == 0 or w == 0:
            label = wk_start.strftime("%b %y")
        last_month = wk_start.month
        weeks.append((label, count))

    repos = {c["repo"] for c in recent}
    private_repos = {c["repo"] for c in recent if c["private"]}
    langs = Counter(c["language"] for c in recent if c["language"]).most_common()
    hours = [0] * 24
    for c in recent:
        hours[parse_date(c["date"]).astimezone(tz).hour] += 1

    sign = "+" if TZ_OFFSET >= 0 else "−"
    tz_label = f"UTC{sign}{abs(TZ_OFFSET):g}"
    lang_svg = charts.languages_card(langs)
    lang_h = int(re.search(r'height="(\d+)"', lang_svg).group(1))
    files = {
        "contributions.svg": charts.contributions_card(
            weeks, total or 0, len(recent), len(repos), len(private_repos)),
        "languages.svg": lang_svg,
        "hours.svg": charts.hours_card(hours, tz_label, height=max(lang_h, 230)),
    }
    if lang_h < 230:  # keep the two side-by-side cards the same height
        files["languages.svg"] = re.sub(
            r'height="\d+" viewBox="0 0 (\d+) \d+"',
            lambda m: f'height="230" viewBox="0 0 {m.group(1)} 230"', lang_svg, count=1)
        files["languages.svg"] = files["languages.svg"].replace(
            f'height="{lang_h - 1}" rx="8"', 'height="229" rx="8"')
    for name, svg in files.items():
        with open(os.path.join(ASSETS, name), "w", encoding="utf-8") as f:
            f.write(svg)


# --- Main ----------------------------------------------------------------------------

def replace_section(content, name, body):
    pattern = re.compile(
        rf"(<!--START:{name}-->).*?(<!--END:{name}-->)", re.DOTALL)
    if not pattern.search(content):
        sys.exit(f"Markers <!--START:{name}--> / <!--END:{name}--> not found.")
    return pattern.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(2)}", content)


def main():
    if has_personal_token():
        print("Personal token found: including private repositories.")
        commits = commits_with_token()
        calendar, total = contribution_calendar()
    else:
        print("No personal token (GH_PAT): showing public commits only.")
        commits = commits_public()
        calendar, total = None, None

    with open(README, encoding="utf-8") as f:
        content = f.read()
    content = replace_section(content, "stack", build_stack(commits))
    content = replace_section(content, "activity", build_activity(commits))
    with open(README, "w", encoding="utf-8") as f:
        f.write(content)
    build_charts(commits, calendar, total)
    print(f"README updated: {len(commits)} commits found, "
          f"{min(len(commits), MAX_COMMITS)} shown; charts written to {ASSETS}/.")


if __name__ == "__main__":
    main()
