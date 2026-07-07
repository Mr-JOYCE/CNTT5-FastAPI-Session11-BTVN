from datetime import datetime, timezone
from http import HTTPStatus
import os
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Column, Enum, Integer, String, create_engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "mysql+pymysql://user:password@localhost:3306/parking_db",
)

engine = create_engine(DATABASE_URL, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
Base = declarative_base()


class MedicalDevice(Base):
    __tablename__ = "medical_devices"

    id = Column(Integer, primary_key=True, index=True)
    device_code = Column(String(50), unique=True, nullable=False, index=True)
    device_name = Column(String(255), nullable=False)
    department = Column(String(100), nullable=False)
    status = Column(Enum("ACTIVE", "INACTIVE", name="device_status"), nullable=False, default="ACTIVE")


class MedicalDeviceCreate(BaseModel):
    device_code: str = Field(..., min_length=1)
    device_name: str = Field(..., min_length=3)
    department: str = Field(..., min_length=1)
    status: Literal["ACTIVE", "INACTIVE"] = Field(default="ACTIVE")

    @field_validator("device_code")
    def validate_device_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("device_code must not be empty")
        return cleaned

    @field_validator("device_name")
    def validate_device_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("device_name must contain at least 3 characters")
        return cleaned

    @field_validator("department")
    def validate_department(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("department must not be empty")
        return cleaned


class MedicalDeviceResponse(BaseModel):
    id: int
    device_code: str
    device_name: str
    department: str
    status: Literal["ACTIVE", "INACTIVE"]

    class Config:
        orm_mode = True


def build_response(status_code: int, message: str, error: str | None, data, path: str) -> dict:
    return {
        "statusCode": status_code,
        "message": message,
        "error": error,
        "data": data,
        "path": path,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


app = FastAPI()


@app.on_event("startup")
def startup_event() -> None:
    Base.metadata.create_all(bind=engine)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=build_response(
            exc.status_code,
            exc.detail if isinstance(exc.detail, str) else str(exc.detail),
            HTTPStatus(exc.status_code).phrase,
            None,
            request.url.path,
        ),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=build_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Validation error",
            HTTPStatus(status.HTTP_422_UNPROCESSABLE_ENTITY).phrase,
            None,
            request.url.path,
        ),
    )


@app.post("/devices", status_code=status.HTTP_201_CREATED)
def create_medical_device(
    payload: MedicalDeviceCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    device = MedicalDevice(
        device_code=payload.device_code,
        device_name=payload.device_name,
        department=payload.department,
        status=payload.status,
    )

    try:
        db.add(device)
        db.commit()
        db.refresh(device)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Device code already exists",
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database transaction failed",
        )

    return build_response(
        status.HTTP_201_CREATED,
        "Thêm thiết bị y tế thành công",
        None,
        MedicalDeviceResponse.from_orm(device).dict(),
        request.url.path,
    )


@app.get("/devices")
def list_medical_devices(request: Request, db: Session = Depends(get_db)) -> dict:
    devices = db.query(MedicalDevice).all()
    return build_response(
        status.HTTP_200_OK,
        "Lấy danh sách thiết bị y tế thành công",
        None,
        [MedicalDeviceResponse.from_orm(device).dict() for device in devices],
        request.url.path,
    )


@app.get("/devices/{device_id}")
def get_medical_device(device_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    device = db.query(MedicalDevice).filter(MedicalDevice.id == device_id).first()
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found",
        )

    return build_response(
        status.HTTP_200_OK,
        "Lấy chi tiết thiết bị y tế thành công",
        None,
        MedicalDeviceResponse.from_orm(device).dict(),
        request.url.path,
    )
