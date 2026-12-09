#!/usr/bin/env python3
"""One-time import of docs.activeloop.ai from the GitBook markdown export.

Usage: import_gitbook_export.py EXPORT_DIR DOCS_DIR
EXPORT_DIR holds the pages fetched as <url>.md (index.md for the root).
The result in DOCS_DIR is the source of the site from now on.
"""
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gitbook2mkdocs  # noqa: E402

SITE = "https://docs.activeloop.ai"
# GitBook URL path -> file in docs/ (pages with children become folder indexes).
PAGES = {
    "": "index.md",
    "setup/quickstart": "setup/quickstart.md",
    "storage-and-credentials": "storage-and-credentials.md",
    "models-and-pricing": "models-and-pricing.md",
    "user-guide/ingesting-with-metadata": "user-guide/ingesting-with-metadata/index.md",
    "user-guide/ingesting-with-metadata/modalities": "user-guide/ingesting-with-metadata/modalities.md",
    "user-guide/filtering-query": "user-guide/filtering-query/index.md",
    "user-guide/filtering-query/query-syntax": "user-guide/filtering-query/query-syntax.md",
    "user-guide/streaming-output": "user-guide/streaming-output.md",
    "user-guide/structure-output": "user-guide/structure-output.md",
    "integrating-mcp": "integrating-mcp.md",
    "customizing-models": "customizing-models.md",
    "api-reference/chat-completions": "api-reference/chat-completions.md",
    "api-reference/files": "api-reference/files.md",
    "api-reference/workspaces": "api-reference/workspaces.md",
}
# Page descriptions as the live llms.txt lists them.
DESCRIPTIONS = {
    "": "Agentic Reasoning on Your Multimodal Data",
    "setup/quickstart": "Upload a document and run a query. All within minutes.",
    "models-and-pricing": "Managed cloud cost is based on consumption for compute and tiered for storage.",
    "user-guide/ingesting-with-metadata": "This guide covers how to upload multiple documents to Activeloop "
    "and interact with your data through the Chat Completions API.",
    "user-guide/ingesting-with-metadata/modalities": "You can upload the following document types",
    "user-guide/filtering-query": "This section provides a detailed guide to the filter expression syntax, "
    "a lightweight query language for filtering data.",
    "user-guide/filtering-query/query-syntax": "Cheatsheet for filtering the data",
}
ALIASES = {"activeloop": "", "index": ""}
IMAGE_URL = re.compile(r'(?:src|srcset)="(https?://[^"]+)"')


def strip_export(text):
    text = text.split("\n", 1)[1] if text.startswith("> For the complete documentation index") else text
    cut = text.find("\n---\n\n# Agent Instructions")
    return (text[:cut] if cut >= 0 else text).strip() + "\n"


def relative(from_file, to_file):
    up = "../" * from_file.count("/")
    return up + to_file


def fix_site_links(text, page_file):
    def repl(m):
        path, frag = m.group(1), m.group(2) or ""
        path = path.removesuffix(".md").strip("/")
        path = ALIASES.get(path, path)
        if path not in PAGES:
            return m.group(0)
        return relative(page_file, PAGES[path]) + frag

    return re.sub(r"https://docs\.activeloop\.ai/?([^\s)\"#]*)(#[^\s)\"]*)?", repl, text)


def fetch_ok(url):
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=60):
            return True
    except urllib.error.HTTPError:
        return False


def drop_dead_pictures(text):
    """A <picture> whose light image is gone keeps its dark image for both schemes."""
    def repl(m):
        dark = re.search(r'<source[^>]*srcset="([^"]+)"', m.group(0))
        img = re.search(r'<img\s[^>]*src="([^"]+)"[^>]*>', m.group(0))
        if not (dark and img) or fetch_ok(img.group(1).replace("&amp;", "&")):
            return m.group(0)
        width = re.search(r'width="([^"]+)"', img.group(0))
        size = f' width="{width.group(1)}"' if width else ""
        return f'<img src="{dark.group(1)}" alt="" class="on-dark"{size}>'

    return re.sub(r"<picture>.*?</picture>", repl, text, flags=re.S)


def download_images(text, page_file, assets):
    def repl(m):
        url = m.group(1).replace("&amp;", "&")
        name = urllib.parse.unquote(urllib.parse.urlsplit(url).path).rsplit("/", 1)[-1]
        stem, _, ext = name.rpartition(".")
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-")[:60]
        local = f"{safe}-{hashlib.sha1(url.encode()).hexdigest()[:8]}.{ext or 'png'}"
        target = assets / local
        if not target.exists():
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=60) as resp:
                target.write_bytes(resp.read())
        attr = m.group(0).split("=", 1)[0]
        return f'{attr}="{relative(page_file, "images/" + local)}"'

    return IMAGE_URL.sub(repl, text)


def schema_type(schema, spec):
    if not schema:
        return "any"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "anyOf" in schema or "oneOf" in schema:
        return " | ".join(schema_type(s, spec) for s in schema.get("anyOf") or schema.get("oneOf"))
    if schema.get("type") == "array":
        return f"array of {schema_type(schema.get('items'), spec)}"
    if "enum" in schema:
        return " | ".join(f"`{v}`" for v in schema["enum"])
    return schema.get("type", "object")


def resolve(schema, spec):
    while schema and "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec["components"]["schemas"].get(name, {})
    return schema or {}


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def properties_table(schema, spec):
    schema = resolve(schema, spec)
    props = schema.get("properties", {})
    if not props:
        return [f"Type: {schema_type(schema, spec)}", ""]
    required = set(schema.get("required", []))
    rows = ["| Name | Type | Required | Description |", "| --- | --- | --- | --- |"]
    for name, prop in props.items():
        desc = prop.get("description", "")
        if "default" in prop:
            desc = (desc + f" Default: `{json.dumps(prop['default'])}`.").strip()
        rows.append(f"| `{name}` | {cell(schema_type(prop, spec))} | {'yes' if name in required else 'no'} | {cell(desc)} |")
    return rows + [""]


def render_openapi(raw):
    spec = json.loads(raw)
    server = spec.get("servers", [{}])[0].get("url", "")
    out = []
    for path, ops in spec.get("paths", {}).items():
        for method, op in ops.items():
            out += [f"`{method.upper()}` `{server}{path}`", "{ .api-endpoint }", ""]
            params = op.get("parameters", [])
            if params:
                out += ["**Parameters**", "", "| Name | In | Type | Required | Description |", "| --- | --- | --- | --- | --- |"]
                for p in params:
                    out.append(f"| `{p['name']}` | {p['in']} | {cell(schema_type(p.get('schema'), spec))} | "
                               f"{'yes' if p.get('required') else 'no'} | {cell(p.get('description', ''))} |")
                out.append("")
            for ctype, body in (op.get("requestBody", {}).get("content") or {}).items():
                out += [f"**Request body** (`{ctype}`)", ""] + properties_table(body.get("schema"), spec)
            out += ["**Responses**", "", "| Status | Description | Type |", "| --- | --- | --- |"]
            for status, resp in op.get("responses", {}).items():
                content = resp.get("content") or {}
                kind = ", ".join(schema_type(c.get("schema"), spec) for c in content.values()) or "none"
                out.append(f"| {status} | {cell(resp.get('description', ''))} | {cell(kind)} |")
            out += ["", '??? note "OpenAPI definition"', "", "    ```json"]
            out += ["    " + line for line in json.dumps(spec, indent=2).splitlines()]
            out += ["    ```", ""]
    return "\n".join(out)


def render_api_blocks(text):
    return re.sub(r"```json\n(\{\"openapi\".*?)\n```", lambda m: render_openapi(m.group(1)), text, flags=re.S)


def mark_description(text, desc):
    if not desc:
        return text
    head = re.match(r"# [^\n]+\n\n", text)
    if not head or not text[head.end():].startswith(desc):
        sys.exit(f"description not found after the title: {desc!r}")
    rest = text[head.end() + len(desc):]
    body = text[: head.end()] + f"{desc}\n{{ .gb-description }}" + rest
    return f"---\ndescription: {json.dumps(desc)}\n---\n\n" + body


def main(export_dir, docs_dir):
    export, docs = Path(export_dir), Path(docs_dir)
    assets = docs / "images"
    assets.mkdir(parents=True, exist_ok=True)
    for url_path, page_file in PAGES.items():
        source = export / ((url_path or "index") + ".md")
        text = drop_dead_pictures(strip_export(source.read_text()))
        text = download_images(text, page_file, assets)
        text = fix_site_links(text, page_file)
        text = render_api_blocks(text)
        target = docs / page_file
        target.parent.mkdir(parents=True, exist_ok=True)
        text = gitbook2mkdocs.convert_page(text, target, docs, lambda url: None, page_file)
        target.write_text(mark_description(text.strip() + "\n", DESCRIPTIONS.get(url_path)))
        print("wrote", page_file)
    for warning in gitbook2mkdocs.warnings:
        print("warning:", warning, file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
