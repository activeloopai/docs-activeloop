# Activeloop docs

Source of the Activeloop-L0 API documentation (docs.activeloop.ai), built with MkDocs Material and published with GitHub Pages.

- `docs/`: the pages (markdown) and images.
- `mkdocs.yml`: the site configuration and the navigation.
- `tools/llms_txt.py`: writes `llms.txt`, `llms-full.txt` and a `.md` copy of each page.
- `tools/import_gitbook_export.py`: the one-time import from GitBook (kept for reference).

Local build:

```
pip install -r requirements.txt
mkdocs serve
```
