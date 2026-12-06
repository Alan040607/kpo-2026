from contextlib import ExitStack
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from store import main as store
from analysis import main as analysis
from gateway import main as gateway, database as gateway_db


@pytest.fixture
def system(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path / "store")
    monkeypatch.setattr(analysis, "ROOT", tmp_path / "analysis")
    monkeypatch.setattr(gateway_db, "ROOT", tmp_path / "gateway")
    with ExitStack() as stack:
        clients = {"store": stack.enter_context(TestClient(store.app)),
                   "analysis": stack.enter_context(TestClient(analysis.app)),
                   "gateway": stack.enter_context(TestClient(gateway.app))}
        def dispatch(request):
            target = clients["store" if request.url.port == 8001 else "analysis"]
            return target.request(request.method, request.url.path, content=request.read(), headers=dict(request.headers))
        original = httpx.Client
        monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(dispatch), **kwargs))
        yield clients


def submit(client, data=b"x=1", filename="main.py"):
    return client.post("/submissions", data={"student": "Alice", "assignment_id": "HW-3"},
                       files={"file": (filename, data)})


def test_end_to_end(system):
    client = system["gateway"]
    response = submit(client)
    assert response.status_code == 201
    item = response.json()
    assert item["submission"]["status"] == "passed"
    assert client.get('/reports/' + item['report']['id']).json()["success"] is True
    assert client.get('/artifacts/' + item['submission']['artifact_id']).content == b"x=1"
    assert submit(client, b"x=").json()["submission"]["status"] == "failed"
    summary = client.get("/assignments/HW-3/reports").json()
    assert summary["summary"] == {"total": 2, "passed": 1, "failed": 1, "error": 0, "processing": 0}
    page = client.get("/ui/assignments/HW-3")
    assert page.status_code == 200 and "Alice" in page.text


@pytest.mark.parametrize("path", ["/submissions/missing", "/reports/missing", "/artifacts/missing"])
def test_not_found(system, path):
    assert system["gateway"].get(path).status_code == 404


def test_validation(system):
    client = system["gateway"]
    assert submit(client, filename="a.exe").status_code == 415
    assert client.post("/submissions").status_code == 422
    assert submit(client, b"x" * (10 * 1024 * 1024 + 1)).status_code == 413


@pytest.mark.parametrize("service,status", [("Store", 503), ("Analyze", 503), ("Analyze", 504)])
def test_dependency_failure(system, monkeypatch, service, status):
    from fastapi import HTTPException
    original = gateway.clients.json_request
    def failing(name, *args, **kwargs):
        if name == service:
            raise HTTPException(status, name + " unavailable")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(gateway.clients, "json_request", failing)
    response = submit(system["gateway"])
    assert response.status_code == status
    detail = response.json()["detail"]
    saved = system["gateway"].get('/submissions/' + detail['submission_id']).json()
    assert saved["status"] == "error"
    assert bool(saved["artifact_id"]) == (service == "Analyze")


def test_html_escapes_student(system):
    client = system["gateway"]
    client.post("/submissions", data={"student": "<script>alert(1)</script>", "assignment_id": "HW-3"}, files={"file": ("a.py", b"x=1")})
    page = client.get("/ui/assignments/HW-3").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_restart_keeps_results(system):
    client = system["gateway"]
    saved = submit(client).json()["submission"]
    with gateway_db.database() as db:
        db.execute("INSERT INTO submissions (id,student,assignment_id,status,created_at) VALUES (?,?,?,'processing','now')", ("interrupted", "Bob", "HW-3"))
    gateway_db.initialize()
    assert client.get('/submissions/' + saved['id']).json()["status"] == "passed"
    assert client.get("/submissions/interrupted").json()["status"] == "error"
    assert client.get('/reports/' + saved['report_id']).status_code == 200


def test_store_limit_cleans_file(system, monkeypatch):
    monkeypatch.setattr(store, "MAX_BYTES", 3)
    response = system["store"].post("/artifacts", files={"file": ("a.py", b"1234")})
    assert response.status_code == 413
    assert list(store.ROOT.iterdir()) == [store.ROOT / "store.sqlite"]


def test_analysis_missing_artifact(system):
    assert system["analysis"].post("/analyses", json={"submission_id": str(uuid4()), "artifact_id": str(uuid4())}).status_code == 404


@pytest.mark.parametrize("corruption", ["missing", "wrong_id", "wrong_verdict", "bad_check", "bad_bool"])
def test_corrupt_report_never_marks_passed(system, monkeypatch, corruption):
    original = gateway.clients.json_request
    def corrupt(service, *args, **kwargs):
        value = original(service, *args, **kwargs)
        if service == "Analyze":
            if corruption == "missing":
                value.pop("created_at")
            elif corruption == "wrong_id":
                value["submission_id"] = str(uuid4())
            elif corruption == "wrong_verdict":
                value["success"] = False
            elif corruption == "bad_check":
                value["checks"] = [{}]
            else:
                value["success"] = "true"
        return value
    monkeypatch.setattr(gateway.clients, "json_request", corrupt)
    response = submit(system["gateway"])
    assert response.status_code == 502
    sid = response.json()["detail"]["submission_id"]
    assert system["gateway"].get('/submissions/' + sid).json()["status"] == "error"


def test_corrupt_report_read_is_degraded(system, monkeypatch):
    result = submit(system["gateway"]).json()
    original = gateway.clients.json_request
    def corrupt(service, *args, **kwargs):
        value = original(service, *args, **kwargs)
        if service == "Analyze":
            value["checks"] = []
        return value
    monkeypatch.setattr(gateway.clients, "json_request", corrupt)
    client = system["gateway"]
    assert client.get('/reports/' + result['report']['id']).status_code == 502
    summary = client.get('/assignments/HW-3/reports')
    assert summary.status_code == 200 and summary.json()["warnings"]
    assert client.get('/ui/assignments/HW-3').status_code == 200


@pytest.mark.parametrize("service", ["store", "analysis", "gateway"])
def test_database_failure_is_readable(system, monkeypatch, service):
    import sqlite3
    def broken():
        raise sqlite3.OperationalError("internal path must not leak")
    module = {"store": store, "analysis": analysis, "gateway": gateway}[service]
    monkeypatch.setattr(module, "database", broken)
    path = {"store": "/artifacts/missing/metadata", "analysis": "/reports/missing", "gateway": "/submissions/missing"}[service]
    response = system[service].get(path)
    assert response.status_code == 503
    assert "internal path" not in response.text
    assert "detail" in response.json()


def test_internal_swagger_has_response_schemas(system):
    for service, path, method, code in [("store", "/artifacts", "post", "201"),
                                        ("analysis", "/analyses", "post", "201"),
                                        ("gateway", "/submissions", "post", "201")]:
        spec = system[service].get('/openapi.json').json()
        assert "$ref" in spec['paths'][path][method]['responses'][code]['content']['application/json']['schema']
