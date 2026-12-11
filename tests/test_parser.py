"""Parser tests: symbols, line numbers, docstrings, calls and imports."""

from __future__ import annotations

from codebase_mcp.parser import parse_source

SOURCE = b'''"""Module doc."""

from helpers import compute
import os

MAX = 3


@cache
def build(x: int) -> int:
    """Build the value."""
    return helper(x) + MAX


class Box:
    """A box of values."""

    def __init__(self, size: int) -> None:
        self.size = size

    @property
    def label(self) -> str:
        return name_of(self)

    def nested(self) -> int:
        def inner(value: int) -> int:
            return double(value)

        return inner(self.size)
'''


def parses():
    return parse_source("pkg/mod.py", SOURCE)


def test_module_docstring_and_imports():
    parsed = parses()
    assert parsed.lang == "python"
    assert parsed.module_docstring == "Module doc."
    assert "from helpers import compute" in parsed.imports
    assert "import os" in parsed.imports


def test_top_level_function_has_decorator_docstring_and_signature():
    parsed = parses()
    build = next(s for s in parsed.symbols if s.name == "build")
    assert build.kind == "function"
    assert build.start_line == 10
    assert build.end_line == 12
    assert build.signature == "def build(x: int) -> int"
    assert build.docstring == "Build the value."
    assert build.decorators == ("@cache",)


def test_class_and_methods_get_the_class_as_parent():
    parsed = parses()
    box = next(s for s in parsed.symbols if s.name == "Box")
    assert box.kind == "class"
    assert box.parent is None
    methods = {s.name: s for s in parsed.symbols if s.parent == "Box"}
    assert set(methods) == {"__init__", "label", "nested"}
    assert methods["label"].decorators == ("@property",)
    assert methods["label"].ref == "pkg/mod.py::Box.label"


def test_calls_belong_to_the_nearest_definition():
    parsed = parses()
    calls = {(c.callee, c.from_symbol) for c in parsed.calls}
    assert ("helper", "build") in calls
    assert ("name_of", "Box.label") in calls
    # A nested function keeps its own calls, not the caller's.
    assert ("double", "Box.nested.inner") in calls
    assert ("inner", "Box.nested") in calls


def test_every_symbol_gets_a_chunk():
    parsed = parses()
    chunk_symbols = {c.symbol for c in parsed.chunks}
    assert {"build", "Box", "Box.label", "Box.nested.inner"} <= chunk_symbols
    assert any(c.kind == "module" for c in parsed.chunks)


def test_non_python_file_is_indexed_whole():
    parsed = parse_source("README.md", b"# Title\n\nSome text.\n")
    assert parsed.lang == "text"
    assert len(parsed.chunks) == 1
    assert parsed.chunks[0].kind == "file"
    assert "Some text." in parsed.chunks[0].text


def test_broken_source_does_not_raise():
    parsed = parse_source("broken.py", b"def oops(:\n    return\n")
    assert parsed.lang == "python"
    assert isinstance(parsed.symbols, tuple)
