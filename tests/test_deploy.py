"""배포 구성: 시작 파일, 상태 확인, 보안·캐시 헤더, 올리지 않을 파일."""

import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sugang import web

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(web.app)


def test_entrypoint_exposes_the_app():
    spec = importlib.util.spec_from_file_location("server", ROOT / "server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    assert server.app is web.app


def test_health_reads_data_and_fails_without_it(monkeypatch):
    assert client.get("/api/health").json()["ok"] is True

    def broken(*_):
        raise FileNotFoundError
    monkeypatch.setattr(web, "catalog", broken)
    assert client.get("/api/health").status_code == 503


@pytest.mark.parametrize("path", ["/", "/static/app.js", "/sw.js", "/api/years", "/api/catalog/2026"])
def test_public_files_are_cached_by_cdn_only(path):
    h = client.get(path).headers
    assert h["cache-control"] == "no-cache" and "max-age" in h["cdn-cache-control"]
    assert "frame-ancestors 'none'" in h["content-security-policy"]


def test_student_data_is_never_cached():
    ok = client.post("/api/evaluate", json={"year": 2026, "taken": []})
    missing = client.get("/api/catalog/1999")
    for r in (ok, missing, client.get("/api/health")):
        assert r.headers["cache-control"] == "no-store" and "cdn-cache-control" not in r.headers


def test_oversized_input_is_rejected():
    too_many = {"year": 2026, "plan": {f"{i}-1": [] for i in range(9)}}
    assert client.post("/api/evaluate", json=too_many).status_code == 422
    long_slot = {"year": 2026, "plan": {"1-1": ["111532"] * 201}}
    assert client.post("/api/evaluate", json=long_slot).status_code == 422


def test_private_files_are_not_uploaded():
    ignored = (ROOT / ".vercelignore").read_text(encoding="utf-8").split("\n")
    assert {".env", ".env.*", "data/user", "data/raw"} <= set(ignored)
    conf = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert "data/user/**" in conf["functions"]["server.py"]["excludeFiles"]
