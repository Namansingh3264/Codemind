import io
import sys
import zipfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app import ingest, main


def packed(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return stream.getvalue()


@pytest.fixture
def fixture_zip():
    return packed([
        ("root/.gitignore", "*.log\nsub/skip*\n"),
        ("root/sub/.gitignore", "!skip-me.js\n"),
        ("root/sub/skip-me.js", b"one\r\ntwo\r\nthree\r\nfour\r\n"),
        ("root/sub/skip-other.js", b"omit"),
        ("root/ignored.log", b"omit"),
        ("root/.env.example", b"omit"),
        ("root/config.py", b"api_key = 'synthetic-placeholder-only'"),
        ("root/node_modules/installed.js", b"omit"),
        ("root/binary.py", b"a\x00b"),
        ("root/raise.py", b"raise RuntimeError('Imported code executed')\n"),
        ("root/empty.py", b""),
    ])


@pytest.fixture
def account(monkeypatch, tmp_path, fixture_zip):
    monkeypatch.setenv("CODEMIND_DATA_DIR", str(tmp_path))
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    main.throttle.clear()
    monkeypatch.setattr(ingest,"fetch_archive", lambda name,sha: fixture_zip)
    monkeypatch.setattr(ingest,"resolve", lambda url,branch: dict(name="example/source", github_id=23,
                        branch=branch or "main", sha="a"*40,description="Sample",stars=1))
    def new(email):
        client = TestClient(main.app,base_url="http://localhost:8000",headers={"X-CodeMind-Request":"1"})
        assert client.post("/api/v1/auth/register",json={"email":email,"password":"local test password"}).status_code == 201
        return client
    return new
