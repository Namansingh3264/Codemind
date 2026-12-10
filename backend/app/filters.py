from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SymbolFilters:
    """Metadata predicates shared by both retrievers, before ranking or pagination."""
    language: str = ""
    path: str = ""
    kind: Literal["", "function", "class", "method"] = ""

    def predicates(self):
        clauses, values = [], []
        for value, condition in ((self.language, "f.language=? COLLATE NOCASE"),
                                 (self.path, "instr(f.path,?)>0"), (self.kind, "s.kind=?")):
            if value:
                clauses.append(" AND " + condition)
                values.append(value)
        return "".join(clauses), values
