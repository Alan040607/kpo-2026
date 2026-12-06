"""Artifact storage. This service knows nothing about students or reports."""
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from common.errors import install_storage_handlers

ROOT = Path(os.getenv("DATA_DIR", "data/store"))
MAX_BYTES = 10 * 1024 * 1024


@contextmanager
def database():
    connection = sqlite3.connect(ROOT / "store.sqlite")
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
        db.execute("""CREATE TABLE IF NOT EXISTS artifacts (
            id TEXT PRIMARY KEY, filename TEXT NOT NULL, size INTEGER NOT NULL,
            created_at TEXT NOT NULL)""")
    yield


app = FastAPI(title="ВышBuild — Store", lifespan=lifespan)
install_storage_handlers(app)


class Artifact(BaseModel):
    id: str
    filename: str
    size: int
    created_at: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/artifacts", status_code=201, response_model=Artifact,
          responses={413: {"description": "Файл больше 10 МиБ"}, 503: {"description": "Хранилище недоступно"}})
def upload(file: UploadFile = File(...)):
    artifact_id = str(uuid4())
    path = ROOT / artifact_id
    size = 0
    try:
        with path.open("xb") as output:
            while chunk := file.file.read(64 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, "Максимальный размер файла — 10 МиБ")
                output.write(chunk)
        filename = (file.filename or "artifact").replace("\\", "/").split("/")[-1]
        result = {"id": artifact_id, "filename": filename, "size": size,
                  "created_at": datetime.now(timezone.utc).isoformat()}
        with database() as db:
            db.execute("INSERT INTO artifacts VALUES (:id,:filename,:size,:created_at)", result)
        return result
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        file.file.close()


def get_artifact(artifact_id: str):
    with database() as db:
        row = db.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Артефакт не найден")
    return dict(row)


@app.get("/artifacts/{artifact_id}/metadata", response_model=Artifact,
         responses={404: {"description": "Артефакт не найден"}})
def metadata(artifact_id: str):
    return get_artifact(artifact_id)


@app.get("/artifacts/{artifact_id}")
def download(artifact_id: str):
    artifact = get_artifact(artifact_id)
    path = ROOT / artifact["id"]
    if not path.is_file():
        raise HTTPException(404, "Файл артефакта отсутствует")
    return FileResponse(path, filename=artifact["filename"], media_type="application/octet-stream")
