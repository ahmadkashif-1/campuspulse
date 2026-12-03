from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.dependencies import require_roles
from backend.app.models import Role, User
from backend.app.schemas.onboarding import ImportSummary
from backend.app.services.import_service import (
    STUDENTS_TEMPLATE,
    TEACHERS_TEMPLATE,
    import_students_csv,
    import_teachers_csv,
)

router = APIRouter(prefix="/imports", tags=["bulk imports"])
MAX_CSV_BYTES = 5 * 1024 * 1024


async def _decode_csv(file: UploadFile) -> str:
    try:
        contents = await file.read(MAX_CSV_BYTES + 1)
        if len(contents) > MAX_CSV_BYTES:
            raise HTTPException(
                status_code=413,
                detail="CSV uploads must be 5 MB or smaller",
            )
        try:
            return contents.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail="CSV file must use UTF-8 encoding",
            ) from exc
    finally:
        await file.close()


def _template(filename: str, content: str) -> Response:
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/templates/students")
def download_students_template(
    _: User = Depends(require_roles(Role.PRINCIPAL)),
) -> Response:
    return _template("students_template.csv", STUDENTS_TEMPLATE)


@router.post("/students", response_model=ImportSummary)
async def upload_students(
    file: UploadFile = File(...),
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ImportSummary:
    csv_text = await _decode_csv(file)
    try:
        summary = import_students_csv(db, school_id=user.school_id, csv_text=csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return summary


@router.get("/templates/teachers")
def download_teachers_template(
    _: User = Depends(require_roles(Role.PRINCIPAL)),
) -> Response:
    return _template("teachers_template.csv", TEACHERS_TEMPLATE)


@router.post("/teachers", response_model=ImportSummary)
async def upload_teachers(
    file: UploadFile = File(...),
    user: User = Depends(require_roles(Role.PRINCIPAL)),
    db: Session = Depends(get_db),
) -> ImportSummary:
    csv_text = await _decode_csv(file)
    try:
        summary = import_teachers_csv(db, school_id=user.school_id, csv_text=csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return summary
