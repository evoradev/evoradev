"""Update the profile README with recent commits and the stack behind them.

With a personal access token (GH_PAT secret), commits from private
repositories are included too. Private repositories are anonymised by
default: only the date and language are shown, never the repository name or
the commit message. Set SHOW_PRIVATE_DETAILS=true to show everything.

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

USER = os.environ.get("GH_USER", "evoradev")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = os.environ.get("README_PATH", "README.md")
MAX_COMMITS = int(os.environ.get("MAX_COMMITS", "8"))
SHOW_PRIVATE = os.environ.get("SHOW_PRIVATE_DETAILS", "").lower() == "true"
REPOS_TO_SCAN = int(os.environ.get("REPOS_TO_SCAN", "30"))  # most recently pushed
STACK_DAYS = int(os.environ.get("STACK_DAYS", "90"))        # window for the stack
PROFILE_REPO = f"{USER}/{USER}".lower()

# GitHub language name -> Simple Icons slug (used by shields.io)
LOGOS = {
    "C#": "dotnet", "C++": "cplusplus", "Shell": "gnubash",
    "Jupyter Notebook": "jupyter", "Vue": "vuedotjs", "HCL": "terraform",
    "Dockerfile": "docker", "Objective-C": "apple", "HTML": "html5",
    "CSS": "css", "SCSS": "sass", "GDScript": "godotengine",
    "ShaderLab": "unity", "HLSL": "unity",
}


def api(path, params=None, auth=True):
    url = path if path.startswith("http") else f"https://api.github.com{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-readme-updater",
        **({"Authorization": f"Bearer {TOKEN}"} if TOKEN and auth else {}),
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def has_personal_token():
    """The default Actions token cannot read /user; a personal token can."""
    if not TOKEN:
        return False
    try:
        return api("/user").get("login", "").lower() == USER.lower()
    except urllib.error.HTTPError:
        return False


# --- Commits: personal token (public + private) -----------------------------

def commits_with_token():
    since = (datetime.now(timezone.utc) - timedelta(days=STACK_DAYS)).isoformat()
    repos = api("/user/repos", {
        "affiliation": "owner,collaborator,organization_member",
        "sort": "pushed", "per_page": 100,
    })
    repos = [r for r in repos
             if not r["fork"] and not r["archived"]
             and r["full_name"].lower() != PROFILE_REPO][:REPOS_TO_SCAN]

    commits = []
    for repo in repos:
        try:
            items = api(f"/repos/{repo['full_name']}/commits",
                        {"author": USER, "since": since, "per_page": 30})
        except urllib.error.HTTPError:
            continue  # empty repo, no access to commits, etc.
        for c in items:
            commits.append({
                "repo": repo["full_name"],
                "private": repo["private"],
                "language": repo["language"],
                "message": c["commit"]["message"],
                "date": c["commit"]["author"]["date"],
                "url": c["html_url"],
            })
    commits.sort(key=lambda c: c["date"], reverse=True)
    return commits


# --- Commits: fallback (public only) ----------------------------------------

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


# --- Rendering ---------------------------------------------------------------

def badge(lang):
    label = urllib.parse.quote(lang.replace("-", "--").replace("_", "__"))
    slug = LOGOS.get(lang, re.sub(r"[^a-z0-9]", "", lang.lower()))
    return (f'<img src="https://img.shields.io/badge/{label}-161b22?style=flat-square'
            f'&logo={slug}&logoColor=white" alt="{lang}"/>')


def md_escape(text):
    return text.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")


def build_activity(commits):
    rows = ["| Date | Repository | Language | Commit |", "|---|---|---|---|"]
    for c in commits[:MAX_COMMITS]:
        date = datetime.fromisoformat(
            c["date"].replace("Z", "+00:00")).strftime("%b %d, %Y")
        lang = c["language"] or "—"
        if c["private"] and not SHOW_PRIVATE:
            rows.append(f"| {date} | 🔒 Private | {lang} | _private_ |")
            continue
        msg = c["message"].splitlines()[0].strip()
        if len(msg) > 72:
            msg = msg[:69] + "..."
        repo = c["repo"]
        lock = "🔒 " if c["private"] else ""
        if c["private"]:  # links to private repos would 404 for visitors
            rows.append(f"| {date} | {lock}{repo} | {lang} | {md_escape(msg)} |")
        else:
            rows.append(
                f"| {date} | [{repo}](https://github.com/{repo}) | {lang} "
                f"| [{md_escape(msg)}]({c['url']}) |")
    if len(rows) == 2:
        return "_No recent commits._"
    return "\n".join(rows)


def build_stack(commits):
    counts = Counter(c["language"] for c in commits if c["language"])
    if not counts:
        return "_Not enough data yet._"
    return "<p>\n  " + "\n  ".join(
        badge(l) for l, _ in counts.most_common(12)) + "\n</p>"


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
    else:
        print("No personal token (GH_PAT): showing public commits only.")
        commits = commits_public()

    with open(README, encoding="utf-8") as f:
        content = f.read()
    content = replace_section(content, "stack", build_stack(commits))
    content = replace_section(content, "activity", build_activity(commits))
    with open(README, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"README updated: {len(commits)} commits scanned, "
          f"{min(len(commits), MAX_COMMITS)} shown.")


if __name__ == "__main__":
    main()
