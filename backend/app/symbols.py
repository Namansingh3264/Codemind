"""Local Tree-sitter definitions. Offsets refer to the immutable UTF-8 blob."""
from typing import NamedTuple

from tree_sitter import Language, Parser
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript

from .db import connect
from . import embeddings, keyword

REVISION = 1
GRAMMARS = {
    "Python": Language(tree_sitter_python.language()),
    "JavaScript": Language(tree_sitter_javascript.language()),
    "TypeScript": Language(tree_sitter_typescript.language_typescript()),
    "TSX": Language(tree_sitter_typescript.language_tsx()),
}
CLASSES = {"class_definition", "class_declaration", "abstract_class_declaration", "class"}
FUNCTIONS = {"function_definition", "function_declaration", "generator_function_declaration",
             "function_expression", "generator_function", "arrow_function", "method_definition"}
BINDINGS = {"variable_declarator": "name", "field_definition": "property",
            "public_field_definition": "name", "pair": "key"}


class Symbol(NamedTuple):
    name: str
    kind: str
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int


def definition(node, enclosing_class):
    name = node.child_by_field_name("name")
    parent = node.parent
    span = node
    kind = "class" if node.type in CLASSES else "function"
    if node.type == "method_definition" or (node.type == "function_definition" and enclosing_class):
        kind = "method"
    if parent and parent.type in BINDINGS and parent.child_by_field_name("value") == node:
        name = parent.child_by_field_name(BINDINGS[parent.type])
        span = parent
        if parent.type in {"public_field_definition", "field_definition", "pair"} and kind == "function":
            kind = "method"
        declaration = parent.parent
        if declaration and declaration.type in {"lexical_declaration", "variable_declaration"}:
            # Include const/export only when the declaration belongs to this one binding.
            if sum(c.type == "variable_declarator" for c in declaration.named_children) == 1:
                span = declaration
    if name is None or name.type not in {"identifier","type_identifier","property_identifier",
                                         "private_property_identifier"} or node.has_error:
        return None
    if span.parent and span.parent.type in {"export_statement", "decorated_definition"}:
        span = span.parent
    first = span
    while first.prev_named_sibling and first.prev_named_sibling.type == "decorator":
        first = first.prev_named_sibling
    end_row, end_column = span.end_point
    return Symbol(name.text.decode(), kind, first.start_point.row + 1,
                  end_row + int(end_column > 0), first.start_byte, span.end_byte)


def parse(path, language, source):
    grammar = GRAMMARS.get("TSX" if path.lower().endswith(".tsx") else language)
    if grammar is None:
        return
    tree = Parser(grammar).parse(source)
    stack = [(tree.root_node, False)]
    while stack:
        node, enclosing_class = stack.pop()
        if node.type in CLASSES or node.type in FUNCTIONS:
            symbol = definition(node, enclosing_class)
            if symbol:
                yield symbol
            enclosing_class = node.type in CLASSES
        stack.extend((child, enclosing_class) for child in reversed(node.named_children))


def index_version(db, version):
    """Caller wraps replacement and revision marker in one write transaction."""
    row = db.execute("SELECT symbol_revision,keyword_revision FROM versions WHERE id=?", (version,)).fetchone()
    if not row:
        return
    if row["symbol_revision"] >= REVISION:
        if row["keyword_revision"] < keyword.REVISION:
            keyword.rebuild(db, version)
        embeddings.index_inputs(db, version)
        return
    files = db.execute("""SELECT id,path,language,source FROM files WHERE version_id=?
                          AND language IN ('Python','JavaScript','TypeScript')""", (version,))
    for file in files:
        db.execute("DELETE FROM symbols WHERE file_id=?", (file["id"],))
        db.executemany("""INSERT INTO symbols(file_id,name,kind,start_line,end_line,start_byte,end_byte)
                          VALUES(?,?,?,?,?,?,?)""", ((file["id"], *s) for s in
                          parse(file["path"], file["language"], file["source"])))
    db.execute("UPDATE versions SET symbol_revision=? WHERE id=?", (REVISION,version))
    keyword.rebuild(db, version)
    embeddings.index_inputs(db, version)


def backfill():
    with connect() as db:
        pending = db.execute("""SELECT id FROM versions WHERE symbol_revision < ? OR keyword_revision < ?
                             OR EXISTS (SELECT 1 FROM files f JOIN symbols s ON s.file_id=f.id
                                        WHERE f.version_id=versions.id AND s.embedding_hash IS NULL)""",
                             (REVISION,keyword.REVISION)).fetchall()
    for row in pending:
        with connect(write=True) as db:
            index_version(db, row["id"])
