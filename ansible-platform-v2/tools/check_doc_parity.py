"""Check that every Markdown guide and its HTML twin carry the same content.

Compared per pair: headings, fenced code blocks, table rows and the number of
diagrams (Mermaid blocks in Markdown, inline SVG in HTML). The archived v1
documentation is excluded.
"""

import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
FENCE = re.compile(r"(?ms)^(```|~~~)([^\n]*)\n(.*?)^\1[ \t]*$")
Page = dict[str, list[str] | int | list[list[str]]]
DIAGRAM = re.compile(r"(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram)\b")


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
    return [
        f"{name}: Markdown y HTML difieren"
        for name in ("headings", "code", "diagrams", "rows")
        if left[name] != right[name]
    ]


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
