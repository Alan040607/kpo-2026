import json
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from common.errors import install_storage_handlers

from analysis.analyzer import analyze

ROOT = Path(os.getenv("DATA_DIR", "data/analysis"))
STORE_URL = os.getenv("STORE_URL", "http://localhost:8001")


@contextmanager
def database():
    connection = sqlite3.connect(ROOT / "analysis.sqlite")
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


@asynccontextmanager
async def lifespan(app):
    ROOT.mkdir(parents=True, exist_ok=True)
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reports (
            id TEXT PRIMARY KEY, submission_id TEXT NOT NULL, artifact_id TEXT NOT NULL,
            success INTEGER NOT NULL, checks_json TEXT NOT NULL, created_at TEXT NOT NULL)""")
    yield


app = FastAPI(title="ВышBuild — Analyze", lifespan=lifespan)
install_storage_handlers(app)


class CheckResult(BaseModel):
    name: str
    passed: bool
    message: str


class BuildReport(BaseModel):
    id: str
    submission_id: str
    artifact_id: str
    success: bool
    checks: list[CheckResult]
    created_at: str


class AnalysisRequest(BaseModel):
    submission_id: UUID
    artifact_id: UUID


def serialize(row):
    report = dict(row)
    report["success"] = bool(report["success"])
    report["checks"] = json.loads(report.pop("checks_json"))
    return report


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyses", status_code=201, response_model=BuildReport, responses={
    404: {"description": "Артефакт не найден"}, 502: {"description": "Некорректный ответ Store"},
    503: {"description": "Store или локальное хранилище недоступны"}, 504: {"description": "Тайм-аут Store"}})
def create_report(body: AnalysisRequest):
    try:
        with httpx.Client(timeout=10) as client:
            metadata = client.get(f"{STORE_URL}/artifacts/{body.artifact_id}/metadata")
            metadata.raise_for_status()
            response = client.get(f"{STORE_URL}/artifacts/{body.artifact_id}")
            response.raise_for_status()
        filename = metadata.json()["filename"]
        if not isinstance(filename, str) or not filename:
            raise ValueError("Invalid filename")
    except httpx.TimeoutException:
        raise HTTPException(504, "Store не ответил вовремя")
    except httpx.HTTPStatusError as error:
        code = 404 if error.response.status_code == 404 else 502
        raise HTTPException(code, "Не удалось получить артефакт из Store")
    except httpx.RequestError:
        raise HTTPException(503, "Store недоступен")
    except (ValueError, KeyError, TypeError):
        raise HTTPException(502, "Некорректный ответ Store")
    result = analyze(filename, response.content)
    report = {"id": str(uuid4()), "submission_id": str(body.submission_id),
              "artifact_id": str(body.artifact_id), "success": result["success"],
              "checks_json": json.dumps(result["checks"], ensure_ascii=False),
              "created_at": datetime.now(timezone.utc).isoformat()}
    with database() as db:
        db.execute("INSERT INTO reports VALUES (:id,:submission_id,:artifact_id,:success,:checks_json,:created_at)", report)
    return serialize(report)


@app.get("/reports/{report_id}", response_model=BuildReport, responses={404: {"description": "Отчёт не найден"}})
def get_report(report_id: str):
    with database() as db:
        row = db.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Отчёт не найден")
    return serialize(row)
