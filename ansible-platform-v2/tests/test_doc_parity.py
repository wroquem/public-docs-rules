"""Keep every Markdown guide and its HTML twin in sync."""

from pathlib import Path

import check_doc_parity as parity

MD = """# Title

| A | B |
| --- | --- |
| `x` | **y** |

```yaml
key: value
```

```mermaid
flowchart LR
  A --> B
```
"""
HTML = """<h1>Title</h1>
<table><thead><tr><th>A</th><th>B</th></tr></thead>
<tbody><tr><td><code>x</code></td><td><strong>y</strong></td></tr></tbody></table>
<pre><code class="language-yaml">key: value
</code></pre>
<svg role="img" viewBox="0 0 1 1"></svg>
"""


def test_all_guides_have_matching_html() -> None:
    assert parity.pairs()
    assert not parity.validate()


def test_matching_pair_is_accepted() -> None:
    assert not parity.compare(MD, HTML)


def test_mermaid_source_shown_as_code_counts_as_a_diagram() -> None:
    html = HTML.replace(
        '<svg role="img" viewBox="0 0 1 1"></svg>',
        "<pre><code>flowchart LR\n  A --&gt; B\n</code></pre>",
    )
    assert not parity.compare(MD, html)


def test_each_kind_of_drift_is_reported() -> None:
    assert parity.compare(MD.replace("# Title", "# Other"), HTML) == [
        "headings: Markdown y HTML difieren"
    ]
    assert parity.compare(MD, HTML.replace("key: value", "key: other")) == [
        "code: Markdown y HTML difieren"
    ]
    assert parity.compare(
        MD, HTML.replace("<svg", "<svg id='a'").replace("<svg id='a' role", "<div role")
    ) == ["diagrams: Markdown y HTML difieren"]
    assert parity.compare(MD.replace("**y**", "z"), HTML) == [
        "rows: Markdown y HTML difieren"
    ]


def test_missing_html_twin_is_reported(tmp_path: Path) -> None:
    (tmp_path / "guide").mkdir()
    (tmp_path / "guide/index.md").write_text("# Guide\n")
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/index.md").write_text("# Archived\n")
    errors = parity.validate(tmp_path)
    assert len(errors) == 1 and "falta la versión HTML" in errors[0]
