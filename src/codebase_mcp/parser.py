"""Parse Python source into symbols, call sites and chunks with tree-sitter."""

from __future__ import annotations

import re

import tree_sitter
import tree_sitter_language_pack as language_pack

from codebase_mcp.models import CallRef, Chunk, ParsedFile, Symbol

PYTHON = "python"

# Languages we extract symbols from. Other text files are indexed whole.
SUPPORTED_LANGUAGES = {".py": PYTHON, ".pyi": PYTHON}

_DEF_KINDS = {"function_definition": "function", "class_definition": "class"}

_MAX_CHUNK_CHARS = 4000

_parsers: dict[str, tree_sitter.Parser] = {}


def get_parser(language: str = PYTHON) -> tree_sitter.Parser:
    """Return a cached parser for one language."""
    parser = _parsers.get(language)
    if parser is None:
        parser = tree_sitter.Parser(language_pack.get_language(language))
        _parsers[language] = parser
    return parser


def detect_language(path: str) -> str | None:
    """Return the language name for a path, or None if we index it whole."""
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return SUPPORTED_LANGUAGES.get(suffix)


def parse_source(rel_path: str, source: bytes) -> ParsedFile:
    """Parse one file. Non-Python files become a single whole-file chunk."""
    text = source.decode("utf-8", "replace")
    lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    lang = detect_language(rel_path)
    if lang is None:
        chunk = Chunk(
            path=rel_path,
            symbol=None,
            kind="file",
            start_line=1,
            end_line=max(lines, 1),
            text=text[:_MAX_CHUNK_CHARS],
        )
        return ParsedFile(path=rel_path, lang="text", lines=lines, chunks=(chunk,))

    tree = get_parser(lang).parse(source)
    root = tree.root_node
    symbols: list[Symbol] = []
    calls: list[CallRef] = []
    imports: list[str] = []
    module_docstring = _module_docstring(root)
    chunks: list[Chunk] = []

    for child in root.children:
        target = child
        decorators: tuple[str, ...] = ()
        if child.type == "decorated_definition":
            decorators = tuple(
                _text(d).strip() for d in child.children if d.type == "decorator"
            )
            inner = next(
                (c for c in child.children if c.type in _DEF_KINDS),
                None,
            )
            if inner is None:
                continue
            target = inner
        if target.type in _DEF_KINDS:
            _visit_definition(
                target,
                rel_path=rel_path,
                parent=None,
                decorators=decorators,
                symbols=symbols,
                calls=calls,
                chunks=chunks,
            )
        elif target.type in {"import_statement", "import_from_statement"}:
            imports.append(_collapse(_text(target)))
            calls.extend(_calls_in(target, rel_path, "<module>"))
        else:
            calls.extend(_calls_in(target, rel_path, "<module>"))

    header_lines = list(imports)
    if module_docstring:
        header_lines.insert(0, module_docstring)
    if header_lines:
        chunks.insert(
            0,
            Chunk(
                path=rel_path,
                symbol="<module>",
                kind="module",
                start_line=1,
                end_line=min(1 + len(header_lines), max(lines, 1)),
                text="\n".join(header_lines)[:_MAX_CHUNK_CHARS],
            ),
        )

    return ParsedFile(
        path=rel_path,
        lang=lang,
        lines=lines,
        symbols=tuple(symbols),
        calls=tuple(calls),
        imports=tuple(imports),
        module_docstring=module_docstring,
        chunks=tuple(chunks),
    )


def _visit_definition(
    node: tree_sitter.Node,
    *,
    rel_path: str,
    parent: str | None,
    decorators: tuple[str, ...],
    symbols: list[Symbol],
    calls: list[CallRef],
    chunks: list[Chunk],
) -> None:
    name_node = node.child_by_field_name("name")
    if name_node is None:
        return
    name = _text(name_node)
    kind = _DEF_KINDS[node.type]
    start_line = node.start_point[0] + 1
    end_line = node.end_point[0] + 1
    body = node.child_by_field_name("body")
    signature = _signature(node, body)
    docstring = _docstring(body)
    symbol = Symbol(
        name=name,
        kind=kind,
        path=rel_path,
        start_line=start_line,
        end_line=end_line,
        parent=parent,
        signature=signature,
        docstring=docstring,
        decorators=decorators,
    )
    symbols.append(symbol)
    chunks.append(
        Chunk(
            path=rel_path,
            symbol=symbol.qualname,
            kind=kind,
            start_line=start_line,
            end_line=end_line,
            text=_chunk_text(symbol, node)[:_MAX_CHUNK_CHARS],
        )
    )

    if body is None:
        return
    # Calls in the body belong to this symbol, but nested definitions keep theirs.
    calls.extend(_calls_in(body, rel_path, symbol.qualname))
    for child in body.children:
        target = child
        child_decorators: tuple[str, ...] = ()
        if child.type == "decorated_definition":
            child_decorators = tuple(
                _text(d).strip() for d in child.children if d.type == "decorator"
            )
            inner = next((c for c in child.children if c.type in _DEF_KINDS), None)
            if inner is None:
                continue
            target = inner
        if target.type in _DEF_KINDS:
            _visit_definition(
                target,
                rel_path=rel_path,
                parent=symbol.qualname,
                decorators=child_decorators,
                symbols=symbols,
                calls=calls,
                chunks=chunks,
            )


def _calls_in(node: tree_sitter.Node, rel_path: str, from_symbol: str) -> list[CallRef]:
    """Collect call sites, but do not descend into nested definitions."""
    found: list[CallRef] = []

    def walk(current: tree_sitter.Node) -> None:
        for child in current.children:
            if child.type in _DEF_KINDS or child.type == "decorated_definition":
                continue
            if child.type == "call":
                fn = child.child_by_field_name("function")
                if fn is not None:
                    found.append(
                        CallRef(
                            callee=_text(fn),
                            from_symbol=from_symbol,
                            path=rel_path,
                            line=child.start_point[0] + 1,
                        )
                    )
            walk(child)

    walk(node)
    return found


def _chunk_text(symbol: Symbol, node: tree_sitter.Node) -> str:
    parts = [symbol.qualname, symbol.signature]
    if symbol.decorators:
        parts.append(" ".join(symbol.decorators))
    if symbol.docstring:
        parts.append(symbol.docstring)
    parts.append(_text(node))
    return "\n".join(p for p in parts if p)


def _signature(node: tree_sitter.Node, body: tree_sitter.Node | None) -> str:
    raw = node.text.decode("utf-8", "replace")
    if body is not None and body.start_byte > node.start_byte:
        raw = raw[: body.start_byte - node.start_byte]
    line = _collapse(raw)
    return line.rstrip(":").strip()


def _docstring(body: tree_sitter.Node | None) -> str | None:
    if body is None:
        return None
    for child in body.children:
        if child.type == "docstring":
            return _clean_docstring(_text(child))
        if child.type not in {"comment"}:
            break
    return None


def _module_docstring(root: tree_sitter.Node) -> str | None:
    for child in root.children:
        if child.type == "docstring":
            return _clean_docstring(_text(child))
        if child.type == "comment":
            continue
        break
    return None


def _clean_docstring(raw: str) -> str:
    text = raw.strip()
    for quote in ('"""', "'''", '"', "'"):
        if text.startswith(quote) and text.endswith(quote) and len(text) >= 2 * len(quote):
            text = text[len(quote) : -len(quote)]
            break
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _text(node: tree_sitter.Node) -> str:
    return node.text.decode("utf-8", "replace") if node.text else ""


def _collapse(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()
