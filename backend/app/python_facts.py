"""Answer two explicit structural questions from indexed Python syntax."""
import ast
import re
from pathlib import PurePosixPath

from .db import connect
from .support import terms


def module(blob):
    try:
        return ast.parse(blob.decode("utf-8"))
    except (SyntaxError, ValueError, RecursionError):
        return None


def imported_functions(tree, path):
    imports = {}
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        prefix = PurePosixPath()
        if node.level:
            if node.level > len(path.parents):
                continue
            prefix = path.parents[node.level-1]
        target = prefix.joinpath(*node.module.split(".")).as_posix()
        for name in node.names:
            imports.setdefault(name.asname or name.name, []).append((target, name.name))
    return imports


def calls_in_body(func):
    pending = list(reversed(func.body))
    while pending:
        node = pending.pop()
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda,ast.ClassDef)):
            continue
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
            yield node
        pending.extend(reversed(list(ast.iter_child_nodes(node))))


def find(version, question, sources, read):
    location = re.fullmatch(r"(?:which|what) file (?:creates|constructs|instantiates|initializes) (?:the |an? )?([A-Z]\w*) (\w+)\??",question.strip(),re.I)
    behavior = re.match(r"how does (\w+)\s+",question.strip(),re.I)
    if not location and not behavior:
        return []
    with connect() as db:
        if location:
            constructor, target = location.groups()
            for hit in sources:
                if not hit["path"].endswith(".py"):
                    continue
                row = db.execute("SELECT source FROM files WHERE version_id=? AND id=?",(version,hit["file_id"])).fetchone()
                tree = module(row[0]) if row else None
                for node in tree.body if tree else ():
                    if (isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name)
                            and node.targets[0].id.casefold()==target.casefold() and isinstance(node.value,ast.Call)
                            and isinstance(node.value.func,ast.Name) and node.value.func.id==constructor
                            and node.end_lineno-node.lineno < 10):
                        cite = read(hit["file_id"],node.lineno,node.end_lineno)
                        return [{"text":f"{hit['path']} creates {node.targets[0].id} by calling {constructor}.","citation":cite}]
            return []
        subject = behavior[1]
        rows = db.execute("""SELECT f.id,f.path,f.source,s.start_line FROM symbols s JOIN files f ON f.id=s.file_id
            WHERE f.version_id=? AND f.language='Python' AND s.name=? LIMIT 2""",(version,subject)).fetchall()
        if len(rows)!=1:
            return []
        row = rows[0]
        tree = module(row["source"])
        if not tree:
            return []
        func = next((n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==subject),None)
        if not func:
            return []
        imports = imported_functions(tree,PurePosixPath(row["path"]))
        anchors = terms(question)-terms(subject)
        seen = set()
        for call in calls_in_body(func):
            matches = imports.get(call.func.id,[])
            if len(matches)!=1 or call.func.id in seen or call.end_lineno-call.lineno >= 10 or len(ast.unparse(call))>160:
                continue
            if len(seen)>=8:
                break
            seen.add(call.func.id)
            target, name = matches[0]
            target_row = db.execute("SELECT id,source FROM files WHERE version_id=? AND path IN (?,?) LIMIT 2",
                                    (version,target+".py",target+"/__init__.py")).fetchall()
            if len(target_row)!=1:
                continue
            target_tree = module(target_row[0]["source"])
            helpers = [n for n in target_tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))
                       and n.name==name] if target_tree else []
            if len(helpers)!=1:
                continue
            helper = helpers[0]
            # Limit descriptions to a straight-line helper ending in a single return.
            body = [n for n in helper.body if not (isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant))]
            if not 1 <= len(body) <= 3 or not isinstance(body[-1],ast.Return) or body[-1].value is None:
                continue
            if not all(isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) for n in body[:-1]):
                continue
            if any(n.end_lineno-n.lineno>=5 or len(ast.unparse(n))>180 for n in body):
                continue
            if len(anchors & terms(ast.unparse(body[-1].value))) < 2:
                continue
            steps = [{"text":f"{subject} contains a call to {ast.unparse(call)}.",
                      "citation":read(row["id"],call.lineno,call.end_lineno)}]
            for n in body:
                claim = (f"{name} returns {ast.unparse(n.value)}." if isinstance(n,ast.Return)
                         else f"{name} assigns {ast.unparse(n.value)} to {n.targets[0].id}.")
                steps.append({"text":claim,"citation":read(target_row[0]["id"],n.lineno,n.end_lineno)})
            return steps
    return []
