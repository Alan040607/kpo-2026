import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4
from uuid import UUID
from pydantic import ValidationError
from common.errors import install_storage_handlers

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from gateway import clients
from gateway.database import database, initialize, update
from gateway.schemas import AssignmentReports, Report, Submission, SubmissionResult

STORE_URL = os.getenv("STORE_URL", "http://localhost:8001")
ANALYSIS_URL = os.getenv("ANALYSIS_URL", "http://localhost:8002")
BASE = Path(__file__).parent
logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(title="ВышBuild", version="1.0.0", lifespan=lifespan,
              description="Синхронный приём и статическая проверка .py и .zip. Код не исполняется.")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
install_storage_handlers(app)
templates = Jinja2Templates(directory=BASE / "templates")


@app.get("/health", tags=["Состояние"])
def health():
    return {"status": "ok"}


@app.get("/submissions/{submission_id}", tags=["Сдачи"], response_model=Submission)
def submission(submission_id: str):
    with database() as db:
        row = db.execute("SELECT * FROM submissions WHERE id=?", (submission_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Сдача не найдена")
    return dict(row)


@app.post("/submissions", status_code=201, tags=["Сдачи"], response_model=SubmissionResult, responses={
    413: {"description": "Файл больше 10 МиБ"}, 415: {"description": "Неподдерживаемый формат"},
    503: {"description": "Зависимый сервис недоступен; detail содержит идентификатор сдачи"},
    504: {"description": "Истекло время ожидания"}})
def create_submission(student: str = Form(..., min_length=1, max_length=100),
                      assignment_id: str = Form(..., min_length=1, max_length=64),
                      file: UploadFile = File(...)):
    student, assignment_id = student.strip(), assignment_id.strip()
    if not student or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", assignment_id):
        raise HTTPException(422, "Укажите студента; задание: латинские буквы, цифры, дефис или подчёркивание")
    filename = (file.filename or "").replace("\\", "/").split("/")[-1]
    if Path(filename).suffix.lower() not in {".py", ".zip"}:
        raise HTTPException(415, "Разрешены только .py и .zip")
    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(0)
    if size > 10 * 1024 * 1024:
        raise HTTPException(413, "Максимальный размер — 10 МиБ")
    sid = str(uuid4())
    with database() as db:
        db.execute("INSERT INTO submissions (id,student,assignment_id,status,created_at) VALUES (?,?,?,'processing',?)",
                   (sid, student, assignment_id, datetime.now(timezone.utc).isoformat()))
    try:
        artifact = clients.json_request("Store", "POST", f"{STORE_URL}/artifacts",
                                        files={"file": (filename, file.file, "application/octet-stream")})
        UUID(artifact["id"])
        update(sid, artifact_id=artifact["id"])
        report = clients.json_request("Analyze", "POST", f"{ANALYSIS_URL}/analyses",
                                      json={"submission_id": sid, "artifact_id": artifact["id"]})
        report = validate_report(report, submission_id=sid, artifact_id=artifact["id"])
        update(sid, report_id=report["id"], status="passed" if report["success"] else "failed")
        logger.info("submission=%s status=%s", sid, "passed" if report["success"] else "failed")
        return {"submission": submission(sid), "report": report}
    except (HTTPException, KeyError, TypeError, ValueError) as error:
        code = error.status_code if isinstance(error, HTTPException) else 502
        message = str(error.detail) if isinstance(error, HTTPException) else "Некорректный ответ сервиса"
        update(sid, status="error", error_message=message)
        saved = submission(sid)
        logger.warning("submission=%s error=%s", sid, message)
        raise HTTPException(code, {"message": message, "submission_id": sid,
                                   "artifact_id": saved["artifact_id"],
                                   "hint": "Можно отправить работу заново — это будет новая сдача"})
    finally:
        file.file.close()


@app.get("/reports/{report_id}", tags=["Отчёты"], response_model=Report)
def report(report_id: str):
    value = clients.json_request("Analyze", "GET", f"{ANALYSIS_URL}/reports/{quote(report_id, safe='')}")
    return validate_report(value, report_id=report_id)


def validate_report(value, submission_id=None, artifact_id=None, report_id=None):
    """Reject a broken upstream contract before saving a successful state."""
    try:
        result = Report.model_validate(value, strict=True).model_dump()
        for key in ("id", "submission_id", "artifact_id"):
            UUID(result[key])
        expected = {"submission_id": submission_id, "artifact_id": artifact_id, "id": report_id}
        if any(result[key] != wanted for key, wanted in expected.items() if wanted is not None):
            raise ValueError("Mismatched report identifiers")
        return result
    except (ValidationError, ValueError, TypeError):
        raise HTTPException(502, "Analyze: некорректный отчёт или идентификаторы")


@app.get("/assignments/{assignment_id}/reports", tags=["Отчёты"], response_model=AssignmentReports)
def assignment_reports(assignment_id: str):
    with database() as db:
        rows = db.execute("SELECT * FROM submissions WHERE assignment_id=? ORDER BY created_at DESC",
                          (assignment_id,)).fetchall()
    items = []
    counts = {"total": len(rows), "passed": 0, "failed": 0, "error": 0, "processing": 0}
    warnings = []
    unavailable = None
    for row in rows:
        item = dict(row)
        counts[item["status"]] += 1
        item["report"] = None
        if item["report_id"]:
            if unavailable:
                item["report_error"] = unavailable
            else:
                try:
                    item["report"] = validate_report(report(item["report_id"]),
                                                     submission_id=item["id"], artifact_id=item["artifact_id"])
                except HTTPException as error:
                    item["report_error"] = str(error.detail)
                    if error.status_code in {502, 503, 504}:
                        unavailable = str(error.detail)
                    warnings.append(str(error.detail))
        items.append(item)
    return {"assignment_id": assignment_id, "summary": counts, "submissions": items,
            "warnings": sorted(set(warnings))}


@app.get("/artifacts/{artifact_id}", tags=["Файлы"])
def download(artifact_id: str):
    response = clients.request("Store", "GET", f"{STORE_URL}/artifacts/{quote(artifact_id, safe='')}")
    return Response(response.content, media_type="application/octet-stream",
                    headers={"Content-Disposition": response.headers.get("Content-Disposition", "attachment")})


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home(request: Request):
    return templates.TemplateResponse(request=request, name="home.html")


@app.get("/ui/assignments/{assignment_id}", response_class=HTMLResponse, include_in_schema=False)
def assignment_page(request: Request, assignment_id: str):
    return templates.TemplateResponse(request=request, name="reports.html",
                                      context=assignment_reports(assignment_id))
