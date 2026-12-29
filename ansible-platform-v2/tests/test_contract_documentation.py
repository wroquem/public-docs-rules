"""Keep both contract pages aligned with the schemas and local links."""

import json
import re
from html.parser import HTMLParser
from typing import Any

import yaml
from conftest import ROOT
from test_reference_templates import TEMPLATES

DOCS = ROOT.parent / "docs/ansible/golden-path-v2"


def fields(schema: dict[str, Any], prefix: str = "") -> set[str]:
    result: set[str] = set()
    for name, field in schema.get("properties", {}).items():
        path = prefix + name
        result.add(path)
        result.update(fields(field, path + "."))
    return result


def schemas() -> list[set[str]]:
    result = [
        fields(json.loads((ROOT / "schemas/golden-path.schema.json").read_text()))
    ]
    for path in TEMPLATES:
        index = next(yaml.safe_load_all(path.read_text()))
        family = index["spec"]["family"]
        adapter = index["spec"].get("adapter", family)
        schema = (
            ROOT / "charts/k8s-app/values.schema.json"
            if family == "k8s"
            else ROOT / "schemas" / family / f"{adapter}.schema.json"
        )
        result.append(fields(json.loads(schema.read_text())))
    return result


def markdown_tables(text: str) -> list[set[str]]:
    tables: list[set[str]] = []
    for block in re.split(r"(?m)^## ", text)[1:]:
        tables.append(set(re.findall(r"(?m)^\| `([^`]+)` \|", block)))
    return tables


class ContractHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[set[str]] = []
        self.links: list[str] = []
        self.in_table = False
        self.in_code = False
        self.cell = 0
        self.code = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.in_table = True
            self.tables.append(set())
        if tag == "tr" and self.in_table:
            self.cell = 0
        if tag in {"th", "td"} and self.in_table:
            self.cell += 1
        if tag == "code" and self.in_table and self.cell == 1:
            self.in_code = True
            self.code = ""
        if tag == "a":
            self.links.extend(value for key, value in attrs if key == "href" and value)

    def handle_endtag(self, tag: str) -> None:
        if tag == "table":
            self.in_table = False
        if tag == "code" and self.in_code:
            self.tables[-1].add(self.code)
            self.in_code = False

    def handle_data(self, data: str) -> None:
        if self.in_code:
            self.code += data


def test_documentation_tables_match_schemas() -> None:
    markdown = (DOCS / "contrato-deployment.md").read_text()
    expected = schemas()
    assert markdown_tables(markdown) == expected
    parser = ContractHTML()
    parser.feed((DOCS / "contrato-deployment.html").read_text())
    assert parser.tables == expected
    assert all((DOCS / link).is_file() for link in parser.links)
    for path in TEMPLATES:
        assert f"../../../ansible-platform-v2/vars/{path.name}" in markdown
        assert f"../../../ansible-platform-v2/vars/{path.name}" in parser.links
    assert 'href="contrato-deployment.html"' in (DOCS / "index.html").read_text()
    assert "](contrato-deployment.md)" in (DOCS / "index.md").read_text()


def test_missing_documented_attribute_is_detected() -> None:
    markdown = (DOCS / "contrato-deployment.md").read_text()
    changed = re.sub(r"(?m)^\| `metadata.name` \|.*\n", "", markdown, count=1)
    assert markdown_tables(changed) != schemas()
