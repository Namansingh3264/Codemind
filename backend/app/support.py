"""Lightweight lexical signals for ranking and rejecting weak extractive evidence."""
import re

STOP = set("a an and are as at be before by can check checks code current defined describe do does explain file for from function get how i in input is it its line me method of on or perform return returns routine show source that the these this to value what when where whether which why with".split())


def terms(text):
    # Preserve complete identifiers as well as camelCase and dotted-name components.
    words = re.findall(r"[A-Za-z][A-Za-z0-9]*|[0-9]+", text)
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    words.extend(re.findall(r"[a-z0-9]+", parts.lower()))
    normalized = set()
    for word in words:
        word = word.lower()
        if word in STOP:
            continue
        if word.endswith("ies") and len(word) > 4:
            word = word[:-3] + "y"
        elif word.endswith("s") and len(word) > 3 and not word.endswith("ss"):
            word = word[:-1]
        if word not in STOP:
            normalized.add(word)
    return normalized


# Require recognizable implementation evidence for common operation questions.
# These are conservative signals for the supported Python/JS/TS code families.
OPERATIONS = (
    (r"\bdecrement\w*", r"--|-=|\b\w+\s*-\s*1\b"),
    (r"\bincrement\w*", r"\+\+|\+=|\b\w+\s*\+\s*1\b"),
    (r"\biterations?\b", r"\b(for|while|range)\b|\.forEach\b"),
    (r"\bboolean\b", r"\b(bool|boolean|Boolean|True|False|true|false)\b"),
    (r"\bgetter\b", r"\bget\b|@property\b"),
)


def operation_patterns(question):
    return [pattern for intent, pattern in OPERATIONS if re.search(intent, question, re.I)]


def retrieval_query(question):
    """Add common implementation vocabulary while preserving the original question for validation."""
    vocabulary = (
        (r"\b(auth|authentication|sign.?in|login)\b", "authenticate session credentials"),
        (r"\b(database|persistence|stored)\b", "database connection query insert"),
        (r"\b(endpoint|route|request flow)\b", "router route handler request"),
        (r"\b(dependencies|dependency)\b", "dependencies package requirements pyproject"),
        (r"\b(architecture|entry.?point|startup)\b", "main app startup README"),
    )
    expansion = " ".join(words for pattern,words in vocabulary if re.search(pattern,question,re.I))
    return (question + " " + expansion).strip()[:256]


def supported(question, snippet):
    anchors = terms(question)
    overlap = anchors & terms(snippet)
    if any(not re.search(pattern, snippet) for pattern in operation_patterns(question)):
        return False
    if not overlap:
        return False
    # Explicit identifiers in a question carry more information than generic words.
    names = re.findall(r"\b[a-zA-Z_$][\w$]*(?:\.[a-zA-Z_$][\w$]*)+|\b[a-z]+[A-Z][\w$]*|\b[a-zA-Z]+_\w+", question)
    if names and not all(re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",snippet,re.I) for name in names):
        return False
    return len(overlap) >= min(2, len(anchors))
