#!/usr/bin/env python3
"""Convert GitBook markdown into MkDocs Material markdown.

Usage: gitbook2mkdocs.py SRC_DIR OUT_DIR
SRC_DIR is a GitBook Git Sync space (SUMMARY.md, .gitbook/assets).
OUT_DIR receives docs/ and nav.yml. The source files are not changed.
"""
import html
import json
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

ASSETS_SRC = ".gitbook/assets/"
ASSETS_OUT = "gitbook/assets/"

TAG = re.compile(r"^\s*\{%\s*(end)?([a-z-]+)\s*(.*?)\s*%\}\s*$")
ATTR = re.compile(r'([\w-]+)="([^"]*)"')
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
LIST_ITEM = re.compile(r"^( *)([-*+]|\d+[.)])( +)(.*)$")
ALWAYS_CLOSED = {"hint", "tabs", "tab", "content-ref", "code", "stepper", "step", "columns", "column"}
MAYBE_CLOSED = {"embed", "file"}
HINT_KINDS = {"info": "info", "warning": "warning", "danger": "danger", "success": "success", "tip": "tip"}

warnings = []


def indent(lines, width=4):
    pad = " " * width
    return [pad + line if line.strip() else "" for line in lines]


def fence_tracker():
    state = {"open": None}

    def inside(line):
        m = FENCE.match(line)
        if state["open"]:
            if m and m.group(1)[0] == state["open"][0] and len(m.group(1)) >= len(state["open"]):
                state["open"] = None
            return True
        if m:
            state["open"] = m.group(1)
            return True
        return False

    return inside


def tag_lines(lines):
    inside = fence_tracker()
    for i, line in enumerate(lines):
        if not inside(line):
            m = TAG.match(line)
            if m:
                yield i, bool(m.group(1)), m.group(2), dict(ATTR.findall(m.group(3)))


def find_end(lines, start, name):
    depth = 0
    for i, is_end, tag, _ in tag_lines(lines[start:]):
        if tag != name:
            continue
        depth += -1 if is_end else 1
        if depth == 0:
            return start + i
    return None


def next_tag(lines, start):
    for i, is_end, tag, _ in tag_lines(lines[start + 1:]):
        return start + 1 + i, is_end, tag
    return None, None, None


def first_link(lines):
    m = re.search(r"\[([^\]]+)\]\(([^)]+)\)", "\n".join(lines))
    return (m.group(1), m.group(2)) if m else (None, None)


def video_embed(url):
    m = re.search(r"(?:youtu\.be/|[?&]v=|youtube\.com/embed/)([\w-]{11})", url)
    if m:
        return f"https://www.youtube-nocookie.com/embed/{m.group(1)}"
    m = re.search(r"loom\.com/share/([0-9a-f]+)", url)
    if m:
        return f"https://www.loom.com/embed/{m.group(1)}"
    return None


def render(name, attrs, body, ctx):
    if name == "hint":
        kind = HINT_KINDS.get(attrs.get("style", "info"), "info")
        return ["", f'!!! {kind} ""', ""] + indent(body) + [""]
    if name == "tab":
        title = attrs.get("title", "").replace('"', "'")
        return ["", f'=== "{title}"', ""] + indent(body) + [""]
    if name == "content-ref":
        text, url = first_link(body)
        url = url or attrs.get("url", "")
        text = text or ctx["title_of"](url) or url
        return ["", f"[:material-file-document-outline: {text}]({url}){{ .gb-ref }}", ""]
    if name == "embed":
        url = attrs.get("url", "")
        player = video_embed(url)
        caption = [line for line in body if line.strip()]
        if player:
            out = ["", f'<div class="gb-embed"><iframe src="{player}" allowfullscreen loading="lazy"></iframe></div>', ""]
        else:
            out = ["", f"[:material-link-variant: {url}]({url}){{ .gb-ref }}", ""]
        return out + caption + ([""] if caption else [])
    if name == "file":
        src = attrs.get("src", "")
        label = urllib.parse.unquote(src.rsplit("/", 1)[-1])
        caption = [line for line in body if line.strip()]
        return ["", f"[:material-download: {label}]({src}){{ .gb-ref }}", ""] + caption + ([""] if caption else [])
    if name == "code":
        return code_options(body, attrs)
    if name in {"tabs", "stepper", "step", "columns", "column"}:
        return body
    warnings.append(f"{ctx['page']}: unknown tag {name}")
    return body


def code_options(body, attrs):
    extra = []
    if attrs.get("title"):
        extra.append(f'title="{attrs["title"]}"')
    if attrs.get("lineNumbers") == "true":
        extra.append('linenums="1"')
    out = list(body)
    for i, line in enumerate(out):
        if FENCE.match(line):
            out[i] = line.rstrip() + (" " + " ".join(extra) if extra else "")
            break
    return out


def convert_blocks(lines, ctx):
    out = []
    i = 0
    tags = {idx: (is_end, tag, attrs) for idx, is_end, tag, attrs in tag_lines(lines)}
    while i < len(lines):
        if i not in tags:
            out.append(lines[i])
            i += 1
            continue
        is_end, name, attrs = tags[i]
        if is_end:
            i += 1
            continue
        end = None
        if name in ALWAYS_CLOSED:
            end = find_end(lines, i, name)
        elif name in MAYBE_CLOSED:
            j, j_end, j_tag = next_tag(lines, i)
            end = j if j_end and j_tag == name else None
        if end is None and name in ALWAYS_CLOSED:
            warnings.append(f"{ctx['page']}: unclosed {name}")
            end = len(lines)
        body = convert_blocks(lines[i + 1:end], ctx) if end else []
        out.extend(render(name, attrs, body, ctx))
        i = (end + 1) if end else i + 1
    return out


def reindent_lists(lines):
    """GitBook nests list items by 2 or 3 spaces; Python-Markdown needs 4."""
    out = []
    stack = []  # (orig_content_col, new_content_col)
    fence, fence_delta = None, 0
    prev_blank = True
    for line in lines:
        if fence:
            out.append(shift(line, fence_delta))
            mark = line.strip()
            if mark.startswith(fence) and set(mark) == {fence[0]}:
                fence = None
            continue
        stripped = line.lstrip(" ")
        col = len(line) - len(stripped)
        if not stripped:
            out.append(line)
            prev_blank = True
            continue
        item = LIST_ITEM.match(line)
        if item:
            while stack and col < stack[-1][0]:
                stack.pop()
            new_col = stack[-1][1] if stack else col
            stack.append((col + len(item.group(2)) + len(item.group(3)), new_col + 4))
            out.append(" " * new_col + item.group(2) + " " + item.group(4))
            prev_blank = False
            continue
        if stack and col == 0 and not prev_blank:
            out.append(line)
            continue
        while stack and col < stack[-1][0]:
            stack.pop()
        delta = (stack[-1][1] - stack[-1][0]) if stack else 0
        out.append(shift(line, delta))
        opener = FENCE.match(line)
        if opener:
            fence, fence_delta = opener.group(1), delta
        prev_blank = False
    return out


def shift(line, delta):
    if delta > 0:
        return " " * delta + line if line.strip() else line
    if delta < 0:
        lead = len(line) - len(line.lstrip(" "))
        return line[min(lead, -delta):]
    return line


PRE = re.compile(r'<pre[^>]*class="language-(\w+)"[^>]*>\s*<code[^>]*>(.*?)</code>\s*</pre>', re.S)


def pre_to_fence(m):
    lang, body = m.group(1), m.group(2)
    lines = []
    marked = []
    strong = False
    for raw in body.split("\n"):
        hit = strong
        text = ""
        for part in re.split(r"(<[^>]+>)", raw):
            if part.startswith("<strong"):
                strong = True
            elif part.startswith("</strong"):
                strong = False
            elif part.startswith("<"):
                continue
            else:
                text += part
                hit = hit or (strong and part.strip() != "")
        lines.append(html.unescape(text))
        marked.append(hit and text.strip() != "")
    while lines and not lines[-1].strip():
        lines.pop()
    hl = " ".join(str(i + 1) for i, flag in enumerate(marked[: len(lines)]) if flag)
    opts = f' hl_lines="{hl}"' if hl else ""
    return "\n".join([f"```{lang}{opts}"] + lines + ["```"])


FIGURE = re.compile(r"(?:<div[^>]*>\s*)?<figure>(.*?)</figure>(?:\s*</div>)?", re.S)


def figure_to_md(m, ctx):
    inner = m.group(1)
    img = re.search(r"<img\s([^>]*)>", inner)
    if not img:
        return m.group(0)
    attrs = dict(ATTR.findall(img.group(1)))
    src = ctx["fix_src"](html.unescape(attrs.get("src", "")))
    alt = html.unescape(attrs.get("alt", "")).replace("[", "(").replace("]", ")")
    extra = ' width="%s"' % attrs["width"] if attrs.get("width") else ""
    extra += "".join(f" .{name}" for name in attrs.get("class", "").split())
    cap = re.search(r"<figcaption>(.*?)</figcaption>", inner, re.S)
    caption = re.sub(r"</?p>", "", cap.group(1)).strip() if cap else ""
    dark = re.search(r'<source[^>]*srcset="([^"]*)"[^>]*prefers-color-scheme: dark', inner)
    images = f"![{alt}]({quote_target(src)}){{ loading=lazy{extra} }}"
    if dark:
        dsrc = quote_target(ctx["fix_src"](html.unescape(dark.group(1))))
        images = (f"![{alt}]({quote_target(src)}#only-light){{ loading=lazy{extra} }}"
                  f"![{alt}]({dsrc}#only-dark){{ loading=lazy{extra} }}")
    figcap = f"<figcaption>{caption}</figcaption>" if caption else ""
    return f'\n<figure markdown="span">{images}{figcap}</figure>\n'


def quote_target(target):
    if re.match(r"^[a-z]+:", target):
        return target
    return urllib.parse.quote(urllib.parse.unquote(target), safe="/#?=&.-_~%")


LINK = re.compile(r"(!?\[(?:[^\[\]]|\[[^\]]*\])*\])\((<[^>]+>|[^()\s]*(?:\([^()]*\)[^()\s]*)*)((?:\s+\"[^\"]*\")?)\)")


def outside_code(text, func):
    out, prose = [], []
    fence = None
    for line in text.split("\n"):
        mark = line.strip()
        if fence is None and FENCE.match(line):
            out.append(func("\n".join(prose)))
            prose, fence = [], FENCE.match(line).group(1)
            out.append(line)
        elif fence is not None:
            out.append(line)
            if mark.startswith(fence) and set(mark) == {fence[0]}:
                fence = None
        else:
            prose.append(line)
    out.append(func("\n".join(prose)))
    return "\n".join(out)


def fix_links(text, ctx):
    def repl(m):
        target = m.group(2)
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        target = ctx["fix_src"](target.replace("\\_", "_"))
        return f"{m.group(1)}({quote_target(target)}{m.group(3)})"

    return outside_code(text, lambda prose: LINK.sub(repl, prose))


def make_fix_src(page_path, docs_root):
    def fix(target):
        if re.match(r"^([a-z]+:|#|mailto:)", target):
            return target
        target = target.replace(ASSETS_SRC, ASSETS_OUT)
        path, _, frag = target.partition("#")
        if path == "" or path.endswith("/"):
            base = (page_path.parent / urllib.parse.unquote(path or "./")).resolve()
            for name in ("README.md", "index.md"):
                if (base / name).exists():
                    path = (path or "./") + name
                    break
        return path + ("#" + frag if frag else "")

    return fix


def heading_anchors(text):
    return outside_code(text, lambda prose: re.sub(r'^(#{1,6} .*?)\s*<a href="#([^"]+)" id="\2"></a>\s*$', r"\1 { #\2 }", prose, flags=re.M))


def split_front_matter(text):
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end > 0:
            return text[: end + 5], text[end + 5:]
    return "", text


def description_of(front):
    m = re.search(r"^description:\s*(>-?\s*\n)?(.*?)(?=^\S|\Z)", front.strip("-\n") + "\n", re.S | re.M)
    if not m:
        return ""
    return " ".join(part.strip() for part in m.group(2).splitlines()).strip().strip("'\"")


def insert_description(body, desc):
    if not desc:
        return body
    m = re.search(r"^# .*$", body, re.M)
    if not m:
        return f"{desc}\n{{ .gb-description }}\n\n{body}"
    return body[: m.end()] + f"\n\n{desc}\n{{ .gb-description }}\n" + body[m.end():]


def convert_page(text, page_path, docs_root, title_of, page_name):
    front, body = split_front_matter(text)
    ctx = {"page": page_name, "title_of": title_of, "fix_src": make_fix_src(page_path, docs_root)}
    body = PRE.sub(pre_to_fence, body)
    body = FIGURE.sub(lambda m: figure_to_md(m, ctx), body)
    lines = reindent_lists(body.split("\n"))
    lines = convert_blocks(lines, ctx)
    body = "\n".join(lines)
    body = heading_anchors(body)
    body = fix_links(body, ctx)
    body = insert_description(body, description_of(front))
    body = outside_code(body, lambda prose: re.sub(r"\n{3,}", "\n\n", prose))
    return front + body


ITEM = re.compile(r"^(\s*)[*-] \[(.*)\]\((.*)\)\s*$")


def parse_summary(text):
    top = []
    current = top
    stack = []
    for line in text.splitlines():
        if line.startswith("## "):
            section = {"title": line[3:].strip(), "path": None, "children": []}
            top.append(section)
            current = section["children"]
            stack = []
            continue
        m = ITEM.match(line)
        if not m:
            continue
        level = len(m.group(1).replace("\t", "  ")) // 2
        node = {"title": m.group(2).replace("\\", ""), "path": m.group(3), "children": []}
        while stack and stack[-1][0] >= level:
            stack.pop()
        (stack[-1][1]["children"] if stack else current).append(node)
        stack.append((level, node))
    return top


def nav_entry(node):
    if not node["children"]:
        return {node["title"]: node["path"]}
    items = [node["path"]] if node["path"] else []
    return {node["title"]: items + [nav_entry(child) for child in node["children"]]}


def walk(nodes):
    for node in nodes:
        yield node
        yield from walk(node["children"])


def nav_yaml(entries, depth=0):
    out = []
    pad = "  " * depth
    for entry in entries:
        if isinstance(entry, str):
            out.append(f"{pad}- {json.dumps(entry, ensure_ascii=False)}")
            continue
        (title, value), = entry.items()
        if isinstance(value, str):
            out.append(f"{pad}- {json.dumps(title, ensure_ascii=False)}: {json.dumps(value, ensure_ascii=False)}")
        else:
            out.append(f"{pad}- {json.dumps(title, ensure_ascii=False)}:")
            out.extend(nav_yaml(value, depth + 1))
    return out


def build(src, out):
    src, out = Path(src).resolve(), Path(out).resolve()
    docs = out / "docs"
    if out.exists():
        shutil.rmtree(out)
    docs.mkdir(parents=True)
    tree = parse_summary((src / "SUMMARY.md").read_text())
    pages = [n["path"] for n in walk(tree) if n["path"] and not re.match(r"^[a-z]+:", n["path"])]
    titles = {n["path"]: n["title"] for n in walk(tree) if n["path"]}

    def title_of(url):
        path = url.split("#")[0]
        for key in (path, path.rstrip("/") + "/README.md"):
            if key in titles:
                return titles[key]
        return None

    shutil.copytree(src / ".gitbook" / "assets", docs / ASSETS_OUT)
    for page in pages:
        source = src / page
        if not source.exists():
            warnings.append(f"SUMMARY page missing: {page}")
            continue
        target = docs / page
        target.parent.mkdir(parents=True, exist_ok=True)
        rel_title = lambda url, base=Path(page).parent: title_of(
            str(Path(urllib.parse.unquote(url)).as_posix()) if url.startswith("/") else
            (base / urllib.parse.unquote(url)).as_posix().replace("./", ""))
        target.write_text(convert_page(source.read_text(), source, src, rel_title, page))
    nav = [nav_entry(node) if node["path"] or not node["children"] else
           {node["title"]: [nav_entry(c) for c in node["children"]]} for node in tree]
    (out / "nav.yml").write_text("nav:\n" + "\n".join(nav_yaml(nav, 1)) + "\n")
    for warning in warnings:
        print("warning:", warning, file=sys.stderr)
    print(f"converted {len(pages)} pages into {docs}")


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
