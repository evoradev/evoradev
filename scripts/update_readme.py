"""Update the profile README with recent commits and the stack behind them.

Fetches the user's latest public commits (GitHub search API), looks up the
primary language of each repository and rewrites the marked sections of
README.md.
"""

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime

USER = os.environ.get("GH_USER", "evoradev")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = os.environ.get("README_PATH", "README.md")
MAX_COMMITS = int(os.environ.get("MAX_COMMITS", "8"))
STACK_SAMPLE = 100  # commits used to build the stack

# GitHub language name -> Simple Icons slug (used by shields.io)
LOGOS = {
    "C#": "dotnet", "C++": "cplusplus", "Shell": "gnubash",
    "Jupyter Notebook": "jupyter", "Vue": "vuedotjs", "HCL": "terraform",
    "Dockerfile": "docker", "Objective-C": "apple", "HTML": "html5",
    "CSS": "css", "SCSS": "sass",
}


def api(path, params=None, auth=True):
    url = f"https://api.github.com{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-readme-updater",
        **({"Authorization": f"Bearer {TOKEN}"} if TOKEN and auth else {}),
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def recent_commits(n):
    params = {"q": f"author:{USER}", "sort": "author-date",
              "order": "desc", "per_page": n}
    try:
        items = api("/search/commits", params).get("items", [])
    except Exception as e:
        print(f"Authenticated search failed ({e}); retrying without token.")
        items = []
    if not items and TOKEN:
        # The Actions token is scoped to this repository; public search
        # works without it.
        items = api("/search/commits", params, auth=False).get("items", [])
    # Ignore automated commits made to the profile repository itself.
    return [it for it in items
            if it["repository"]["full_name"].lower() != f"{USER}/{USER}".lower()]


_lang_cache = {}


def repo_language(full_name):
    if full_name not in _lang_cache:
        try:
            _lang_cache[full_name] = api(f"/repos/{full_name}").get("language")
        except Exception:
            try:
                _lang_cache[full_name] = api(
                    f"/repos/{full_name}", auth=False).get("language")
            except Exception:
                _lang_cache[full_name] = None
    return _lang_cache[full_name]


def badge(lang):
    label = urllib.parse.quote(lang.replace("-", "--").replace("_", "__"))
    slug = LOGOS.get(lang, re.sub(r"[^a-z0-9]", "", lang.lower()))
    return (f'<img src="https://img.shields.io/badge/{label}-161b22?style=flat-square'
            f'&logo={slug}&logoColor=white" alt="{lang}"/>')


def md_escape(text):
    return text.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")


def build_activity(items):
    rows = ["| Date | Repository | Language | Commit |", "|---|---|---|---|"]
    for it in items[:MAX_COMMITS]:
        repo = it["repository"]["full_name"]
        msg = it["commit"]["message"].splitlines()[0].strip()
        if len(msg) > 72:
            msg = msg[:69] + "..."
        date = datetime.fromisoformat(
            it["commit"]["author"]["date"].replace("Z", "+00:00")
        ).strftime("%b %d, %Y")
        lang = repo_language(repo) or "—"
        rows.append(
            f"| {date} | [{repo}](https://github.com/{repo}) | {lang} "
            f"| [{md_escape(msg)}]({it['html_url']}) |"
        )
    if len(rows) == 2:
        return "_No recent public commits._"
    return "\n".join(rows)


def build_stack(items):
    counts = Counter()
    for it in items:
        lang = repo_language(it["repository"]["full_name"])
        if lang:
            counts[lang] += 1
    if not counts:
        return "_Not enough data yet._"
    return "<p>\n  " + "\n  ".join(badge(l) for l, _ in counts.most_common(12)) + "\n</p>"


def replace_section(content, name, body):
    pattern = re.compile(
        rf"(<!--START:{name}-->).*?(<!--END:{name}-->)", re.DOTALL)
    if not pattern.search(content):
        sys.exit(f"Markers <!--START:{name}--> / <!--END:{name}--> not found.")
    return pattern.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(2)}", content)


def main():
    items = recent_commits(STACK_SAMPLE)
    with open(README, encoding="utf-8") as f:
        content = f.read()
    content = replace_section(content, "stack", build_stack(items))
    content = replace_section(content, "activity", build_activity(items))
    with open(README, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"README updated with {min(len(items), MAX_COMMITS)} commits.")


if __name__ == "__main__":
    main()
