"""Check that every Markdown guide and its HTML twin carry the same content.

Compared per pair: headings, fenced code blocks, table rows, ordered prose and
lists with section context, link destinations and diagram counts. Inline
formatting and diagram meaning are not compared. Archived v1 is excluded.
"""

import html
import re
import sys
from html.parser import HTMLParser
from itertools import zip_longest
from pathlib import Path
from urllib.parse import urlsplit

import markdown  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
FENCE = re.compile(r"(?ms)^(```|~~~)([^\n]*)\n(.*?)^\1[ \t]*$")
Page = dict[str, list[str] | int | list[list[str]]]
DIAGRAM = re.compile(r"(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram)\b")


class SectionParser(HTMLParser):
    """Track the current heading and element nesting."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.section = ""
        self.heading: list[str] | None = None

    def start(self, tag: str) -> None:
        self.stack.append(tag)
        if re.fullmatch(r"h[1-6]", tag) and "nav" not in self.stack:
            self.heading = []

    def end(self, tag: str) -> None:
        if re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            self.section = squash("".join(self.heading))
            self.heading = None
        if tag in self.stack:
            self.stack = self.stack[: len(self.stack) - 1 - self.stack[::-1].index(tag)]

    def data(self, text: str) -> None:
        if self.heading is not None:
            self.heading.append(text)


class Prose(SectionParser):
    """Extract prose while ignoring navigation, scripts, tables and code."""

    def __init__(self) -> None:
        super().__init__()
        self.current: list[str] | None = None
        self.target: str | None = None
        self.paragraphs: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.start(tag)
        is_note = tag == "div" and "note" in (dict(attrs).get("class") or "").split()
        if (
            self.current is None
            and (tag in {"p", "footer", "caption"} or is_note)
            and not any(
                name in self.stack for name in ("nav", "pre", "svg", "script", "style")
            )
            and ("table" not in self.stack or tag == "caption")
        ):
            self.current, self.target = [], tag

    def handle_endtag(self, tag: str) -> None:
        if self.current is not None and tag == self.target:
            value = squash("".join(self.current))
            if value:
                self.paragraphs.append((self.section, value))
            self.current, self.target = None, None
        self.end(tag)

    def handle_data(self, data: str) -> None:
        self.data(data)
        if self.current is not None:
            self.current.append(data)


def prose(text: str) -> list[tuple[str, str]]:
    parser = Prose()
    parser.feed(without_nonprose(text))
    return parser.paragraphs


class ListItems(SectionParser):
    """Extract list item text, excluding navigation and embedded code."""

    def __init__(self) -> None:
        super().__init__()
        self.items: list[tuple[str, tuple[str, ...], list[str]]] = []
        self.values: list[tuple[str, tuple[str, ...], str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.start(tag)
        if tag == "li":
            self.items.append(
                (self.section, tuple(t for t in self.stack if t in {"ul", "ol"}), [])
            )

    def handle_endtag(self, tag: str) -> None:
        if tag == "li" and self.items:
            section, hierarchy, content = self.items.pop()
            value = squash("".join(content))
            if value:
                self.values.append((section, hierarchy, value))
        self.end(tag)

    def handle_data(self, data: str) -> None:
        self.data(data)
        if self.items and not any(
            tag in self.stack
            for tag in ("nav", "pre", "table", "svg", "script", "style")
        ):
            self.items[-1][2].append(data)


def list_items(text: str) -> list[tuple[str, tuple[str, ...], str]]:
    parser = ListItems()
    parser.feed(without_nonprose(text))
    return parser.values


def normalize_link(target: str) -> str:
    """Map Markdown and HTML twins, including the historical index pair."""
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc:
        return target
    target = re.sub(r"(?<=/v1/)README(?=\.md(?:#|$))", "index", target)
    return re.sub(r"\.(?:md|html)(?=#|$)", "", target)


class Links(SectionParser):
    """Extract linked destinations outside navigation and code examples."""

    def __init__(self) -> None:
        super().__init__()
        self.targets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.start(tag)
        target = dict(attrs).get("href") if tag == "a" else None
        if target and not any(
            item in self.stack for item in ("nav", "svg", "pre", "script", "style")
        ):
            self.targets.append(normalize_link(target))

    def handle_endtag(self, tag: str) -> None:
        self.end(tag)


def html_links(text: str) -> list[str]:
    parser = Links()
    parser.feed(text)
    return parser.targets


def markdown_links(text: str) -> list[str]:
    text = strip_navigation(FENCE.sub("", text))
    # Preserve inline code as code, but hide its contents from HTML parsing.
    text = re.sub(r"(`+)([^`\n]*)\1", lambda match: match[1] + "x" + match[1], text)
    return html_links(markdown.markdown(text, extensions=["tables"]))


def without_nonprose(text: str) -> str:
    """Remove code and table bodies before parsing; preserve table captions."""
    text = re.sub(r"(?is)<pre\b[^>]*>.*?</pre\s*>", "", text)
    text = re.sub(
        r"(?is)<(?:svg|script|style)\b[^>]*>.*?</(?:svg|script|style)\s*>", "", text
    )
    return re.sub(
        r"(?is)<table\b[^>]*>.*?</table\s*>",
        lambda match: "".join(
            re.findall(r"(?is)<caption\b[^>]*>.*?</caption\s*>", match[0])
        ),
        text,
    )


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def inline(text: str) -> str:
    parts = text.replace("\\|", "|").split("`")
    for index in range(0, len(parts), 2):
        parts[index] = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", parts[index])
        parts[index] = re.sub(r"\*\*(.+?)\*\*", r"\1", parts[index])
        parts[index] = re.sub(
            r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"\1", parts[index]
        )
    text = re.sub(r"</?(?:br|code|strong|em)\s*/?>", " ", "".join(parts))
    return squash(text)


def markdown_page(text: str) -> Page:
    blocks = FENCE.findall(text)
    body = FENCE.sub("", text)
    rows = [
        [inline(cell) for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        for line in body.splitlines()
        if line.startswith("|") and not re.fullmatch(r"\|[\s:|-]+\|?", line)
    ]
    return {
        "headings": [inline(m[1]) for m in re.finditer(r"(?m)^#{1,6} +(.*)$", body)],
        "code": [squash(b[2]) for b in blocks if b[1].strip() != "mermaid"],
        "diagrams": sum(b[1].strip() == "mermaid" for b in blocks),
        "rows": rows,
    }


class HtmlPage(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.headings: list[str] = []
        self.code: list[str] = []
        self.rows: list[list[str]] = []
        self.diagrams = 0
        self._pre: str | None = None
        self._heading: str | None = None
        self._cell: str | None = None
        self._row: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "pre":
            self._pre = ""
        elif re.fullmatch(r"h[1-6]", tag):
            self._heading = ""
        elif tag == "tr":
            self._row = []
        elif tag in {"td", "th"}:
            self._cell = ""
        elif tag == "svg" and dict(attrs).get("role") == "img":
            self.diagrams += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "pre" and self._pre is not None:
            block = squash(self._pre)
            if DIAGRAM.match(block):
                self.diagrams += 1
            else:
                self.code.append(block)
            self._pre = None
        elif re.fullmatch(r"h[1-6]", tag) and self._heading is not None:
            self.headings.append(squash(self._heading))
            self._heading = None
        elif tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(squash(self._cell))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        for name in ("_pre", "_heading", "_cell"):
            if getattr(self, name) is not None:
                setattr(self, name, getattr(self, name) + data)


def html_page(text: str) -> Page:
    parser = HtmlPage()
    parser.feed(text)
    return {
        "headings": parser.headings,
        "code": parser.code,
        "diagrams": parser.diagrams,
        "rows": parser.rows,
    }


def compare(markdown: str, document: str) -> list[str]:
    left, right = markdown_page(markdown), html_page(document)
    errors = [
        f"{name}: Markdown y HTML difieren"
        for name in ("headings", "code", "diagrams", "rows")
        if left[name] != right[name]
    ]
    rendered = markdown_module(markdown)
    if markdown_links(markdown) != html_links(document):
        errors.append("enlaces: destinos u orden de Markdown y HTML difieren")
    for name, source, target in (
        ("prosa", prose(rendered), prose(document)),
        ("lista", list_items(rendered), list_items(document)),
    ):
        if source != target:
            first = next((a, b) for a, b in zip_longest(source, target) if a != b)
            errors.append(
                f"{name}: Markdown {str(first[0])[:180]} / HTML {str(first[1])[:180]}"
            )
    return errors


def strip_navigation(text: str) -> str:
    # The corresponding HTML table of contents is navigation, not guide prose.
    text = re.sub(r"(?m)^\*\*Índice\*\*\n\n(?:\d+\. .*\n)+", "", text)
    text = re.sub(
        r"(?m)^\[(?:Inicio|Golden Path v2)\]\([^\n]*Versión HTML[^\n]*\n", "", text
    )
    return text


def markdown_module(text: str) -> str:
    text = strip_navigation(text)
    # Code and table rows are compared separately. Removing them before
    # rendering also avoids treating shell redirections as raw HTML.
    text = FENCE.sub("", text)
    text = re.sub(r"(?m)^\|[^\n]*\n?", "", text)
    return markdown.markdown(text, extensions=["fenced_code", "tables"])


def pairs(docs: Path = DOCS) -> list[Path]:
    return [
        path
        for path in sorted(docs.rglob("*.md"))
        if "v1" not in path.relative_to(docs).parts
    ]


def validate(docs: Path = DOCS) -> list[str]:
    errors = []
    for path in pairs(docs):
        twin = path.with_suffix(".html")
        if not twin.is_file():
            errors.append(f"{path}: falta la versión HTML")
            continue
        errors.extend(
            f"{path}: {error}"
            for error in compare(
                path.read_text(encoding="utf-8"), twin.read_text(encoding="utf-8")
            )
        )
    return errors


def main() -> int:
    errors = validate()
    print("\n".join(errors) if errors else "Documentation parity: OK")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
