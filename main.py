import os
from collections import Counter
from datetime import date
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, Date, String
from sqlalchemy.orm import sessionmaker, declarative_base, Session

from prediction_engine import generate_prediction_from_history, run_backtest

# --- 1. DATABASE CONNECTION (NEON POSTGRESQL) ---
raw_url = os.getenv("DATABASE_URL", "").strip()
if not raw_url:
    raise RuntimeError("DATABASE_URL environment variable is not set.")

if raw_url.startswith("postgres://"):
    raw_url = raw_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif raw_url.startswith("postgresql://"):
    raw_url = raw_url.replace("postgresql://", "postgresql+psycopg2://", 1)

SQLALCHEMY_DATABASE_URL = raw_url.replace("&channel_binding=require", "")

engine = create_engine(SQLALCHEMY_DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# --- 2. DATABASE MODELS ---
class TeerResult(Base):
    __tablename__ = "teer_results"
    id = Column(Integer, primary_key=True, index=True)
    city = Column(String, index=True)
    result_date = Column(Date, index=True)
    fr = Column(Integer)
    sr = Column(Integer)


class TeerPrediction(Base):
    __tablename__ = "teer_predictions"
    id = Column(Integer, primary_key=True, index=True)
    city = Column(String, index=True)
    target_date = Column(String, index=True)
    numbers = Column(String)


Base.metadata.create_all(bind=engine)


# --- 3. PYDANTIC SCHEMAS ---
class ResultCreate(BaseModel):
    city: str
    result_date: date
    fr: int
    sr: int


class ResultResponse(ResultCreate):
    id: int

    class Config:
        from_attributes = True


class PredictionCreate(BaseModel):
    city: str
    target_date: str
    numbers: str


# --- 4. FASTAPI APPLICATION ---
app = FastAPI(title="Teer Prediction API - Statistical EWMA Engine")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/")
def health_check():
    return {"status": "ok", "message": "Teer Prediction API is live"}


@app.post("/api/results", response_model=ResultResponse)
def add_daily_result(result: ResultCreate, db: Session = Depends(get_db)):
    city_name = result.city.capitalize()
    existing = (
        db.query(TeerResult)
        .filter(
            TeerResult.city == city_name,
            TeerResult.result_date == result.result_date,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Result already exists.")

    db_result = TeerResult(
        city=city_name,
        result_date=result.result_date,
        fr=result.fr,
        sr=result.sr,
    )
    db.add(db_result)
    db.commit()
    db.refresh(db_result)
    return db_result


@app.get("/api/history/{city}")
def get_history(city: str, limit: int = 100, db: Session = Depends(get_db)):
    results = (
        db.query(TeerResult)
        .filter(TeerResult.city == city.capitalize())
        .order_by(TeerResult.result_date.desc())
        .limit(limit)
        .all()
    )
    return results


@app.get("/api/predict/{city}")
def generate_prediction(city: str, db: Session = Depends(get_db)):
    rows = (
        db.query(TeerResult)
        .filter(TeerResult.city == city.capitalize())
        .order_by(TeerResult.result_date.asc())
        .all()
    )

    if len(rows) < 10:
        raise HTTPException(status_code=400, detail="Need at least 10 days of history to predict")

    history = [
        {"result_date": str(r.result_date), "fr": r.fr, "sr": r.sr}
        for r in rows
    ]

    return generate_prediction_from_history(history)


@app.get("/api/backtest/{city}")
def backtest_city(city: str, test_days: int = 30, db: Session = Depends(get_db)):
    rows = (
        db.query(TeerResult)
        .filter(TeerResult.city == city.capitalize())
        .order_by(TeerResult.result_date.asc())
        .all()
    )

    if len(rows) <= test_days + 20:
        raise HTTPException(status_code=400, detail="Not enough history for backtest")

    history = [
        {"result_date": str(r.result_date), "fr": r.fr, "sr": r.sr}
        for r in rows
    ]

    return run_backtest(history, test_days=test_days)


@app.delete("/api/results/{result_id}")
def delete_result(result_id: int, db: Session = Depends(get_db)):
    db_result = db.query(TeerResult).filter(TeerResult.id == result_id).first()
    if not db_result:
        raise HTTPException(status_code=404, detail="Result not found")
    db.delete(db_result)
    db.commit()
    return {"message": "Deleted successfully"}


@app.get("/api/analytics/{city}")
def get_analytics(city: str, db: Session = Depends(get_db)):
    results = (
        db.query(TeerResult)
        .filter(TeerResult.city == city.capitalize())
        .order_by(TeerResult.result_date.desc())
        .limit(30)
        .all()
    )

    if not results:
        raise HTTPException(status_code=404, detail="Not enough data for analytics")

    fr_list = [r.fr for r in results]
    sr_list = [r.sr for r in results]
    all_nums = fr_list + sr_list

    num_counts = Counter(all_nums)
    hot_numbers = [num for num, count in num_counts.most_common(8)]
    cold_numbers = [num for num, count in num_counts.most_common()[-8:]]

    houses = [n // 10 for n in all_nums]
    endings = [n % 10 for n in all_nums]

    hot_houses = [h for h, c in Counter(houses).most_common(3)]
    hot_endings = [e for e, c in Counter(endings).most_common(3)]

    joras = [0, 11, 22, 33, 44, 55, 66, 77, 88, 99]
    jora_hits = sum(1 for n in all_nums if n in joras)

    recent_7_fr = fr_list[:7]
    odd_count = sum(1 for n in recent_7_fr if n % 2 != 0)
    skew = "Odd-Heavy" if odd_count > 3 else "Even-Heavy"

    return {
        "days_analyzed": len(results),
        "hot_numbers": hot_numbers,
        "cold_numbers": cold_numbers,
        "hot_houses": hot_houses,
        "hot_endings": hot_endings,
        "jora_hits": jora_hits,
        "jora_probability": round((jora_hits / (len(results) * 2)) * 100, 1),
        "fr_odd_even_skew": skew,
        "odd_percentage": round((odd_count / 7) * 100, 1),
    }


@app.post("/api/predictions")
def save_prediction(data: PredictionCreate, db: Session = Depends(get_db)):
    existing = (
        db.query(TeerPrediction)
        .filter(
            TeerPrediction.city == data.city.capitalize(),
            TeerPrediction.target_date == data.target_date,
        )
        .first()
    )

    if existing:
        existing.numbers = data.numbers
    else:
        new_pred = TeerPrediction(
            city=data.city.capitalize(),
            target_date=data.target_date,
            numbers=data.numbers,
        )
        db.add(new_pred)

    db.commit()
    return {"message": "Prediction archived for tracking!"}


@app.get("/api/predictions/{city}")
def get_predictions(city: str, db: Session = Depends(get_db)):
    preds = (
        db.query(TeerPrediction)
        .filter(TeerPrediction.city == city.capitalize())
        .all()
    )
    return {p.target_date: p.numbers for p in preds}