"""MkDocs hook: write llms.txt, llms-full.txt and a .md copy of each page.

A page served at /foo/bar/ gets its markdown at /foo/bar.md (the GitBook URL scheme).
"""
import posixpath
import re
from pathlib import Path

_pages = {}
_nav = None


def on_nav(nav, config, files):
    global _nav
    _nav = nav
    return nav


def md_path(url):
    return (url.rstrip("/") or "index") + ".md"


def clean(markdown, page, site_url):
    text = re.sub(r"^\{ [.#][^}\n]*\}$", "", markdown, flags=re.M)
    text = re.sub(r"\)\{ [^}\n]*\}", ")", text)
    text = re.sub(r'<figure markdown="span">(.*?)(?:<figcaption>(.*?)</figcaption>)?</figure>',
                  lambda m: m.group(1) + (f"\n\n*{m.group(2)}*" if m.group(2) else ""), text)

    def absolute(m):
        target = m.group(2)
        if re.match(r"^([a-z]+:|#)", target):
            return m.group(0)
        path, _, frag = target.partition("#")
        src = posixpath.normpath(posixpath.join(posixpath.dirname(page.file.src_uri), path))
        if src in _pages:
            target = site_url + md_path(_pages[src]["url"]) + ("#" + frag if frag else "")
        elif not path.endswith(".md"):
            target = site_url + posixpath.normpath(posixpath.join(posixpath.dirname(page.url.rstrip("/") + "/x"), path))
        return f"{m.group(1)}({target})"

    text = re.sub(r"(!?\[[^\]]*\])\(([^)\s]+)\)", absolute, text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def on_page_markdown(markdown, page, config, files):
    _pages[page.file.src_uri] = {
        "url": page.url,
        "title": page.title,
        "description": page.meta.get("description", ""),
        "page": page,
        "markdown": markdown,
    }
    return markdown


def entries(items, site_url, depth=0):
    lines = []
    pad = "  " * depth
    for item in items:
        if item.is_page:
            info = _pages.get(item.file.src_uri, {})
            desc = f": {info['description']}" if info.get("description") else ""
            lines.append(f"{pad}- [{item.title}]({site_url}{md_path(item.url)}){desc}")
        elif item.is_section:
            index = next((c for c in item.children if c.is_page and c.is_index), None)
            if index:
                info = _pages.get(index.file.src_uri, {})
                desc = f": {info['description']}" if info.get("description") else ""
                lines.append(f"{pad}- [{item.title}]({site_url}{md_path(index.url)}){desc}")
            else:
                lines.append(f"{pad}- {item.title}")
            children = [c for c in item.children if c is not index]
            lines += entries(children, site_url, depth + 1)
        else:
            lines.append(f"{pad}- [{item.title}]({item.url})")
    return lines


def on_post_build(config):
    site_dir = Path(config["site_dir"])
    site_url = config["site_url"] or "/"
    copies = []
    for info in _pages.values():
        text = clean(info["markdown"], info["page"], site_url)
        names = [md_path(info["url"])] + (["activeloop.md"] if info["url"] == "" else [])
        for name in names:
            target = site_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        copies.append(text)
    head = [f"# {config['site_name']}", "", f"> {config['site_description']}", "",
            "Markdown versions of the pages are available by appending `.md` to page URLs.", "", "## Pages", ""]
    listed = {page.file.src_uri for page in _nav.pages}
    hidden = [f"- [{info['title']}]({site_url}{md_path(info['url'])})"
              for src, info in _pages.items() if src not in listed]
    other = ["", "## Other pages", ""] + hidden if hidden else []
    (site_dir / "llms.txt").write_text("\n".join(head + entries(_nav.items, site_url) + other) + "\n")
    (site_dir / "llms-full.txt").write_text("\n\n---\n\n".join(copies))
