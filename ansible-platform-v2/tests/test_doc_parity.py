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
    errors = parity.validate()
    assert not errors, "\n".join(errors)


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


def test_prose_is_compared_in_both_directions() -> None:
    md = MD + "\nUn párrafo con **énfasis**.\n"
    html = HTML + "\n<p>Un párrafo con <strong>énfasis</strong>.</p>\n"
    assert not parity.compare(md, html)
    assert any("prosa" in error for error in parity.compare(md, HTML))
    assert any("prosa" in error for error in parity.compare(MD, html))
    assert any(
        "prosa" in error
        for error in parity.compare(md + "\nUn párrafo con **énfasis**.\n", html)
    )


def test_list_items_are_compared() -> None:
    md, html = (
        MD + "\n- Primero\n- Segundo\n",
        HTML + "\n<ul><li>Primero</li><li>Segundo</li></ul>",
    )
    assert not parity.compare(md, html)
    assert any(
        "lista" in error
        for error in parity.compare(md, html.replace("Segundo", "Otro"))
    )


def test_prose_and_lists_preserve_order_and_section() -> None:
    md = "# Título\n\n## Uno\n\nPrimero.\n\nSegundo.\n\n1. A\n2. B\n\n## Dos\n\nTercero.\n"
    html = "<h1>Título</h1><h2>Uno</h2><p>Primero.</p><p>Segundo.</p><ol><li>A</li><li>B</li></ol><h2>Dos</h2><p>Tercero.</p>"
    assert not parity.compare(md, html)
    assert parity.compare(
        md,
        html.replace(
            "<p>Primero.</p><p>Segundo.</p>", "<p>Segundo.</p><p>Primero.</p>"
        ),
    )
    assert parity.compare(
        md, html.replace("<li>A</li><li>B</li>", "<li>B</li><li>A</li>")
    )
    assert parity.compare(md, html.replace("<ol>", "<ul>").replace("</ol>", "</ul>"))
    assert parity.compare(
        md,
        html.replace("<p>Segundo.</p>", "").replace(
            "<h2>Dos</h2>", "<h2>Dos</h2><p>Segundo.</p>"
        ),
    )


def test_code_and_tables_do_not_hide_following_prose() -> None:
    text = "<h1>T</h1><pre><code>&lt;host&gt; &lt;/dev/null</code></pre><table><tr><td><code>&lt;token&gt;</code></td></tr></table><p>Texto posterior.</p><ul><li>Elemento posterior.</li></ul>"
    assert parity.prose(text) == [("T", "Texto posterior.")]
    assert parity.list_items(text) == [("T", ("ul",), "Elemento posterior.")]


def test_link_destinations_and_order_are_checked() -> None:
    md = "# T\n\n[Uno](one.md) y [Dos](https://example.com).\n\n`[no](example)`\n"
    html = '<h1>T</h1><p><a href="one.html">Uno</a> y <a href="https://example.com">Dos</a>.</p><p><code>[no](example)</code></p>'
    assert not parity.compare(md, html)
    assert parity.normalize_link(
        "https://example.com/guide.md"
    ) != parity.normalize_link("https://example.com/guide.html")
    assert any(
        "enlaces" in item
        for item in parity.compare(md, html.replace("one.html", "other.html"))
    )


def test_links_in_tables_and_reference_links_are_checked() -> None:
    md = "# T\n\n| Referencia |\n| --- |\n| [Manual][manual] |\n\n[manual]: https://example.com/guide\n"
    html = '<h1>T</h1><table><tr><th>Referencia</th></tr><tr><td><a href="https://example.com/guide">Manual</a></td></tr></table>'
    assert parity.markdown_links(md) == parity.html_links(html)
    assert parity.markdown_links(md) != parity.html_links(
        html.replace("/guide", "/other")
    )


def test_table_with_shell_redirection_does_not_truncate_markdown() -> None:
    md = "# T\n\n| Comando |\n| --- |\n| `openssl s_client </dev/null \\| grep ok` |\n\nTexto posterior.\n\n- Elemento posterior.\n"
    rendered = parity.markdown_module(md)
    assert ("T", "Texto posterior.") in parity.prose(rendered)
    assert ("T", ("ul",), "Elemento posterior.") in parity.list_items(rendered)


def test_missing_html_twin_is_reported(tmp_path: Path) -> None:
    (tmp_path / "guide").mkdir()
    (tmp_path / "guide/index.md").write_text("# Guide\n")
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1/index.md").write_text("# Archived\n")
    errors = parity.validate(tmp_path)
    assert len(errors) == 1 and "falta la versión HTML" in errors[0]
