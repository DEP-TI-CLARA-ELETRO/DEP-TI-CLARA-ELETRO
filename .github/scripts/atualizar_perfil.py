import html
import json
import os
from base64 import b64encode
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


def github(path, private=False):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "perfil-github"}
    if token := os.environ.get("LANG_STATS_TOKEN" if private else "GITHUB_TOKEN", "").strip():
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request("https://api.github.com" + path, headers=headers), timeout=25) as response:
            return [] if response.status == 204 else json.load(response)
    except HTTPError as error:
        if private:
            raise SystemExit(f"Falha na consulta privada (HTTP {error.code}). README preservado.") from None
        raise SystemExit(f"GitHub API: HTTP {error.code} em {path}. README preservado.") from None
    except (URLError, TimeoutError, ValueError):
        if private:
            raise SystemExit("Falha na consulta privada. README preservado.") from None
        raise SystemExit(f"Falha ao consultar {path}. README preservado.") from None


def paginated(path, private=False, **params):
    page = 1
    while True:
        batch = github(f"{path}?{urlencode(dict(params, per_page=100, page=page))}", private=private)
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


def include_private_languages(owner, profile, volume):
    private_languages = set()
    seen = set()
    for repo in paginated("/user/repos", private=True, visibility="private",
                          affiliation="owner,collaborator,organization_member"):
        name = repo["name"]
        key = name.casefold()
        if (repo.get("visibility") != "private" or repo["fork"]
                or repo["owner"]["login"].casefold() != owner.casefold()
                or key == profile.casefold() or key in seen):
            continue
        seen.add(key)
        endpoint = f"/repos/{quote(owner, safe='')}/{quote(name, safe='')}/languages"
        for language, size in github(endpoint, private=True).items():
            if size > 0:
                volume[language] += size
                private_languages.add(language)
    return private_languages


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


def render_languages(owner, volume, uses, private_languages):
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
        repos = repo_links(owner, uses.get(language, ()))
        if language in private_languages:
            repos = ", ".join(filter(None, (repos, "**Privados**")))
        rows.append(f"| {icon} | {percentage(size, total)} | {repos} |")
    return "\n".join(rows)


def render_team(owner, commits, names, projects):
    if not commits:
        return "Nenhum contribuinte identificado nos repositórios considerados."
    total = sum(commits.values())
    rows = ["| Contribuinte | Commits | % do total | Repositórios |", "| :--- | ---: | ---: | :--- |"]
    for key, count in sorted(commits.items(), key=lambda item: (-item[1], names[item[0]].casefold())):
        login = names[key]
        url = f"https://github.com/{quote(login, safe='')}"
        avatar = f'<img src="./assets/avatares/{key}.svg" width="32" height="32" alt="" />'
        rows.append(f"| {avatar} [@{escape(login)}]({url}) | {count} | {percentage(count, total)} | {repo_links(owner, projects[key])} |")
    return "\n".join(rows)


def round_avatar(key):
    url = f"https://avatars.githubusercontent.com/u/{int(key)}?s=96"
    with urlopen(url, timeout=15) as response:
        mime = response.headers.get_content_type()
        if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
            raise ValueError("Formato de avatar inesperado")
        image = b64encode(response.read()).decode("ascii")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
        '<defs><clipPath id="circle"><circle cx="48" cy="48" r="46"/></clipPath></defs>'
        f'<image width="96" height="96" href="data:{mime};base64,{image}" '
        'preserveAspectRatio="xMidYMid slice" clip-path="url(#circle)"/>'
        '<circle cx="48" cy="48" r="46" fill="none" stroke="#5CCFFF" stroke-width="2"/>'
        '</svg>\n'
    )


def update_avatars(commits):
    folder = Path("assets/avatares")
    folder.mkdir(parents=True, exist_ok=True)
    active = set()
    for key in commits:
        avatar = folder / f"{key}.svg"
        active.add(avatar)
        try:
            data = round_avatar(key)
        except (URLError, TimeoutError, ValueError):
            if avatar.exists():
                continue
            data = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
                    '<circle cx="48" cy="48" r="46" fill="#102754"/>'
                    '<circle cx="48" cy="36" r="14" fill="#5CCFFF"/>'
                    '<path d="M22 72a26 22 0 0 1 52 0" fill="#5CCFFF"/></svg>\n')
        if not avatar.exists() or avatar.read_text(encoding="utf-8") != data:
            avatar.write_text(data, encoding="utf-8", newline="\n")
    for avatar in folder.glob("*.svg"):
        if avatar.stem.isdecimal() and avatar not in active:
            avatar.unlink()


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
    has_private_token = bool(os.environ.get("LANG_STATS_TOKEN", "").strip())
    if has_private_token:
        private_languages = include_private_languages(owner, profile, volume)
        scope = "Escopo: repositórios públicos e privados acessíveis ao token."
    else:
        print("::warning::LANG_STATS_TOKEN ausente. As linguagens incluem apenas repositórios públicos.")
        private_languages = set()
        scope = "Escopo: apenas repositórios públicos. Os privados não foram consultados."
    readme = Path("README.md")
    original = readme.read_text(encoding="utf-8")
    languages = render_languages(owner, volume, uses, private_languages)
    updated = replace_section(original, "linguagens", f"{scope}\n\n{languages}")
    updated = replace_section(updated, "times", render_team(owner, commits, names, projects))
    update_avatars(commits)
    if updated != original:
        readme.write_text(updated, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
