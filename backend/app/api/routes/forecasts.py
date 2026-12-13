from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_admin
from app.models import ForecastImportJob
from app.schemas.weather import ForecastImportAccepted
from app.services.object_store import ObjectStore, ObjectStoreError


router = APIRouter(prefix="/forecasts", tags=["forecasts"])
SUPPORTED_EXTENSIONS = {".json", ".csv", ".parquet", ".grib", ".grib2", ".grb", ".grb2"}


@router.post("/import", response_model=ForecastImportAccepted, status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_admin)])
async def submit_forecast_import(
    file: UploadFile = File(...),
    source: str = Form(..., min_length=1, max_length=80),
    run_time: datetime | None = Form(default=None),
    session: Session = Depends(get_db),
) -> ForecastImportAccepted:
    extension = Path(file.filename or "").suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"Unsupported forecast file type: {extension or 'unknown'}.")
    if run_time and run_time.tzinfo is None:
        raise HTTPException(status_code=422, detail="run_time must include a timezone (use UTC ISO 8601).")
    content = await file.read()
    settings = get_settings()
    if not content:
        raise HTTPException(status_code=422, detail="Forecast upload is empty.")
    if len(content) > settings.upload_max_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Forecast upload exceeds configured size limit.")
    file_hash = sha256(content).hexdigest()
    object_path = f"forecast-imports/{file_hash}{extension}"
    try:
        ObjectStore().put_bytes(object_path, content, file.content_type)
    except ObjectStoreError as error:
        raise HTTPException(status_code=503, detail="Forecast file storage is unavailable.") from error
    job = ForecastImportJob(
        object_path=object_path,
        filename=file.filename or f"forecast{extension}",
        content_type=file.content_type,
        source=source.strip(),
        run_time=run_time,
        model_version=settings.weather_model_version,
        processing_version=settings.weather_processing_version,
    )
    session.add(job)
    session.commit()
    return ForecastImportAccepted(
        job_id=job.job_id,
        status=job.status,
        message="Đã xếp hàng. Chạy weather pipeline riêng để kiểm tra, hiệu chỉnh và ghi forecast.",
    )
