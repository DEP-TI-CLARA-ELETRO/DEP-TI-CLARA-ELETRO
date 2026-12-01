import html
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ICONS = {
    "C": "c", "C++": "cplusplus", "CSS": "css", "Dart": "dart",
    "Dockerfile": "docker", "Go": "go", "HTML": "html5", "JavaScript": "javascript",
    "Kotlin": "kotlin", "Lua": "lua", "PHP": "php", "Python": "python",
    "Ruby": "ruby", "Rust": "rust", "SCSS": "sass", "Shell": "gnubash",
    "Swift": "swift", "TypeScript": "typescript", "Vue": "vuedotjs", "YAML": "yaml",
}


def github(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "perfil-github"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request("https://api.github.com" + path, headers=headers), timeout=25) as response:
            return [] if response.status == 204 else json.load(response)
    except HTTPError as error:
        raise SystemExit(f"GitHub API: HTTP {error.code} em {path}. README preservado.") from None
    except (URLError, TimeoutError, ValueError):
        raise SystemExit(f"Falha ao consultar {path}. README preservado.") from None


def paginated(path, **params):
    page = 1
    while True:
        batch = github(f"{path}?{urlencode(dict(params, per_page=100, page=page))}")
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def collect(owner, profile):
    volume, commits = Counter(), Counter()
    uses, projects = defaultdict(set), defaultdict(set)
    names = {}
    for repo in paginated(f"/users/{quote(owner, safe='')}/repos", type="owner"):
        if repo["private"] or repo["fork"] or repo["owner"]["login"].casefold() != owner.casefold():
            continue
        name = repo["name"]
        endpoint = f"/repos/{quote(owner, safe='')}/{quote(name, safe='')}"
        if name.casefold() != profile.casefold():
            for language, size in github(f"{endpoint}/languages").items():
                if size > 0:
                    volume[language] += size
                    uses[language].add(name)

        for person in paginated(f"{endpoint}/contributors", anon="false"):
            if person.get("type") != "User" or not person.get("login"):
                continue
            count = person["contributions"]
            if count > 0:
                key = person["id"]
                names[key] = person["login"]
                commits[key] += count
                projects[key].add(name)
    return volume, uses, commits, names, projects


def escape(value):
    return html.escape(value).replace("|", "&#124;")


def percentage(value, total):
    pct = 100 * value / total
    return "&lt;0,1%" if pct < 0.1 else f"{pct:.1f}%".replace(".", ",")


def repo_links(owner, repos):
    base = f"https://github.com/{quote(owner, safe='')}/"
    return ", ".join(
        f"[{escape(name)}]({base}{quote(name, safe='')})"
        for name in sorted(repos, key=str.casefold)
    )


def render_languages(owner, volume, uses):
    if not volume:
        return "Nenhuma linguagem detectada nos repositórios considerados."
    total = sum(volume.values())
    rows = ["| Linguagem | % do código | Repositórios |", "| :--- | ---: | :--- |"]
    for language, size in sorted(volume.items(), key=lambda item: (-item[1], item[0].casefold())):
        badge = {"label": "", "message": language, "color": "102754", "style": "flat-square"}
        if language in ICONS:
            badge.update(logo=ICONS[language], logoColor="white")
        else:
            badge["label"] = "</>"
        icon = f'![{escape(language)}](https://img.shields.io/static/v1?{urlencode(badge)})'
        rows.append(f"| {icon} | {percentage(size, total)} | {repo_links(owner, uses[language])} |")
    return "\n".join(rows)


def render_team(owner, commits, names, projects):
    if not commits:
        return "Nenhum contribuinte identificado nos repositórios considerados."
    total = sum(commits.values())
    rows = ["| Contribuinte | Commits | % do total | Repositórios |", "| :--- | ---: | ---: | :--- |"]
    for key, count in sorted(commits.items(), key=lambda item: (-item[1], names[item[0]].casefold())):
        login = names[key]
        url = f"https://github.com/{quote(login, safe='')}"
        avatar = f'<img src="https://avatars.githubusercontent.com/u/{key}?s=48" width="24" alt="" />'
        rows.append(f"| {avatar} [@{escape(login)}]({url}) | {count} | {percentage(count, total)} | {repo_links(owner, projects[key])} |")
    return "\n".join(rows)


def replace_section(original, name, block):
    start, end = f"<!-- {name}:inicio -->", f"<!-- {name}:fim -->"
    if original.count(start) != 1 or original.count(end) != 1:
        raise SystemExit(f"Marcadores inválidos para a seção {name}.")
    prefix, rest = original.split(start)
    if end not in rest:
        raise SystemExit(f"Marcadores fora de ordem na seção {name}.")
    _, suffix = rest.split(end)
    return f"{prefix}{start}\n\n{block}\n\n{end}{suffix}"


def main():
    owner, profile = os.environ["PROFILE_OWNER"], os.environ["PROFILE_REPO"]
    volume, uses, commits, names, projects = collect(owner, profile)
    readme = Path("README.md")
    original = readme.read_text(encoding="utf-8")
    updated = replace_section(original, "linguagens", render_languages(owner, volume, uses))
    updated = replace_section(updated, "times", render_team(owner, commits, names, projects))
    if updated != original:
        readme.write_text(updated, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
