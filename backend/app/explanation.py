"""Describe verified syntax within a selected immutable source range."""
import re

from tree_sitter import Parser

from .support import terms
from .symbols import CLASSES, FUNCTIONS, GRAMMARS, definition


def expression(node):
    """Verbalize simple comparisons; preserve exact source for other expressions."""
    left = node.child_by_field_name("left")
    right = node.child_by_field_name("right")
    op = node.child_by_field_name("operator")
    comparisons = {"===":"is strictly equal to","!==":"is strictly unequal to","==":"equals",
                   "!=":"differs from","<":"is less than",">":"is greater than"}
    if left and right and op and op.text.decode() in comparisons:
        return f"{left.text.decode()} {comparisons[op.text.decode()]} {right.text.decode()}"
    return node.text.decode()


def describe(node):
    def field(name):
        child = node.child_by_field_name(name)
        return child.text.decode() if child else ""

    children = [c for c in node.named_children if c.type != "comment"]
    if node.type == "if_statement":
        branch = node.child_by_field_name("consequence")
        if branch and branch.type in {"statement_block","block"}:
            statements = [c for c in branch.named_children if c.type != "comment"]
            branch = statements[0] if len(statements) == 1 else None
        if branch and branch.type == "return_statement" and len(branch.named_children) == 1:
            return f"If {field('condition')}, return {branch.named_children[0].text.decode()}."
    if node.type == "return_statement" and len(children) == 1:
        return f"When reached, this statement returns {expression(children[0])}."
    if node.type in {"variable_declarator", "assignment"}:
        target = field("name") or field("left")
        value = field("value") or field("right")
        if target and value and "\n" not in value and len(value) <= 130:
            return f"Assign {value} to {target}."
    if node.type == "update_expression":
        target = field("argument")
        operator = field("operator")
        if target and operator in {"++", "--"}:
            verb = "Increase" if operator == "++" else "Decrease"
            return f"{verb} {target} by one."
    if node.type in {"call", "call_expression"} and field("function") and field("arguments") and "\n" not in node.text.decode():
        return f"Call {field('function')} with arguments {field('arguments')}."
    if node.type == "await_expression" and len(children) == 1:
        return f"Wait for {children[0].text.decode()} to settle before continuing here."


def steps(blob, language, citation, question, link):
    grammar = GRAMMARS.get("TSX" if citation["path"].endswith(".tsx") else language)
    if grammar is None:
        return []
    lines = citation["snippet"].split("\n")
    start, end = citation["start"], citation["end"]
    anchors = terms(question)
    stack = [Parser(grammar).parse(blob).root_node]
    candidates = []
    definitions = []
    while stack:
        node = stack.pop()
        first, last = node.start_point.row + 1, node.end_point.row + 1
        if last < start or first > end:
            continue
        stack.extend(reversed(node.named_children))
        if node.type in {"while_statement","if_statement"} and not node.has_error and not (
                start <= first <= last <= end and describe(node)):
            condition = node.child_by_field_name("condition")
            if condition and start <= condition.start_point.row+1 and condition.end_point.row+1 <= end:
                text = condition.text.decode()
                if len(text) <= 160 and "\n" not in text:
                    score = len(anchors & terms(text))
                    if re.search(r"\b(when|conditions?|while)\b",question,re.I):
                        score += 2
                    verb = "Repeat the loop while" if node.type=="while_statement" else "Enter this branch when"
                    candidates.append((score, condition.start_point.row+1, condition.end_point.row+1,
                                       f"{verb} {expression(condition)}."))
        if node.type in FUNCTIONS | CLASSES:
            symbol = definition(node, False)
            if symbol and start <= symbol.start_line <= end:
                header = lines[symbol.start_line-start]
                if symbol.name in header and symbol.name != "constructor":
                    definitions.append(symbol)
        if node.has_error or first < start or last > end or node.end_byte-node.start_byte > 240:
            continue
        claim = describe(node)
        if claim:
            overlap = anchors & terms(node.text.decode())
            candidates.append((len(overlap), first, last, claim))
    chosen = []
    for score, first, last, claim in sorted(candidates,key=lambda c: (-c[0],c[1],-c[2])):
        if not score or any(first <= s["citation"]["end"] and last >= s["citation"]["start"] for s in chosen):
            continue
        snippet = "\n".join(lines[first-start:last-start+1])
        chosen.append({"text":claim,"citation":{**citation,"start":first,"end":last,"snippet":snippet,
                       "github_url":link(citation["path"],first,last)}})
        if len(chosen) == 3:
            break
    for symbol in sorted(definitions,key=lambda s: s.end_line-s.start_line):
        line = symbol.start_line
        mentions = bool(re.search(r"(?<!\w)"+re.escape(symbol.name)+r"(?!\w)",question,re.I))
        locates = bool({"function","routine","method","getter","class","constructor"} & set(question.lower().strip("?").split()))
        inside = [step for step in chosen if line <= step["citation"]["start"] <= symbol.end_line]
        if (mentions or locates) and (inside or (mentions and locates)):
            header = {"text":f"This line defines the {symbol.kind} {symbol.name}.","citation":{
                **citation,"start":line,"end":line,"snippet":lines[line-start],
                "github_url":link(citation["path"],line,line)}}
            return [header,*sorted(inside,key=lambda step: step["citation"]["start"])]
    return sorted(chosen,key=lambda step: step["citation"]["start"])
