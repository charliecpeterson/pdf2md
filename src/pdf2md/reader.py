"""An offline view over the emitted Markdown, original crops and review queue."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from html import escape, unescape
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML

from pdf2md.logging import get_logger

log = get_logger("reader")
_PAGE = re.compile(r"^<!-- page (\d+) -->\s*$", re.M)
_LOCAL_IMAGE = re.compile(r"assets/[\w.-]+\.(?:png|webp)")
_INLINE = re.compile(r"</?(?:sub|sup|br|em|strong|i|b)\s*/?>", re.I)
_TABLE_TAG = re.compile(
    r'</?(?:table|caption|thead|tbody|tfoot|tr|td|th|sub|sup|br|div)'
    r'(?:\s+(?:(?:rowspan|colspan)="\d+"|class="caption"))*\s*/?>', re.I
)


def _equation(latex: str) -> str:
    from latex2mathml.converter import convert_to_element

    original = f"<pre>{escape(latex)}</pre>"
    if len(latex) > 6000 or re.search(r"\\(?:def|newcommand|renewcommand)\b", latex):
        return original
    try:
        math = convert_to_element(latex, display="block")
        # The converter's string serializer unescapes entities. Serialize the
        # tree ourselves so a text node can never supply active HTML.
        for node in math.iter():
            if not re.fullmatch("m[a-z0-9]+", node.tag):
                return original
            if node.text:
                node.text = unescape(node.text)
            node.attrib = {k: v for k, v in node.attrib.items()
                           if k in {"xmlns", "display", "mathvariant", "stretchy", "fence",
                                    "accent", "columnalign", "linethickness", "width", "height"}}
        rendered = ElementTree.tostring(math, encoding="unicode", short_empty_elements=False)
    except Exception:  # noqa: BLE001 - malformed engine LaTeX must leave its transcript visible
        return original
    return f'{rendered}<details><summary>LaTeX</summary>{original}</details>'


class _ReaderRenderer(RendererHTML):
    """The PDF controls Markdown text. Permit only local images and inert table markup."""

    def image(self, tokens, idx, options, env):
        token = tokens[idx]
        src = token.attrGet("src") or ""
        if not _LOCAL_IMAGE.fullmatch(src):
            return escape(token.content)
        return (f'<a href="{src}"><img loading="lazy" src="{src}" '
                f'alt="{escape(token.content)}"></a>')

    def link_open(self, tokens, idx, options, env):
        href = tokens[idx].attrGet("href") or ""
        if href.startswith("#"):
            href = env["filename"] + href
        if not re.fullmatch(
            r"(?:\.\./source\.pdf|[\w.-]+\.md|(?:data|assets|code)/[\w./-]+)(?:#[^\s]*)?",
            href,
        ) or "/../" in href:
            return "<a>"
        return f'<a href="{escape(href)}">'

    def html_inline(self, tokens, idx, options, env):
        tag = tokens[idx].content
        return tag if _INLINE.fullmatch(tag) else escape(tag)

    def html_block(self, tokens, idx, options, env):
        raw = tokens[idx].content
        if not raw.lstrip().lower().startswith("<table"):
            return escape(raw)
        parts = []
        start = 0
        for tag in _TABLE_TAG.finditer(raw):
            parts.extend((escape(unescape(raw[start:tag.start()])), tag[0]))
            start = tag.end()
        return "".join(parts) + escape(unescape(raw[start:]))


def _render(md: MarkdownIt, text: str, filename: str, headings: list[str]) -> str:
    env = {"filename": filename}
    tokens = md.parse(text, env)
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            anchor = f"heading-{len(headings)}"
            token.attrSet("id", anchor)
            title = escape(tokens[i + 1].content)
            headings.append(f'<a href="#{anchor}">{title}</a>')
        if token.type == "inline" and token.content.startswith("$$\n") and token.content.endswith("\n$$"):
            token.type = "display_math"
            token.content = token.content[3:-3]
    return md.renderer.render(tokens, md.options, env)


def _evidence(page: int, items: list[dict], images: dict[str, str], navigation: str) -> str:
    parts = [f'<a href="../source.pdf#page={page}">Open PDF page {page} ↗</a>']
    if navigation:
        parts.append(f'<nav>{navigation}</nav>')
    shown = set()
    for item in items:
        action = item["disposition"] == "action_required"
        label = "Check" if action else item["disposition"].replace("_", " ").capitalize()
        parts.append(f'<p class="{"check" if action else "info"}">'
                     f'<strong>{label}</strong> · {escape(item["reason"])}</p>')
        asset = item.get("asset") or images.get(item["block_id"])
        if asset and asset not in shown and _LOCAL_IMAGE.fullmatch(asset):
            shown.add(asset)
            parts.append(f'<a href="{asset}"><img loading="lazy" src="{asset}" '
                         f'alt="Source crop on page {page}">View source crop</a>')
    return "".join(parts)


def _table_evidence(bundle: Path, table: dict, items: list[dict]) -> str | None:
    crop = table.get("source_crop") or table.get("crop")
    decimal = [item for item in items if item["block_id"] == table["block_id"]
               and "decimal_separator_lost" in item["reason"]]
    path = table.get("json")
    if (crop and not decimal) or not path or not re.fullmatch(r"data/tables/[\w.-]+\.json", path):
        return crop
    artifact = bundle / path
    if not artifact.is_file() or not artifact.resolve().is_relative_to(bundle):
        return crop
    data = json.loads(artifact.read_text())
    rows = data.get("rows", [])
    for item in decimal:
        checks = []
        for finding in data.get("grid_audit", {}).get("findings", []):
            if finding["kind"] != "decimal_separator_lost":
                continue
            for row, col in finding.get("cells", []):
                if 0 <= row < len(rows) and 0 <= col < len(rows[row]):
                    checks.append(f"{rows[row][0]} {rows[row][col]} (column {col + 1})")
        detail = "Possible missing decimal separators"
        if checks:
            detail += " in " + ", ".join(checks)
        item["reason"] = item["reason"].replace("table structure: decimal_separator_lost", detail)
    # Older releases kept the inspection crop only in the table artifact.
    return crop or data.get("source_crop")


def _reader_html(bundle: Path, manifest: dict) -> str:
    md = MarkdownIt(renderer_cls=_ReaderRenderer).enable("table")
    md.renderer.rules["display_math"] = lambda tokens, idx, *_: _equation(tokens[idx].content)
    by_page = defaultdict(list)
    review = [item.copy() for item in manifest["review"]]
    for item in review:
        by_page[item["page"]].append(item)
    action_pages = sorted(page for page, items in by_page.items()
                          if any(i["disposition"] == "action_required" for i in items))
    navigation = {}
    for index, page in enumerate(action_pages):
        navigation[page] = "".join(
            f'<a href="#page-{action_pages[target]}">{label}</a>'
            for target, label in ((index - 1, "← Previous check"), (index + 1, "Next check →"))
            if 0 <= target < len(action_pages)
        )
    images = {}
    for table in manifest["representations"]["tables"]:
        images[table["block_id"]] = _table_evidence(bundle, table, by_page.get(table.get("page"), []))
    title = escape(manifest["document"]["title"])
    headings, body = [], []
    seen = set()
    for filename in manifest["read"]["markdown"]:
        if filename == "index.md":
            continue
        path = bundle / filename
        if path.resolve().parent != bundle or path.suffix != ".md":
            raise ValueError(f"invalid bundle Markdown path: {filename}")
        text = re.sub(r"\A---\n.*?\n---\n", "", path.read_text(), count=1, flags=re.S)
        sections = _PAGE.split(text)
        for i in range(0, len(sections), 2):
            part = sections[i].strip()
            if not i and (not part or part == f"# {manifest['document']['title']}"):
                continue
            page = int(sections[i - 1]) if i else None
            anchor = f' id="page-{page}"' if page and page not in seen else ""
            seen.add(page)
            side = _evidence(page, by_page[page], images, navigation.get(page, "")) if page else ""
            try:
                article = _render(md, part, filename, headings)
            except Exception:  # noqa: BLE001 - retain the whole page if the Markdown parser fails
                log.warning("reader showing raw Markdown for %s page %s", filename, page)
                article = f"<pre>{escape(part)}</pre>"
            body.append(f'<section{anchor}><article>{article}</article><aside>{side}</aside></section>')

    missing = [p for p in range(1, manifest["document"]["pages"] + 1) if p not in seen]
    gaps = ""
    if missing:
        links = "".join(f'<a id="page-{p}" href="../source.pdf#page={p}">Open PDF page {p} ↗</a>'
                        for p in missing)
        gaps = (f"<details open><summary>Pages without a Markdown marker · {len(missing)}</summary>"
                f"<p>Text may appear on a neighboring page. Check the original PDF.</p>{links}</details>")
    actions = []
    for item in review:
        if item["disposition"] != "action_required":
            continue
        page = item["page"]
        href = f"#page-{page}" if page in seen else (
            f"../source.pdf#page={page}" if page in missing else "review.md"
        )
        actions.append(f'<a href="{href}">p{page} · {escape(item["reason"])}</a>')
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; base-uri 'none'; form-action 'none'">
<title>{title}</title><style>{_CSS}</style></head>
<body><header id="top"><small>pdf2md &nbsp; / &nbsp; {manifest['document']['pages']} pages</small>
<h1>{title}</h1><nav><a href="../source.pdf">Original PDF</a>
<a href="review.md">Review queue</a><a href="README.md">Conversion report</a></nav>
<details><summary>Contents · {len(headings)} headings</summary>{''.join(headings)}</details>{gaps}
<details{' open' if actions else ''}><summary>Check these findings · {len(actions)}</summary>
{''.join(actions)}</details></header>
<main>{''.join(body)}</main><footer><a href="#top">Back to contents ↑</a></footer></body></html>"""


def write_reader(version_dir: Path) -> Path:
    bundle = version_dir.resolve()
    manifest = json.loads((bundle / "manifest.json").read_text())
    html = _reader_html(bundle, manifest)
    output = bundle / "reader.html"
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=bundle, delete=False) as tmp:
        tmp.write(html)
    Path(tmp.name).replace(output)
    return output


_CSS = """
*{box-sizing:border-box}html{background:#f5f4ef;color:#213333;scroll-padding-top:1em}
body{margin:0 auto;max-width:1240px;padding:2em 4%;font:17px/1.6 system-ui;overflow-wrap:anywhere}
header{padding-bottom:1.5em}h1,h2,h3{line-height:1.16;font-weight:500}header h1{max-width:28em;
font:clamp(1.7em,4vw,2.8em)/1.13 Georgia,serif;margin:.45em 0}
small{letter-spacing:.12em;text-transform:uppercase}a,summary,small{color:#11665b}
a{text-underline-offset:3px}nav{display:flex;gap:1.5em;flex-wrap:wrap;margin:1em 0}
details{padding:.45em 0;max-height:42vh;overflow:auto}details>a{display:block;padding:.25em .7em}
summary{font:600 15px/1.6 system-ui;cursor:pointer}section{display:grid;grid-template-columns:
minmax(0,2.2fr) minmax(0,1fr);gap:2em;padding:1.6em 0;border-top:1px solid #bacbc5}
section:target{border-top:3px solid #17776b}article{font:19px/1.65 Georgia,serif;
background:#fff;padding:1.5em;min-width:0}article>:first-child{margin-top:0}
aside{align-self:start;position:sticky;top:1em;max-height:90vh;overflow:auto;font-size:15px}
aside img{display:block;margin:.6em 0}img{max-width:100%;height:auto}
aside p,blockquote{padding:.75em 1em;border-left:3px solid #c79132;background:#fff2cf;
margin:1em 0;font:15px/1.55 system-ui}.info{background:#e6eeeb;border-color:#63857b}
table,math,pre{display:block;overflow:auto;max-width:100%}table{border-collapse:collapse;
font:15px/1.45 system-ui;font-variant-numeric:tabular-nums}th,td{padding:.45em .6em;
border-bottom:1px solid #cad8d4;white-space:nowrap}th{background:#e6eeeb}pre{font-size:.85em}
footer{position:sticky;bottom:0;background:#f5f4ef;padding:.45em 0;font-size:14px}
@media(max-width:780px){body{padding:1em}section{display:flex;flex-direction:column;gap:1em}
aside{position:static;max-height:none;order:-1}article{padding:1em;font-size:17px}}
@media print{aside,footer{position:static;max-height:none}body{padding:0}details{max-height:none}}
"""
