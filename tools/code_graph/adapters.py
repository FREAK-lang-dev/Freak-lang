"""Supplement native FREAK records with the repo's Python and C sources."""
from functools import lru_cache

from tree_sitter import Language, Parser
import tree_sitter_c
import tree_sitter_python


@lru_cache
def parser(python: bool) -> Parser:
    grammar = tree_sitter_python if python else tree_sitter_c
    return Parser(Language(grammar.language()))


def records(source: bytes, python: bool) -> bytes:
    tree = parser(python).parse(source)
    stack = [(tree.root_node, b"<root>")]
    rows = bytearray()
    while stack:
        node, owner = stack.pop()
        kind = node.type
        body = None
        if kind in ("function_definition", "class_definition", "type_definition"):
            name = node.child_by_field_name("name") if python else node
            while name and name.type not in ("identifier", "type_identifier"):
                name = name.child_by_field_name("declarator")
            if name:
                label = kind.split("_")[0].encode()
                rows.extend(b"%s|%s|%d\n" % (label, name.text, name.start_point.row + 1))
                if kind == "function_definition":
                    body = node.child_by_field_name("body")
        elif kind in ("call", "call_expression"):
            name = node.child_by_field_name("function")
            if name and name.type == "attribute":
                name = name.child_by_field_name("attribute")
            if name and name.type == "field_expression":
                name = name.child_by_field_name("field")
            if name and name.type in ("identifier", "field_identifier"):
                rows.extend(b"call|%s|%d|%s\n" % (name.text, name.start_point.row + 1, owner))
        # Python defaults and annotations belong to the enclosing scope.
        for child in reversed(node.named_children):
            stack.append((child, name.text if child == body else owner))
    return bytes(rows)
