from datetime import datetime, timezone
from http import HTTPStatus
import os

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Boolean, Column, Integer, String, UniqueConstraint, create_engine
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


class ParkingSlot(Base):
    __tablename__ = "parking_slots"
    __table_args__ = (UniqueConstraint("slot_code", name="uq_parking_slot_code"),)

    id = Column(Integer, primary_key=True, index=True)
    slot_code = Column(String(50), unique=True, nullable=False, index=True)
    zone_name = Column(String(255), nullable=False)
    max_weight = Column(Integer, nullable=False)
    is_available = Column(Boolean, nullable=False, default=True)


class ParkingSlotCreate(BaseModel):
    slot_code: str = Field(..., min_length=1)
    zone_name: str = Field(..., min_length=3)
    max_weight: int = Field(..., gt=0)
    is_available: bool = Field(default=True)

    @field_validator("slot_code")
    def validate_slot_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("slot_code must not be empty")
        return cleaned

    @field_validator("zone_name")
    def validate_zone_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("zone_name must contain at least 3 characters")
        return cleaned


class ParkingSlotResponse(BaseModel):
    id: int
    slot_code: str
    zone_name: str
    max_weight: int
    is_available: bool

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


@app.post("/parking-slots", status_code=status.HTTP_201_CREATED)
def create_parking_slot(
    payload: ParkingSlotCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    parking_slot = ParkingSlot(
        slot_code=payload.slot_code,
        zone_name=payload.zone_name,
        max_weight=payload.max_weight,
        is_available=payload.is_available,
    )

    try:
        db.add(parking_slot)
        db.commit()
        db.refresh(parking_slot)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="slot_code already exists",
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database transaction failed",
        )

    return build_response(
        status.HTTP_201_CREATED,
        "Thêm vị trí đỗ xe thành công",
        None,
        ParkingSlotResponse.from_orm(parking_slot).dict(),
        request.url.path,
    )


@app.get("/parking-slots")
def list_parking_slots(request: Request, db: Session = Depends(get_db)) -> dict:
    parking_slots = db.query(ParkingSlot).all()
    return build_response(
        status.HTTP_200_OK,
        "Lấy danh sách vị trí đỗ xe thành công",
        None,
        [ParkingSlotResponse.from_orm(slot).dict() for slot in parking_slots],
        request.url.path,
    )


@app.get("/parking-slots/{slot_id}")
def get_parking_slot(slot_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    parking_slot = db.query(ParkingSlot).filter(ParkingSlot.id == slot_id).first()
    if not parking_slot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Parking slot not found",
        )

    return build_response(
        status.HTTP_200_OK,
        "Lấy chi tiết vị trí đỗ xe thành công",
        None,
        ParkingSlotResponse.from_orm(parking_slot).dict(),
        request.url.path,
    )
