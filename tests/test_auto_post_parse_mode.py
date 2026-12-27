"""Regression coverage for enum-only parse-mode handling and bold HTML output."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_auto_post_uses_pyrofork_html_parse_mode_for_both_publish_paths():
    source = (ROOT / "bot.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imports_enum = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "pyrogram.enums"
        and any(alias.name == "ParseMode" for alias in node.names)
        for node in ast.walk(tree)
    )
    assert imports_enum
    publish_function = next(
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_publish_auto_post"
    )
    parse_mode_values = [
        keyword.value
        for node in ast.walk(publish_function)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == "parse_mode"
    ]
    assert len(parse_mode_values) == 2
    assert all(
        isinstance(value, ast.Attribute)
        and value.attr == "HTML"
        and isinstance(value.value, ast.Name)
        and value.value.id == "ParseMode"
        for value in parse_mode_values
    )
    assert "render_post_html" in source
    assert 'parse_mode="markdown"' not in source
