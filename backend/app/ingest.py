"""Read bounded GitHub archives entirely as data. No checkout or extraction."""
import hashlib
import io
import json
import os
import re
import stat
import time
import zipfile
from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import quote

import httpx
from pathspec import GitIgnoreSpec

NAME = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}"
SHA = re.compile(r"[a-f0-9]{40}")
MIB = 1024 * 1024
LIMITS = {
    key: int(os.getenv("CODEMIND_MAX_" + key.upper(), default))
    for key, default in dict(download=25*MIB, expanded=100*MIB, entries=10000,
                             files=1000, file_bytes=256*1024).items()
}
EXCLUDES = os.getenv("CODEMIND_EXCLUDES", "").splitlines()
PROFILE = hashlib.sha256(json.dumps(["snapshot-v2", LIMITS, EXCLUDES]).encode()).hexdigest()
LANG = {".py":"Python", ".js":"JavaScript", ".mjs":"JavaScript", ".cjs":"JavaScript",
        ".jsx":"JavaScript", ".ts":"TypeScript", ".tsx":"TypeScript", ".md":"Markdown",
        ".json":"JSON", ".toml":"TOML", ".yaml":"YAML", ".yml":"YAML", ".txt":"Text",
        ".css":"CSS", ".html":"HTML", ".go":"Go", ".rs":"Rust", ".java":"Java"}
SKIP_DIR = {".git", ".venv", "venv", "node_modules", "vendor", "dist", "build",
            "coverage", ".next", "__pycache__", ".ssh", ".aws", ".terraform"}
SECRET = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-live-|sk-proj-)[A-Za-z0-9_-]{12,}|AKIA[A-Z0-9]{16}|(?:password|api[_-]?key|secret|access[_-]?token)[\"']?\s*[:=]\s*[\"'][^\s\"']{8,}", re.I)


class ImportIssue(ValueError):
    pass


def repo_name(url):
    match = re.fullmatch(rf"https://github\.com/({NAME}/{NAME})/?", url)
    if not match:
        raise ImportIssue("Use a public https://github.com/owner/repo URL.")
    return match[1].removesuffix(".git")


def download(url, limit):
    # All callers construct the scheme and host internally. Refuse all redirects.
    deadline = time.monotonic() + 60
    try:
        with httpx.stream("GET", url, headers={"User-Agent": "CodeMind-local",
                          "Accept-Encoding":"identity"}, timeout=12, trust_env=False) as response:
            if response.status_code in (403, 429):
                reset = response.headers.get("x-ratelimit-reset", "unknown")
                raise ImportIssue(f"GitHub request limited or denied. Rate-limit reset (Unix): {reset}")
            if response.status_code != 200:
                raise ImportIssue(f"GitHub returned HTTP {response.status_code}. Check the public repository and branch.")
            output = bytearray()
            for part in response.iter_bytes(65536):
                if len(output) + len(part) > limit or time.monotonic() > deadline:
                    raise ImportIssue("Download byte or time limit reached.")
                output.extend(part)
            return bytes(output)
    except httpx.HTTPError as exc:
        raise ImportIssue("GitHub connection failed. Check connectivity and retry.") from exc


def resolve(url, branch):
    name = repo_name(url)
    prefix = "https://api.github.com/repos/" + name
    metadata = json.loads(download(prefix, MIB))
    if metadata.get("private") is not False or repo_name("https://github.com/" + metadata["full_name"]).lower() != name.lower():
        raise ImportIssue("Public repository identity could not be verified.")
    branch = branch or metadata["default_branch"]
    if not branch or len(branch) > 255 or any(ord(c) < 32 for c in branch):
        raise ImportIssue("Invalid branch.")
    ref = json.loads(download(prefix + "/branches/" + quote(branch, safe=""), MIB))
    sha = ref["commit"]["sha"]
    if not SHA.fullmatch(sha) or ref["name"] != branch:
        raise ImportIssue("Unexpected branch or commit identity from GitHub.")
    return dict(name=metadata["full_name"], github_id=metadata["id"], branch=branch, sha=sha,
                description=metadata.get("description"), stars=metadata["stargazers_count"])


def fetch_archive(name, sha):
    if not re.fullmatch(rf"{NAME}/{NAME}", name) or not SHA.fullmatch(sha):
        raise ImportIssue("Invalid snapshot identity.")
    return download(f"https://codeload.github.com/{name}/zip/{sha}", LIMITS["download"])


def line_bytes(data):
    if not data:
        return []
    lines = data.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    return [line.removesuffix(b"\r") for line in lines]


def manifest(archive):
    entries = archive.infolist()
    if len(entries) > LIMITS["entries"] or sum(e.file_size for e in entries) > LIMITS["expanded"]:
        raise ImportIssue("Archive entry or expanded size limit reached.")
    files, seen, roots = {}, set(), set()
    for item in entries:
        name = item.orig_filename.rstrip("/")
        parts = name.split("/")
        if ("\\" in name or ":" in name or any(p in ("", ".", "..") for p in parts)
                or any(ord(c) < 32 for c in name) or name.casefold() in seen):
            raise ImportIssue("Unsafe or duplicate archive path.")
        seen.add(name.casefold())
        roots.add(parts[0])
        kind = stat.S_IFMT(item.external_attr >> 16)
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR) or item.flag_bits & 1:
            raise ImportIssue("Linked, special or encrypted archive entry.")
        if not item.is_dir():
            if len(parts) < 2:
                raise ImportIssue("Invalid archive root.")
            files["/".join(parts[1:])] = item
    if len(roots) != 1:
        raise ImportIssue("Expected one snapshot root.")
    return files


def ignore_rules(archive, files):
    rules = {}
    for path, item in files.items():
        if path.split("/")[-1] == ".gitignore":
            if item.file_size > LIMITS["file_bytes"]:
                raise ImportIssue("Oversized ignore file.")
            rules[path.rpartition("/")[0]] = GitIgnoreSpec.from_lines(
                archive.read(item).decode("utf-8-sig", "replace").splitlines())
    return rules


def ignored(path, rules, excludes):
    parts = path.split("/")
    if excludes.match_file(path):
        return True
    active = []
    for i in range(len(parts)):
        base = "/".join(parts[:i])
        if base in rules:
            active.append((i, rules[base]))
        decision = False
        for offset, spec in active:
            relative = "/".join(parts[offset:i+1]) + ("/" if i+1 < len(parts) else "")
            result = spec.check_file(relative).include
            if result is not None:
                decision = result
        if decision:
            return True
    return False


def parse_archive(raw, progress=lambda count: None):
    skipped, accepted = Counter(), []
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = manifest(archive)
        rules = ignore_rules(archive, files)
        excludes = GitIgnoreSpec.from_lines(EXCLUDES)
        for index, (path, item) in enumerate(files.items(), 1):
            if index % 32 == 0:
                progress(index)
            p = PurePosixPath(path.lower())
            language = LANG.get(p.suffix)
            if set(p.parts) & SKIP_DIR or p.name.endswith((".min.js", ".min.css", ".map", "-lock.json")):
                skipped["generated_or_dependency"] += 1
            elif p.name.startswith((".env", "credentials", "id_rsa", "id_ed25519")) or p.suffix in {".pem",".key",".p12",".pfx"}:
                skipped["sensitive_name"] += 1
            elif ignored(path, rules, excludes):
                skipped["ignored"] += 1
            elif not language or item.file_size > LIMITS["file_bytes"]:
                skipped["unsupported_or_large"] += 1
            else:
                data = archive.read(item)
                try:
                    data.decode("utf-8")
                except UnicodeDecodeError:
                    skipped["binary"] += 1
                    continue
                if b"\0" in data or SECRET.search(data):
                    skipped["binary_or_sensitive"] += 1
                    continue
                if len(accepted) >= LIMITS["files"]:
                    raise ImportIssue("Accepted file limit reached.")
                accepted.append((path, language, data, hashlib.sha256(data).hexdigest(), len(line_bytes(data))))
    return accepted, skipped
