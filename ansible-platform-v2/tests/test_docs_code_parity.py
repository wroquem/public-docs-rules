"""Require the documented dispatcher tasks to match the implemented file."""

import html
import re

from conftest import ROOT

DOCS = ROOT.parent / "docs/ansible/golden-path-v2"
MARKER = "- name: Entrada | Inicializar estado"
CODE = (ROOT / "roles/strategy_gp_dispatcher/tasks/main.yml").read_text()


def test_markdown_dispatcher_matches_code() -> None:
    blocks = re.findall(
        r"```yaml\n(.*?)```", (DOCS / "index.md").read_text(), re.DOTALL
    )
    assert [block for block in blocks if MARKER in block] == [CODE]


def test_html_dispatcher_matches_code() -> None:
    text = (DOCS / "index.html").read_text()
    blocks = re.findall(
        r'<pre><code class="language-yaml">(.*?)</code></pre>', text, re.DOTALL
    )
    assert [html.unescape(b) for b in blocks if MARKER in b] == [CODE]
