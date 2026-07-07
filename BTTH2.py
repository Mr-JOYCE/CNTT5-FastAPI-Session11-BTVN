from datetime import datetime, timezone
from http import HTTPStatus
import os

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Column, Float, Integer, String, UniqueConstraint, create_engine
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


class SmartHomePlan(Base):
    __tablename__ = "smart_home_plans"
    __table_args__ = (UniqueConstraint("plan_code", name="uq_smart_home_plan_code"),)

    id = Column(Integer, primary_key=True, index=True)
    plan_code = Column(String(50), unique=True, nullable=False, index=True)
    plan_name = Column(String(255), nullable=False)
    device_quantity = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)


class SmartHomePlanCreate(BaseModel):
    plan_code: str = Field(..., min_length=1)
    plan_name: str = Field(..., min_length=1)
    device_quantity: int = Field(..., gt=0)
    price: float = Field(..., gt=0)

    @field_validator("plan_code")
    def validate_plan_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("plan_code must not be empty")
        return cleaned

    @field_validator("plan_name")
    def validate_plan_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("plan_name must not be empty")
        return cleaned


class SmartHomePlanResponse(BaseModel):
    id: int
    plan_code: str
    plan_name: str
    device_quantity: int
    price: float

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


@app.post("/smart-home-plans", status_code=status.HTTP_201_CREATED)
def create_smart_home_plan(
    payload: SmartHomePlanCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    plan = SmartHomePlan(
        plan_code=payload.plan_code,
        plan_name=payload.plan_name,
        device_quantity=payload.device_quantity,
        price=payload.price,
    )

    try:
        db.add(plan)
        db.commit()
        db.refresh(plan)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Plan code already exists",
        )
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database transaction failed",
        )

    return build_response(
        status.HTTP_201_CREATED,
        "Thêm gói thiết bị mới thành công",
        None,
        SmartHomePlanResponse.from_orm(plan).dict(),
        request.url.path,
    )


@app.get("/smart-home-plans")
def list_smart_home_plans(request: Request, db: Session = Depends(get_db)) -> dict:
    plans = db.query(SmartHomePlan).all()
    return build_response(
        status.HTTP_200_OK,
        "Lấy danh sách thành công",
        None,
        [SmartHomePlanResponse.from_orm(plan).dict() for plan in plans],
        request.url.path,
    )


@app.get("/smart-home-plans/{plan_id}")
def get_smart_home_plan(plan_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    plan = db.query(SmartHomePlan).filter(SmartHomePlan.id == plan_id).first()
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plan not found",
        )

    return build_response(
        status.HTTP_200_OK,
        "Lấy chi tiết gói thiết bị thành công",
        None,
        SmartHomePlanResponse.from_orm(plan).dict(),
        request.url.path,
    )
